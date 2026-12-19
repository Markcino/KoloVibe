"""Regression checks for the single workflow's event and privilege boundaries."""

import ast
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
QUALITY = {"python", "broker", "security", "flutter", "osv", "image-build", "media-image-build",
           "web-image-build", "build-and-verify"}
SERVICES = {"gateway", "identity", "creators", "content", "engagement", "points",
            "moderation", "audit", "business"}
MAIN_PUSH = "github.event_name == 'push' && github.ref == 'refs/heads/main'"


def matches(expression, event, ref="refs/heads/main", operation=""):
    """Evaluate only the simple comparisons used by our job event filters."""
    values = {"github.event_name": event, "github.ref": ref, "inputs.operation": operation}
    tree = ast.parse(expression.replace("&&", " and ").replace("||", " or "), mode="eval")

    def visit(node):
        if isinstance(node, ast.Expression):
            return visit(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Attribute):
            return values[ast.unparse(node)]
        if isinstance(node, ast.BoolOp):
            operands = [visit(value) for value in node.values]
            if isinstance(node.op, ast.And):
                return all(operands)
            if isinstance(node.op, ast.Or):
                return any(operands)
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            left, right = visit(node.left), visit(node.comparators[0])
            if isinstance(node.ops[0], ast.Eq):
                return left == right
            if isinstance(node.ops[0], ast.NotEq):
                return left != right
        raise AssertionError("Unsupported workflow condition")

    return visit(tree)


class WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = yaml.safe_load((ROOT / ".github/workflows/ci_cd.yml").read_text())
        # PyYAML's YAML 1.1 resolver reads the Actions key "on" as True.
        cls.workflow["on"] = cls.workflow.pop(True)
        cls.jobs = cls.workflow["jobs"]

    def test_one_entry_point_and_preserved_triggers(self):
        self.assertEqual(
            {path.name for path in (ROOT / ".github/workflows").iterdir()},
            {"ci_cd.yml"})
        self.assertEqual(self.workflow["name"], "ci_cd")
        self.assertEqual(set(self.workflow["on"]),
                         {"push", "pull_request", "schedule", "workflow_dispatch"})
        self.assertEqual(self.workflow["on"]["push"]["branches"],
                         ["main"])
        self.assertEqual(self.workflow["on"]["schedule"], [{"cron": "13 5 * * 1"}])
        inputs = self.workflow["on"]["workflow_dispatch"]["inputs"]["operation"]
        self.assertEqual(inputs["default"], "ci")
        self.assertEqual(inputs["options"], ["ci", "dependency-locks", "staging-security", "identity-secrets"])

    def test_full_checks_run_for_main_pr_and_manual_ci_only(self):
        for job in QUALITY - {"osv"}:
            condition = self.jobs[job]["if"]
            for event, ref, operation, expected in [
                ("push", "refs/heads/main", "", True),
                ("pull_request", "refs/pull/7/merge", "", True),
                ("workflow_dispatch", "refs/heads/feature/test", "ci", True),
                ("push", "refs/heads/feature/test", "", False),
                ("schedule", "refs/heads/main", "", False),
                ("workflow_dispatch", "refs/heads/main", "staging-security", False),
                ("workflow_dispatch", "refs/heads/main", "identity-secrets", False),
                ("workflow_dispatch", "refs/heads/security/ci-hardening", "dependency-locks", False),
            ]:
                with self.subTest(job=job, event=event, operation=operation):
                    self.assertEqual(matches(condition, event, ref, operation), expected)

    def test_advisory_schedule_and_ci_coverage_are_preserved(self):
        condition = self.jobs["osv"]["if"]
        for event in ("push", "pull_request", "schedule"):
            self.assertTrue(matches(condition, event, "refs/heads/feature/test"))
        self.assertTrue(matches(condition, "workflow_dispatch", operation="ci"))
        self.assertFalse(matches(condition, "workflow_dispatch", operation="dependency-locks"))
        self.assertFalse(matches(condition, "workflow_dispatch", operation="staging-security"))

    def test_dependency_scan_does_not_depend_on_artifact_quota(self):
        osv = self.jobs["osv"]
        self.assertEqual(osv["name"], "Python and Flutter dependency advisories / osv-scan")
        self.assertEqual(osv["permissions"], {"contents": "read"})
        scanner = next(step for step in osv["steps"] if step.get("name") == "Scan locked Python and Flutter dependencies")
        self.assertIn("google/osv-scanner-action/osv-scanner-action@", scanner["uses"])
        self.assertIn("--lockfile=requirements.txt:requirements-dev.txt", scanner["with"]["scan-args"])
        self.assertIn("--lockfile=apps/mobile/pubspec.lock", scanner["with"]["scan-args"])
        for lock in ("requirements-web.txt", "requirements-media.txt"):  # SEC-03: the web and media image locks
            self.assertIn("--lockfile=requirements.txt:" + lock, scanner["with"]["scan-args"])
        self.assertFalse(any(step.get("uses", "").startswith("actions/upload-artifact@")
                             for step in osv["steps"] + self.jobs["security"]["steps"]))
        image_steps = self.jobs["image-build"]["steps"]
        sbom = next(step for step in image_steps if step.get("name") == "Preserve Python dependency SBOM")
        self.assertIn("cyclonedx-py requirements requirements-dev.txt", sbom["run"])
        self.assertIn("python-sbom.json", next(step for step in image_steps
                                              if step.get("name") == "Preserve the verified image")["run"])

    def test_both_dependency_locks_are_audited_and_failures_block(self):
        # The CI toolchain lock once carried a High advisory that only
        # Dependabot reported, because only the application lock was audited.
        steps = self.jobs["security"]["steps"]
        audit = next(step for step in steps if step.get("name") == "Dependency vulnerability audit")
        commands = [line.strip() for line in audit["run"].splitlines() if "pip-audit" in line]
        # SEC-03: the web console and media worker images install their own locks.
        locks = ("requirements-dev.txt", "requirements-ci.txt", "requirements-web.txt", "requirements-media.txt")
        for lock in locks:
            self.assertTrue(any(f"pip-audit -r {lock} " in line and "--no-deps --disable-pip" in line
                                for line in commands), lock)
        self.assertEqual(len(commands), len(locks))
        sbom = next(step for step in steps if step.get("name") == "Software bill of materials")
        for lock in locks[:1] + locks[2:]:
            self.assertIn(f"cyclonedx-py requirements {lock} ", sbom["run"])
        for forbidden in ("|| true", "--ignore-vuln", "--skip-editable", "continue-on-error"):
            self.assertNotIn(forbidden, audit["run"])
            self.assertNotIn(forbidden, str(audit.get("continue-on-error", "")))

    def test_publish_requires_every_quality_job_without_status_bypass(self):
        publish = self.jobs["publish"]
        self.assertEqual(set(publish["needs"]), QUALITY)
        self.assertEqual(publish["if"], MAIN_PUSH)
        for job in QUALITY | {"publish"}:
            self.assertNotIn("continue-on-error", self.jobs[job])
            for step in self.jobs[job].get("steps", []):
                self.assertNotIn("continue-on-error", step)
        # No status function overrides GitHub's implicit success() requirement.
        self.assertNotIn("(", publish["if"])
        self.assertFalse(self.jobs["build-and-verify"]["strategy"]["fail-fast"])
        self.assertEqual(set(self.jobs["build-and-verify"]["strategy"]["matrix"]["service"]), SERVICES)
        self.assertNotIn("strategy", publish)
        self.assertNotIn("strategy", self.jobs["image-build"])
        self.assertNotIn("strategy", self.jobs["media-image-build"])
        self.assertEqual(self.jobs["build-and-verify"]["needs"], ["image-build"])

    def test_pr_schedule_and_manual_runs_cannot_publish(self):
        condition = self.jobs["publish"]["if"]
        self.assertTrue(matches(condition, "push"))
        for event, ref, operation in [
            ("pull_request", "refs/heads/main", ""),
            ("push", "refs/heads/feature/test", ""),
            ("schedule", "refs/heads/main", ""),
            ("workflow_dispatch", "refs/heads/main", "ci"),
            ("workflow_dispatch", "refs/heads/main", "staging-security"),
            ("workflow_dispatch", "refs/heads/security/ci-hardening", "dependency-locks"),
        ]:
            self.assertFalse(matches(condition, event, ref, operation))

    def test_same_run_exact_commit_artifact_handoff(self):
        build = self.jobs["image-build"]["steps"]
        publish = self.jobs["publish"]["steps"]
        upload = next(step for step in build if step["name"] == "Upload the verified image")
        download = next(step for step in publish if step.get("uses", "").startswith("actions/download-artifact@"))
        self.assertEqual(upload["with"]["name"], download["with"]["name"])
        # PR/manual jobs share the built artifact but can never publish it.
        self.assertNotIn("if", upload)
        self.assertEqual(download["with"],
                         {"name": "verified-image-${{ github.sha }}",
                          "path": "verified-image"})
        for step in publish:
            self.assertNotIn("ref", step.get("with", {}))
            if "REVISION" in step.get("env", {}):
                self.assertEqual(step["env"]["REVISION"], "${{ github.sha }}")
        commands = "\n".join(step.get("run", "") for step in publish)
        self.assertIn("scripts/verify_image_artifact.py", commands)
        self.assertIn("docker load", commands)
        self.assertNotIn("docker build ", commands)
        self.assertIn('docker pull "$DIGEST"', commands)
        matrix_steps = self.jobs["build-and-verify"]["steps"]
        matrix_download = next(step for step in matrix_steps
                               if step.get("uses", "").startswith("actions/download-artifact@"))
        self.assertEqual(matrix_download["with"], download["with"])
        all_commands = "\n".join(step.get("run", "") for job in self.jobs.values()
                                 for step in job.get("steps", []))
        # Three independently scanned images, each built and pushed once.
        self.assertEqual(all_commands.count("docker build "), 3)
        self.assertEqual(all_commands.count("docker push "), 3)
        self.assertEqual(self.jobs["media-image-build"].get("needs"), None)
        self.assertEqual(set(self.jobs["publish"]["needs"]) & {"image-build", "media-image-build"},
                         {"image-build", "media-image-build"})
        self.assertIn('TARGET="ghcr.io/$REPOSITORY/services:', commands)
        self.assertIn('TARGET="ghcr.io/$REPOSITORY/web:', commands)
        web = self.jobs["web-image-build"]["steps"]
        web_upload = next(step for step in web if step.get("with", {}).get("name", "").startswith(
            "verified-web-image-"))
        web_download = next(step for step in publish if step.get("with", {}).get("name", "").startswith(
            "verified-web-image-"))
        self.assertEqual(web_upload["with"]["name"], web_download["with"]["name"])
        self.assertNotEqual(web_download["with"]["name"], download["with"]["name"])
        smoke = next(step for step in matrix_steps if step.get("name") == "Run service PostgreSQL smoke check")
        self.assertEqual(smoke["env"], {"SERVICE": "${{ matrix.service }}"})
        self.assertIn('scripts/smoke_release_image.py --image "kolovibe/services:ci" --service "$SERVICE"',
                      smoke["run"])
        # The release image has no SQLite, so the smoke test must not use the local SQLite profile.
        self.assertNotIn("KOLOVIBE_ENV=local", smoke["run"])
        self.assertNotIn("sqlite", smoke["run"].lower())

    def test_web_artifact_download_is_checked_and_retried_once(self):
        # Run 45199527621: download-artifact reported success with a partial extraction.
        steps = self.jobs["publish"]["steps"]
        names = [step.get("name", "") for step in steps]
        first = next(i for i, step in enumerate(steps)
                     if step.get("with", {}).get("name", "").startswith("verified-web-image-"))
        check = steps[first + 1]
        retry = steps[first + 2]
        self.assertEqual(check["id"], "web-artifact")
        for required in ("image.tar", "image.tar.sha256", "image-id.txt", "revision.txt",
                         "web-image-sbom.json"):
            self.assertIn(required, check["run"])
        self.assertEqual(retry["if"], "steps.web-artifact.outputs.complete != 'true'")
        self.assertEqual(retry["uses"], steps[first]["uses"])
        self.assertEqual(retry["with"], steps[first]["with"])
        # Retrying must never relax the publish-time checksum, revision and image-ID checks.
        self.assertLess(first + 2, names.index("Verify and load the exact tested image"))
        publish_web = next(step for step in steps if step.get("name") == "Publish verified web image")
        self.assertIn("sha256sum -c image.tar.sha256", publish_web["run"])
        self.assertNotIn("continue-on-error", check)
        self.assertNotIn("continue-on-error", retry)

    def test_publication_uses_remote_digest_and_verifies_pulled_image(self):
        publish = next(step for step in self.jobs["publish"]["steps"]
                       if step.get("name") == "Authenticate and publish")
        lines = publish["run"].splitlines()
        start = next(index for index, line in enumerate(lines)
                     if line.startswith("REPOSITORY="))
        commands = """\
set -euo pipefail
docker() {
  printf '%s\\n' "$*" >> "$DOCKER_CALLS"
  case "$1" in
    tag|push|pull) ;;
    buildx) test "$MOCK_REGISTRY_STATUS" = ok || return 1; printf '%s\\n' "$MOCK_MANIFEST" ;;
    image) printf '%s\\n' "$MOCK_IMAGE_ID" ;;
    *) return 1 ;;
  esac
}
""" + "\n".join(lines[start:])
        image_id = "sha256:" + "b" * 64
        remote_digest = "sha256:" + "a" * 64
        for manifest, pulled_id, registry_status, valid in (
            (json.dumps({"digest": remote_digest}), image_id, "ok", True),
            (json.dumps({"digest": "sha256:invalid"}), image_id, "ok", False),
            ('{}', image_id, "ok", False),
            (json.dumps({"digest": remote_digest}), "sha256:" + "c" * 64, "ok", False),
            (json.dumps({"digest": remote_digest}), image_id, "error", False),
        ):
            with self.subTest(manifest=manifest, pulled_id=pulled_id, registry_status=registry_status), \
                    tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / "verified-image").mkdir()
                (root / "verified-image/image-id.txt").write_text(image_id)
                result = subprocess.run(
                    ["bash", "-c", commands], cwd=root,
                    capture_output=True, text=True, check=False,
                    env={**os.environ, "GITHUB_REPOSITORY": "Markcino/KoloVibe",
                         "GITHUB_RUN_NUMBER": "123", "GITHUB_RUN_ATTEMPT": "2",
                         "REVISION": "d" * 40, "GITHUB_STEP_SUMMARY": str(root / "summary"),
                         "DOCKER_CALLS": str(root / "calls"), "MOCK_MANIFEST": manifest,
                         "MOCK_IMAGE_ID": pulled_id, "MOCK_REGISTRY_STATUS": registry_status},
                    timeout=5)
                self.assertEqual(result.returncode == 0, valid, result.stderr)
                if valid:
                    repository = "ghcr.io/markcino/kolovibe/services"
                    digest = repository + "@" + remote_digest
                    tag = repository + ":v0.123.2"
                    self.assertEqual((root / "verified-image/published-digest.txt").read_text().strip(), digest)
                    self.assertEqual((root / "verified-image/published-tag.txt").read_text().strip(), tag)
                    self.assertEqual(json.loads((root / "verified-image/publication.json").read_text()),
                                     {"tag": tag, "digest": digest, "revision": "d" * 40,
                                      "image_id": image_id})
                    calls = (root / "calls").read_text()
                    self.assertIn("buildx imagetools inspect " + tag, calls)
                    self.assertIn("pull " + digest, calls)
                    self.assertIn("image inspect " + digest, calls)
                else:
                    self.assertFalse((root / "verified-image/published-digest.txt").exists())

    def test_media_image_publication_uses_remote_digest_and_verifies_the_pulled_image(self):
        publish = next(step for step in self.jobs["publish"]["steps"]
                       if step.get("name") == "Authenticate and publish media worker image")
        self.assertNotIn("ref", publish.get("with", {}))
        self.assertEqual(publish["env"]["REVISION"], "${{ github.sha }}")
        lines = publish["run"].splitlines()
        self.assertIn("scripts/verify_image_artifact.py verified-media-image", publish["run"])
        start = next(index for index, line in enumerate(lines) if line.startswith("MEDIA_REPOSITORY="))
        commands = """\
set -euo pipefail
docker() {
  printf '%s\\n' "$*" >> "$DOCKER_CALLS"
  case "$1" in
    tag|push|pull) ;;
    buildx) test "$MOCK_REGISTRY_STATUS" = ok || return 1; printf '%s\\n' "$MOCK_MANIFEST" ;;
    image) printf '%s\\n' "$MOCK_IMAGE_ID" ;;
    *) return 1 ;;
  esac
}
""" + "\n".join(lines[start:])
        image_id = "sha256:" + "b" * 64
        remote_digest = "sha256:" + "a" * 64
        for manifest, pulled_id, status, valid in (
            (json.dumps({"digest": remote_digest}), image_id, "ok", True),
            (json.dumps({"digest": "sha256:invalid"}), image_id, "ok", False),
            ('{}', image_id, "ok", False),
            (json.dumps({"digest": remote_digest}), "sha256:" + "c" * 64, "ok", False),
            (json.dumps({"digest": remote_digest}), image_id, "error", False),
        ):
            with self.subTest(manifest=manifest, pulled_id=pulled_id, status=status), \
                    tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / "verified-image").mkdir()
                (root / "verified-media-image").mkdir()
                (root / "verified-media-image/image-id.txt").write_text(image_id)
                (root / "verified-media-image/image-sbom.json").write_text("{}")
                result = subprocess.run(
                    ["bash", "-c", commands], cwd=root, capture_output=True, text=True, check=False,
                    env={**os.environ, "GITHUB_REPOSITORY": "Markcino/KoloVibe", "GITHUB_RUN_NUMBER": "123",
                         "GITHUB_RUN_ATTEMPT": "2", "REVISION": "d" * 40,
                         "GITHUB_STEP_SUMMARY": str(root / "summary"), "DOCKER_CALLS": str(root / "calls"),
                         "MOCK_MANIFEST": manifest, "MOCK_IMAGE_ID": pulled_id, "MOCK_REGISTRY_STATUS": status},
                    timeout=5)
                self.assertEqual(result.returncode == 0, valid, result.stderr)
                if valid:
                    repository = "ghcr.io/markcino/kolovibe/media-worker"
                    digest = repository + "@" + remote_digest
                    self.assertEqual((root / "verified-image/published-media-digest.txt").read_text().strip(), digest)
                    self.assertEqual((root / "verified-image/published-media-tag.txt").read_text().strip(),
                                     repository + ":v0.123.2")
                    calls = (root / "calls").read_text()
                    self.assertIn("buildx imagetools inspect " + repository + ":v0.123.2", calls)
                    self.assertIn("pull " + digest, calls)
                else:
                    self.assertFalse((root / "verified-image/published-media-digest.txt").exists())
        # The media artifact is handed off by the same exact-commit rule as the shared image.
        upload = next(step for step in self.jobs["media-image-build"]["steps"]
                      if step["name"] == "Upload the verified media image")
        download = next(step for step in self.jobs["publish"]["steps"]
                        if step.get("name") == "Download the verified media image from this run")
        self.assertEqual(upload["with"]["name"], download["with"]["name"])
        self.assertEqual(download["with"], {"name": "verified-media-image-${{ github.sha }}",
                                            "path": "verified-media-image"})

    def test_permissions_are_job_scoped(self):
        self.assertEqual(self.workflow["permissions"], {"contents": "read"})
        self.assertEqual([key for key, job in self.jobs.items()
                          if job.get("permissions", {}).get("packages") == "write"], ["publish", "sign-and-attest"])
        # OIDC tokens (keyless signing and attestations) exist only in the post-publication supply-chain job.
        self.assertEqual([key for key, job in self.jobs.items()
                          if job.get("permissions", {}).get("id-token") == "write"], ["sign-and-attest"])
        self.assertEqual([key for key, job in self.jobs.items()
                          if job.get("permissions", {}).get("contents") == "write"], ["generate"])
        for key in QUALITY - {"osv"}:
            self.assertEqual(self.jobs[key].get("permissions", self.workflow["permissions"]),
                             {"contents": "read"})

    def test_lock_generation_is_restricted_to_maintenance_branch(self):
        condition = self.jobs["generate"]["if"]
        branch = "refs/heads/security/ci-hardening"
        self.assertFalse(matches(condition, "push", branch))
        self.assertTrue(matches(condition, "workflow_dispatch", branch, "dependency-locks"))
        self.assertFalse(matches(condition, "push"))
        self.assertFalse(matches(condition, "pull_request", branch))
        self.assertFalse(matches(condition, "workflow_dispatch", operation="dependency-locks"))
        self.assertFalse(matches(condition, "workflow_dispatch", branch, "ci"))

    def test_staging_secrets_require_explicit_main_dispatch(self):
        job = self.jobs["verify"]
        self.assertEqual(job["environment"], {"name": "staging-security-review"})
        self.assertTrue(matches(job["if"], "workflow_dispatch", operation="staging-security"))
        for event in ("push", "pull_request", "schedule"):
            self.assertFalse(matches(job["if"], event, operation="staging-security"))
        self.assertFalse(matches(job["if"], "workflow_dispatch", "refs/heads/feature/test",
                                 "staging-security"))
        self.assertFalse(matches(job["if"], "workflow_dispatch", operation="ci"))
        self.assertEqual(job["concurrency"]["group"], "kolovibe-environment-security-review")
        identity = self.jobs["identity-secrets"]
        self.assertEqual(identity["environment"], {"name": "staging-security-review"})
        self.assertTrue(matches(identity["if"], "workflow_dispatch", operation="identity-secrets"))
        self.assertFalse(matches(identity["if"], "pull_request", operation="identity-secrets"))
        self.assertFalse(matches(identity["if"], "workflow_dispatch", "refs/heads/feature/test",
                                 "identity-secrets"))
        self.assertFalse(matches(identity["if"], "workflow_dispatch", operation="ci"))
        self.assertEqual(identity["permissions"], {"contents": "read"})
        self.assertEqual(identity["needs"], ["validate-dispatch"])
        self.assertFalse(any(step.get("uses", "").startswith("actions/upload-artifact")
                             for step in identity["steps"]))

    def test_invalid_maintenance_branch_reports_failure(self):
        job = self.jobs["validate-dispatch"]
        self.assertEqual(job["if"], "github.event_name == 'workflow_dispatch'")
        script = job["steps"][0]["run"]
        self.assertIn("refs/heads/security/ci-hardening", script)
        self.assertIn("refs/heads/main", script)
        self.assertIn("::error::", script)
        self.assertIn("exit 1", script)
        for operation, ref, expected in [
            ("ci", "refs/heads/feature/test", 0),
            ("dependency-locks", "refs/heads/security/ci-hardening", 0),
            ("dependency-locks", "refs/heads/main", 1),
            ("staging-security", "refs/heads/main", 0),
            ("staging-security", "refs/heads/feature/test", 1),
            ("identity-secrets", "refs/heads/main", 0),
            ("identity-secrets", "refs/heads/feature/test", 1),
            ("unknown", "refs/heads/main", 1),
        ]:
            with self.subTest(operation=operation, ref=ref):
                result = subprocess.run(
                    ["bash", "-c", script], capture_output=True, text=True, check=False,
                    env={**os.environ, "OPERATION": operation, "GITHUB_REF": ref},
                    timeout=5)
                self.assertEqual(result.returncode, expected)
                if expected:
                    self.assertIn("::error::", result.stdout)

    def test_every_real_broker_harness_runs_on_a_disposable_runner_broker(self):
        job = self.jobs["broker"]
        self.assertEqual(job["runs-on"], "ubuntu-24.04")
        commands = "\n".join(step.get("run", "") for step in job["steps"])
        self.assertIn("apt-get install -y --no-install-recommends rabbitmq-server", commands)
        self.assertIn("systemctl disable --now rabbitmq-server", commands)
        harnesses = sorted(path.name for path in (ROOT / "scripts").glob("verify_*_broker.py"))
        self.assertTrue(harnesses)
        for name in harnesses:
            self.assertIn(f"python scripts/{name}\n", commands)
        self.assertNotIn("secrets.", json.dumps(job))

    def test_mobile_release_builds_verify_only_and_never_publish(self):
        """C1: Android builds on PRs and main, iOS on main and on request; neither uses a secret or keeps a file."""
        self.assertEqual(self.jobs["android-release-build"]["if"], self.jobs["flutter"]["if"])
        ios_when = self.jobs["ios-release-build"]["if"]
        self.assertNotIn("pull_request", ios_when)  # macOS minutes are expensive
        self.assertIn("refs/heads/main", ios_when)
        self.assertIn("workflow_dispatch", ios_when)
        for key in ("android-release-build", "ios-release-build"):
            job = self.jobs[key]
            text = json.dumps(job)
            self.assertEqual(job["permissions"], {"contents": "read"}, key)
            self.assertNotIn("secrets.", text, key)
            self.assertNotIn("upload-artifact", text, key)
            self.assertNotIn(key, self.jobs["publish"]["needs"])
        self.assertIn("--no-codesign", json.dumps(self.jobs["ios-release-build"]))
        android = json.dumps(self.jobs["android-release-build"])
        self.assertIn("-validity 1", android)
        self.assertIn("rm -f", android)
        # Audit MB-08: release Dart code is obfuscated with split debug symbols on both platforms.
        for key, platform in (("android-release-build", "android"), ("ios-release-build", "ios")):
            text = json.dumps(self.jobs[key])
            self.assertIn("--obfuscate", text, key)
            self.assertIn(f"--split-debug-info=build/symbols/{platform}", text, key)

    def test_existing_required_check_names_are_preserved(self):
        policy = json.loads((ROOT / ".github/branch-protection/main.json").read_text())
        required_rule = next(rule for rule in policy["rules"]
                             if rule["type"] == "required_status_checks")
        required = {check["context"] for check in
                    required_rule["parameters"]["required_status_checks"]}
        provided = {self.jobs[job]["name"] for job in QUALITY - {"build-and-verify"}}
        provided.update(self.jobs["build-and-verify"]["name"].replace("${{ matrix.service }}", service)
                        for service in SERVICES)
        self.assertEqual(provided, required)
        self.assertEqual(len(required), 17)

    def test_main_ruleset_policy_enforces_the_solo_developer_workflow(self):
        policy = json.loads((ROOT / ".github/branch-protection/main.json").read_text())
        documented_policy = json.loads(
            (ROOT / "docs/operations/R1_Main_Ruleset_2026-11-27.json").read_text())
        self.assertEqual(documented_policy, policy)
        self.assertEqual(policy["name"], "KoloVibe Rules")
        self.assertEqual(policy["target"], "branch")
        self.assertEqual(policy["enforcement"], "active")
        self.assertEqual(policy["conditions"]["ref_name"],
                         {"include": ["~DEFAULT_BRANCH"], "exclude": []})
        self.assertEqual(policy["bypass_actors"], [])

        rules = {rule["type"]: rule for rule in policy["rules"]}
        self.assertEqual(set(rules),
                         {"deletion", "non_fast_forward", "pull_request", "required_status_checks"})
        pull_request = rules["pull_request"]["parameters"]
        self.assertEqual(pull_request["allowed_merge_methods"], ["merge", "squash", "rebase"])
        self.assertEqual(pull_request["required_approving_review_count"], 0)
        self.assertFalse(pull_request["require_code_owner_review"])
        self.assertFalse(pull_request["require_extra_approval_for_unattributed_changes"])
        self.assertFalse(pull_request["require_last_push_approval"])
        self.assertFalse(pull_request["dismiss_stale_reviews_on_push"])
        self.assertTrue(pull_request["required_review_thread_resolution"])

        checks = rules["required_status_checks"]["parameters"]
        self.assertTrue(checks["strict_required_status_checks_policy"])
        self.assertEqual(
            {check["integration_id"] for check in checks["required_status_checks"]},
            {15368},
        )
        self.assertEqual(
            len(checks["required_status_checks"]),
            len({check["context"] for check in checks["required_status_checks"]}),
        )


if __name__ == "__main__":
    unittest.main()
