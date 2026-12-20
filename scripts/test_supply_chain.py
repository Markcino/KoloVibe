"""OPS-26 and SEC-04: signing, provenance, image re-scans and the FFmpeg fix watch stay outside the required gates."""
from datetime import date
import json
from pathlib import Path
import secrets
import shutil
import sys
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_ffmpeg_fix as watch  # noqa: E402
from test_ci_cd import MAIN_PUSH, QUALITY, matches  # noqa: E402

NEW_JOBS = {"sign-and-attest", "image-rescan", "ffmpeg-fix-watch"}


class WorkflowSupplyChainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        workflow = yaml.safe_load((ROOT / ".github/workflows/ci_cd.yml").read_text())
        cls.jobs = workflow["jobs"]

    def steps(self, job):
        return self.jobs[job]["steps"]

    def test_new_jobs_are_not_required_checks_and_nothing_waits_on_them(self):
        policy = json.loads((ROOT / ".github/branch-protection/main.json").read_text())
        required = json.dumps(policy)
        for job in NEW_JOBS:
            self.assertNotIn(self.jobs[job]["name"].split(" / ")[0], required, job)
            self.assertNotIn(job, QUALITY)
        for key, job in self.jobs.items():
            self.assertFalse(set(job.get("needs", [])) & NEW_JOBS, f"{key} must not depend on a supply-chain job")
        self.assertNotIn("sign-and-attest", self.jobs["publish"].get("needs", []))

    def test_signing_runs_only_after_publish_on_main(self):
        job = self.jobs["sign-and-attest"]
        self.assertEqual(job["needs"], ["publish"])
        self.assertEqual(job["if"], MAIN_PUSH)
        for event, ref, operation in [("pull_request", "refs/pull/7/merge", ""), ("schedule", "refs/heads/main", ""),
                                      ("workflow_dispatch", "refs/heads/main", "ci"),
                                      ("push", "refs/heads/feature/x", "")]:
            self.assertFalse(matches(job["if"], event, ref, operation))
        self.assertEqual(job["permissions"], {"contents": "read", "packages": "write", "id-token": "write",
                                              "attestations": "write"})
        self.assertEqual({entry["image"] for entry in job["strategy"]["matrix"]["include"]},
                         {"services", "media-worker", "web"})

    def test_signing_is_keyless_by_digest_and_verified_against_this_workflow(self):
        text = json.dumps(self.steps("sign-and-attest"))
        self.assertIn('cosign sign --yes \\"$REFERENCE\\"', text)
        for forbidden in ("--key", "COSIGN_PRIVATE_KEY", "COSIGN_PASSWORD", "secrets.COSIGN", ":latest"):
            self.assertNotIn(forbidden, text)
        self.assertIn("^sha256:[0-9a-f]{64}$", text)
        self.assertIn("/.github/workflows/ci_cd.yml@refs/heads/main", text)
        self.assertIn("https://token.actions.githubusercontent.com", text)
        self.assertIn("gh attestation verify", text)
        provenance = next(step for step in self.steps("sign-and-attest")
                          if step.get("uses", "").startswith("actions/attest-build-provenance@"))
        self.assertEqual(provenance["with"]["push-to-registry"], True)
        self.assertEqual(provenance["with"]["subject-digest"], "${{ steps.subject.outputs.digest }}")
        download = next(step for step in self.steps("sign-and-attest")
                        if step.get("uses", "").startswith("actions/download-artifact@"))
        self.assertEqual(download["with"]["name"], "${{ matrix.artifact }}-${{ github.sha }}")

    def test_every_new_action_is_pinned_to_a_full_commit(self):
        for job in NEW_JOBS:
            for step in self.steps(job):
                if "uses" in step:
                    self.assertRegex(step["uses"], r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$", step["uses"])

    def test_the_rescan_keeps_the_existing_gate_and_cannot_publish(self):
        job = self.jobs["image-rescan"]
        self.assertEqual(job["if"], "github.event_name == 'schedule'")
        self.assertEqual(job["permissions"], {"contents": "read", "packages": "read"})
        scan = next(step for step in self.steps("image-rescan") if step.get("uses", "").startswith("anchore/scan-action@"))
        self.assertEqual(scan["with"]["fail-build"], True)
        self.assertEqual(scan["with"]["severity-cutoff"], "high")
        self.assertNotIn("only-fixed", scan["with"])
        text = json.dumps(job)
        self.assertNotIn("docker push", text)
        self.assertNotIn("continue-on-error", text)

    def test_the_ffmpeg_watch_runs_read_only_on_schedule_and_manual_ci(self):
        job = self.jobs["ffmpeg-fix-watch"]
        self.assertNotIn("permissions", job)  # inherits the workflow's contents: read
        self.assertTrue(matches(job["if"], "schedule"))
        self.assertTrue(matches(job["if"], "workflow_dispatch", operation="ci"))
        self.assertFalse(matches(job["if"], "pull_request"))
        self.assertFalse(matches(job["if"], "push"))
        self.assertIn("python3 scripts/check_ffmpeg_fix.py", json.dumps(job))


TAGS = "\n".join([
    "a\trefs/tags/n9.0.3", "b\trefs/tags/n9.0.3^{}", "c\trefs/tags/n9.1", "d\trefs/tags/n9.1^{}",
    "e\trefs/tags/n9.1-dev", "f\trefs/tags/n9.2-dev",
])
APORTS = """pkgname=ffmpeg
pkgver=9.1
# secfixes:
#   9.1-r1:
#     - CVE-2026-151019
#   9.0.2-r0:
#     - CVE-2026-12706
"""


class FfmpegFixWatchTests(unittest.TestCase):
    CVES = {"CVE-2026-151019", "CVE-2026-151021"}

    def test_the_aports_fetch_refuses_anything_but_https(self):
        for url in ("file:///etc/passwd", "http://example.test/APKBUILD", "ftp://example.test/x", "https:///nohost"):
            with self.assertRaises(ValueError):
                watch.https_get(url)

    def test_no_fix_when_only_the_pinned_and_development_tags_exist(self):
        report = watch.assess(self.CVES, "9.1", TAGS, ["# secfixes:\n#   9.0.2-r0:\n#     - CVE-2026-12706\n"])
        self.assertFalse(report["fix_candidate"])
        self.assertEqual(report["newer_upstream_releases"], [])

    def test_a_point_release_or_an_alpine_secfix_is_a_candidate(self):
        report = watch.assess(self.CVES, "9.1", TAGS + "\ng\trefs/tags/n9.1.1\n", [])
        self.assertEqual(report["newer_upstream_releases"], ["9.1.1"])
        self.assertTrue(report["fix_candidate"])
        report = watch.assess(self.CVES, "9.1", TAGS, [APORTS])
        self.assertEqual(report["alpine_secfixes_for_accepted_cves"], {"CVE-2026-151019": "9.1-r1"})
        self.assertTrue(report["fix_candidate"])

    def test_secfixes_parsing_stops_at_the_end_of_the_comment_block(self):
        text = APORTS + "build() {\n#   9.9-r0:\n#     - CVE-2026-151021\n}\n"
        self.assertEqual(watch.secfixes(text), {"CVE-2026-151019": "9.1-r1", "CVE-2026-12706": "9.0.2-r0"})

    def test_the_watch_reads_the_accepted_cves_and_the_pinned_version(self):
        record = watch.acceptance()
        self.assertEqual(record["package"]["version"], watch.pinned_version() + "-r0")
        report = watch.assess(set(record["cves"]), watch.pinned_version(), TAGS, [], date(2026, 12, 19),
                              record["expires"])
        self.assertEqual(report["days_until_expiry"], 13)

    def test_offline_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as directory:
            tags = Path(directory) / "tags.txt"
            aports = Path(directory) / "APKBUILD"
            tags.write_text(TAGS)
            aports.write_text("# secfixes:\n")
            self.assertEqual(watch.main(["--tags-file", str(tags), "--aports-file", str(aports)]), watch.EXIT_NONE)
            tags.write_text(TAGS + "\ng\trefs/tags/n9.1.1\n")
            self.assertEqual(watch.main(["--tags-file", str(tags), "--aports-file", str(aports)]), watch.EXIT_FIX)
            self.assertEqual(watch.main(["--tags-file", str(Path(directory) / "missing")]), watch.EXIT_ERROR)

    def test_prepare_moves_the_build_to_a_newer_release_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for relative in ("infra/docker/ffmpeg/APKBUILD", "infra/docker/Dockerfile.service"):
                (root / relative).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(ROOT / relative, root / relative)
            digest = secrets.token_hex(64)
            with self.assertRaisesRegex(ValueError, "not newer"):
                watch.prepare("9.1", digest, root)
            with self.assertRaisesRegex(ValueError, "128"):
                watch.prepare("9.1.1", "abc", root)
            watch.prepare("9.1.1", digest, root)
            apkbuild = (root / "infra/docker/ffmpeg/APKBUILD").read_text()
            self.assertIn("pkgver=9.1.1\n", apkbuild)
            self.assertIn("pkgrel=0\n", apkbuild)
            self.assertIn(f"{digest}  ffmpeg-9.1.1.tar.xz", apkbuild)
            self.assertIn('source="https://ffmpeg.org/releases/ffmpeg-$pkgver.tar.xz"', apkbuild)
            self.assertIn("ffmpeg-9.1.1-r0.apk", (root / "infra/docker/Dockerfile.service").read_text())
        # The repository itself is untouched by the test.
        self.assertIn("pkgver=9.1\n", (ROOT / "infra/docker/ffmpeg/APKBUILD").read_text())


if __name__ == "__main__":
    unittest.main()
