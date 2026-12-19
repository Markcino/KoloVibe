"""DEC-P2-31: the owner's time-limited acceptance of High FFmpeg findings stays exact, documented and expiring."""
from datetime import date
import json
from pathlib import Path
import re
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
ACCEPTANCE = json.loads((ROOT / "infra/docker/ffmpeg/risk-acceptance-2026-12-18.json").read_text())
GRYPE_TEXT = (ROOT / ".grype.yaml").read_text()
GRYPE = yaml.safe_load(GRYPE_TEXT)
PACKAGE = {"name": "ffmpeg", "version": "9.1-r0", "type": "apk"}


class RiskAcceptanceTests(unittest.TestCase):
    def test_every_rule_is_an_accepted_cve_on_the_exact_package_and_nothing_else(self):
        self.assertEqual(set(GRYPE), {"ignore"})
        expected = [{"vulnerability": cve, "package": PACKAGE} for cve in ACCEPTANCE["cves"]]
        self.assertEqual(GRYPE["ignore"], expected)
        self.assertEqual(ACCEPTANCE["package"], PACKAGE)
        self.assertEqual(len(ACCEPTANCE["cves"]), len(set(ACCEPTANCE["cves"])))
        for cve in ACCEPTANCE["cves"]:
            self.assertRegex(cve, r"^CVE-\d{4}-\d{4,7}$")
        for rule in GRYPE["ignore"]:
            # No wildcard, fix-state or path rule can widen the acceptance.
            self.assertEqual(set(rule), {"vulnerability", "package"})

    def test_the_acceptance_names_its_owner_decision_and_has_not_expired(self):
        self.assertIn("DEC-P2-31", ACCEPTANCE["decision"])
        self.assertIn("DEC-P2-31", GRYPE_TEXT)
        expires = date.fromisoformat(ACCEPTANCE["expires"])
        self.assertIn(f"# Expires: {expires.isoformat()}", GRYPE_TEXT)
        self.assertLess(date.today(), expires,
                        "DEC-P2-31 expired: remove the FFmpeg rules from .grype.yaml or record an owner renewal")
        self.assertLessEqual((expires - date(2026, 12, 18)).days, 31, "an acceptance may not run longer than a month")

    def test_the_decision_is_recorded_with_the_owner_decisions(self):
        record = (ROOT / "docs/governance/Owner_Decisions_Phase2_2026-11-30.md").read_text()
        self.assertRegex(record, r"(?m)^## DEC-P2-31\b")
        self.assertIn("risk-acceptance-2026-12-18.json", record)


if __name__ == "__main__":
    unittest.main()
