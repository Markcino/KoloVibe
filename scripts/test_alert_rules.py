"""OPS-21: alert and SLO rules are rendered from one threshold register, stay current and never invent owner values."""
import copy
from pathlib import Path
import re
import sys
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import render_alert_rules as renderer  # noqa: E402

SOURCE = renderer.SOURCE.read_text()
THRESHOLDS = yaml.safe_load(renderer.THRESHOLDS.read_text())
ALLOY = renderer.NODE_ALLOY.read_text()


def render(source=SOURCE, thresholds=None, alloy=ALLOY):
    return renderer.render(source, THRESHOLDS if thresholds is None else thresholds, alloy)


class RenderedRulesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text, cls.pending = render()
        cls.rules = yaml.safe_load(cls.text)
        cls.alerts = {rule["alert"]: rule for group in cls.rules["groups"] for rule in group["rules"]
                      if "alert" in rule}

    def test_the_committed_rendering_is_current(self):
        self.assertEqual(renderer.main(["--check"]), 0)
        self.assertEqual(renderer.RENDERED.read_text(), self.text)
        self.assertTrue(self.text.startswith("# GENERATED"))

    def test_no_placeholder_survives_and_every_alert_is_complete(self):
        self.assertNotRegex(self.text, r"<<|>>")
        for name, rule in self.alerts.items():
            self.assertIn(rule["labels"]["severity"], {"critical", "warning"}, name)
            self.assertTrue(rule["annotations"]["runbook_url"].endswith("#" + name.lower()))
            self.assertRegex(rule["for"], r"^\d+[smh]$", name)

    def test_the_required_signal_families_are_covered(self):
        expressions = " ".join(rule["expr"] for rule in self.alerts.values())
        for metric in ("kolovibe:gateway_errors", "kolovibe:gateway_slow", "kolovibe:service_errors",
                       "probe_success", "rabbitmq_detailed_queue_messages_ready", "deadletter",
                       "pg_replication_lag_seconds", "kolovibe_wal_archive_last_success_timestamp_seconds",
                       "kolovibe_backup_last_success_timestamp_seconds", "node_filesystem_avail_bytes",
                       "probe_ssl_earliest_cert_expiry", "alloy_build_info"):
            self.assertIn(metric, expressions, metric)

    def test_burn_rate_alerts_use_the_owner_availability_target(self):
        target = THRESHOLDS["slo"]["availability_target"]
        self.assertEqual(target["decision"], "owner-target")
        self.assertIn("DEC-P2-20", target["source"])
        fast = self.alerts["KoloVibeGatewayErrorBudgetBurn"]["expr"]
        self.assertIn("(14.4 * 0.001)", fast)
        self.assertIn("(6 * 0.001)", fast)
        self.assertIn("ratio_rate5m", fast)
        self.assertIn("ratio_rate6h", fast)
        self.assertEqual(self.alerts["KoloVibeGatewayErrorBudgetBurn"]["labels"]["severity"], "critical")
        self.assertEqual(self.alerts["KoloVibeGatewayErrorBudgetBurnSlow"]["labels"]["severity"], "warning")

    def test_the_latency_sli_reads_an_exact_histogram_bucket(self):
        threshold = THRESHOLDS["slo"]["latency_threshold_ms"]["default"]
        self.assertIn(float(threshold), renderer.histogram_buckets(ALLOY))
        self.assertIn(f'le="{threshold}"', self.text)

    def test_owner_required_signal_thresholds_are_not_invented(self):
        self.assertEqual(self.pending, ["KoloVibeAuditBacklogOld", "KoloVibeMediaStalled"])
        self.assertNotIn("KoloVibeAuditBacklogOld", self.alerts)
        for name in ("audit_backlog_oldest_age_seconds", "media_stalled_uploads"):
            entry = THRESHOLDS["alerts"][name]
            self.assertEqual((entry["decision"], entry["default"]), ("owner-required", None))
        self.assertIn("PENDING owner value, not rendered: KoloVibeMediaStalled", self.text)

    def test_an_owner_value_takes_effect_and_activates_a_pending_rule(self):
        data = copy.deepcopy(THRESHOLDS)
        data["alerts"]["media_stalled_uploads"].update(owner_value=3, owner_ref="DEC-EXAMPLE")
        data["alerts"]["dead_letter_messages"].update(owner_value=5, owner_ref="DEC-EXAMPLE")
        text, pending = render(thresholds=data)
        self.assertEqual(pending, ["KoloVibeAuditBacklogOld"])
        self.assertIn('kolovibe_signal_stalled{signal="media_stalled"}) > 3', text)
        self.assertRegex(text, r'deadletter"\}\) > 5\n')

    def test_every_threshold_is_classified_and_justified(self):
        for section, entries in THRESHOLDS.items():
            for name, entry in entries.items():
                with self.subTest(threshold=f"{section}.{name}"):
                    self.assertIn(entry["decision"], renderer.DECISIONS)
                    self.assertGreaterEqual(len(entry["source"]), 30)
                    self.assertIsNone(entry["owner_value"], "owner values are set only with an owner decision")


class InvalidInputTests(unittest.TestCase):
    def assert_refused(self, message, **kwargs):
        with self.assertRaisesRegex(renderer.RuleError, message):
            render(**kwargs)

    def test_an_invented_default_for_an_owner_required_value_is_refused(self):
        data = copy.deepcopy(THRESHOLDS)
        data["alerts"]["media_stalled_uploads"]["default"] = 10
        self.assert_refused("owner-required", thresholds=data)

    def test_an_owner_value_needs_its_decision_reference(self):
        data = copy.deepcopy(THRESHOLDS)
        data["alerts"]["backup_age_hours"]["owner_value"] = 30
        self.assert_refused("owner_ref", thresholds=data)

    def test_a_missing_justification_is_refused(self):
        data = copy.deepcopy(THRESHOLDS)
        data["alerts"]["backup_age_hours"]["source"] = "because"
        self.assert_refused("justification", thresholds=data)

    def test_a_latency_threshold_off_the_histogram_buckets_is_refused(self):
        data = copy.deepcopy(THRESHOLDS)
        data["slo"]["latency_threshold_ms"].update(owner_value=900, owner_ref="DEC-EXAMPLE")
        self.assert_refused("bucket boundary", thresholds=data)

    def test_an_unknown_placeholder_or_unused_threshold_is_refused(self):
        self.assert_refused("unknown placeholder",
                            source=SOURCE.replace("<< alerts.backup_age_hours >>", "<< alerts.backup_hours >>"))
        data = copy.deepcopy(THRESHOLDS)
        data["alerts"]["extra_value"] = dict(data["alerts"]["backup_age_hours"])
        self.assert_refused("never used", thresholds=data)

    def test_a_runbook_link_to_another_section_is_refused(self):
        broken = re.sub(r"#kolovibedeadletters", "#kolovibequeuebacklog", SOURCE)
        self.assert_refused("runbook_url", source=broken)

    def test_an_slo_target_must_be_a_ratio(self):
        data = copy.deepcopy(THRESHOLDS)
        data["slo"]["availability_target"].update(owner_value=99.9, owner_ref="DEC-EXAMPLE")
        self.assert_refused("ratio between 0 and 1", thresholds=data)


if __name__ == "__main__":
    unittest.main()
