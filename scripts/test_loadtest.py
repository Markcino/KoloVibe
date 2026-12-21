"""OPS-28: the k6 scripts name no target, refuse unsafe runs and use the SLO pass criteria."""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
LOADTEST = ROOT / "infra/loadtest"
SCRIPTS = sorted(LOADTEST.rglob("*.js"))
ENTRY_POINTS = ["read-journeys.js", "write-journeys.js", "soak.js"]
CONFIG = (LOADTEST / "lib/config.js").read_text()
THRESHOLDS = yaml.safe_load((ROOT / "infra/observability/rules/thresholds.yaml").read_text())


class LoadTestSafetyTests(unittest.TestCase):
    def test_no_script_names_a_host(self):
        self.assertEqual({path.name for path in SCRIPTS},
                         {"config.js", "journeys.js", *ENTRY_POINTS})
        for path in SCRIPTS:
            text = path.read_text()
            with self.subTest(script=path.name):
                code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("//"))
                self.assertNotRegex(code, r"https?://[A-Za-z0-9]", "the target comes only from the environment")
                self.assertNotRegex(code, r"\b\d{1,3}(\.\d{1,3}){3}\b")
                self.assertNotRegex(code, r"(?i)bearer [A-Za-z0-9]")

    def test_every_entry_point_goes_through_the_safety_checks(self):
        for name in ENTRY_POINTS:
            text = (LOADTEST / name).read_text()
            with self.subTest(script=name):
                self.assertIn("const config = loadConfig();", text)
                self.assertIn("thresholds: sloThresholds(config)", text)
                self.assertNotIn("__ENV.KOLOVIBE_LOADTEST_BASE_URL", text)

    def test_the_target_must_be_confirmed_and_production_is_never_allowed(self):
        self.assertIn("const ALLOWED_ENVIRONMENTS = ['local', 'disposable', 'approved-test'];", CONFIG)
        self.assertNotRegex(CONFIG.split("const ALLOWED_ENVIRONMENTS")[1].split(";")[0], "production")
        self.assertIn("requireEnv('KOLOVIBE_LOADTEST_CONFIRM_HOST').toLowerCase() !== host", CONFIG)
        self.assertIn("requireEnv('KOLOVIBE_LOADTEST_PLAN_REF')", CONFIG)
        self.assertIn("a non-local target must use https", CONFIG)

    def test_writes_are_opt_in_and_limited_to_local_or_disposable_targets(self):
        for name in ("write-journeys.js", "soak.js"):
            text = (LOADTEST / name).read_text()
            with self.subTest(script=name):
                self.assertIn("KOLOVIBE_LOADTEST_ALLOW_WRITES", text)
                self.assertIn("['local', 'disposable'].includes(config.environment)", text)
        self.assertNotIn("engage(", (LOADTEST / "read-journeys.js").read_text())

    def test_comments_are_read_only_signed_in(self):
        """D-13 regression: the Gateway answers 401 to an anonymous comments read, so the check could never pass."""
        journeys = (LOADTEST / "lib/journeys.js").read_text()
        browse = journeys.split("export function browseFeed")[1].split("export function")[0]
        self.assertNotIn("/comments", browse)
        reads = journeys.split("export function readComments(baseUrl, videoIds, token)")[1].split("export function")[0]
        self.assertIn("http.get(", reads)
        self.assertIn("authHeaders(token)", reads)
        read = (LOADTEST / "read-journeys.js").read_text()
        self.assertIn("const tokens = loadTokens(__ENV.KOLOVIBE_LOADTEST_TOKENS_FILE);", read)
        self.assertIn("if (tokens.length > 0) {\n    readComments(config.baseUrl, data.videoIds, pick(tokens));", read)
        for name in ENTRY_POINTS:
            self.assertNotRegex((LOADTEST / name).read_text(), r"http\.(get|post)\([^)]*/comments",
                                f"{name}: comments requests go through the signed-in journeys")

    def test_tokens_are_read_from_a_file_and_never_logged(self):
        for path in SCRIPTS:
            self.assertNotRegex(path.read_text(), r"console\.(log|info|warn|error)\([^)]*token", path.name)
        self.assertIn("open(path)", CONFIG)

    def test_pass_criteria_default_to_the_slo_thresholds(self):
        latency = THRESHOLDS["slo"]["latency_threshold_ms"]["default"]
        availability = THRESHOLDS["slo"]["availability_target"]["default"]
        self.assertIn(f"KOLOVIBE_LOADTEST_P95_MS || {latency})", CONFIG)
        self.assertIn(f"KOLOVIBE_LOADTEST_MAX_ERROR_RATE || {round(1 - availability, 6)})", CONFIG)

    def test_journeys_use_existing_gateway_routes(self):
        routes = "".join(path.read_text() for path in (ROOT / "services/gateway/service/routes").glob("*.py"))
        journeys = (LOADTEST / "lib/journeys.js").read_text()
        for route in set(re.findall(r"tagged\('(/api/v1/[^']+)'", journeys)):
            pattern = route.lstrip("/").replace("{id}", "<uuid:")
            prefix = pattern.split("<uuid:")[0]
            self.assertIn(f'path("{prefix}', routes, route)

    @unittest.skipUnless(shutil.which("node"), "Node.js not installed: k6 script syntax NOT checked")
    def test_scripts_parse_as_es_modules(self):
        # `node --check` on an .mjs copy parses the ES module syntax k6 uses without resolving the k6 imports.
        with tempfile.TemporaryDirectory() as directory:
            for path in SCRIPTS:
                copy = Path(directory) / (path.stem + ".mjs")
                copy.write_text(path.read_text())
                result = subprocess.run(["node", "--check", str(copy)], capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, 0, f"{path.name}: {result.stderr}")


if __name__ == "__main__":
    unittest.main()
