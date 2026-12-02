"""Offline cost correctness and fail-closed evidence/probe regression checks."""
import csv
import io
import json
from pathlib import Path
import ssl
import tempfile
import unittest
from unittest.mock import patch

from scripts import phase2_oci_ovh_cost_model as costs
from scripts import phase2_region_latency_probe as latency

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/evidence/phase2-2026-11-30-oci-ovh"


class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.inputs = json.loads((EVIDENCE / "budget_inputs.json").read_text())

    def test_missing_mandatory_expenses_never_count_as_pass(self):
        result = costs.calculate(self.inputs)
        for item in result["scenarios"].values():
            self.assertEqual(item["budget_status"], "BLOCKED")
            self.assertEqual(len(item["unpriced_mandatory_lines"]), 8)
            self.assertTrue(item["quote_indicative"])

    def test_unpriced_production_bill_can_make_all_options_over_budget(self):
        self.inputs["production_recurring_inputs_usd"]["Transactional email and operational alert delivery"] = 1000
        for item in costs.calculate(self.inputs)["scenarios"].values():
            self.assertEqual(item["budget_status"], "OVER_BUDGET")
            self.assertLess(item["remaining_for_unpriced_costs_and_their_contingency_usd"], 0)

    def test_verified_cost_only_result_does_not_accept_architecture(self):
        for section in ["production_recurring_inputs_usd", "production_one_time_inputs_usd"]:
            self.inputs[section] = {label: 0 for label in self.inputs[section]}
        self.inputs["ovh_price_status"] = "VERIFIED_RENEWAL_QUOTE"
        result = costs.calculate(self.inputs)["scenarios"]["Recommended"]
        self.assertEqual(result["budget_status"], "WITHIN_COST_CEILING_ONLY")
        self.assertIn("Not an all-in total or architecture acceptance", result["limit"])

    def test_annual_production_ceiling_overrides_a_larger_scenario(self):
        self.inputs["scenarios"]["Recommended"]["ceiling"] = 5000
        self.assertEqual(costs.calculate(self.inputs)["scenarios"]["Recommended"]["ceiling_usd"], 1000)

    def test_request_rounding_at_free_tier_boundary(self):
        self.assertEqual(costs.request_units(1000000, 1000000, 1000000), 0)
        self.assertEqual(costs.request_units(1000001, 1000000, 1000000), 1)
        self.assertEqual(costs.request_units(2000001, 1000000, 1000000), 2)
        self.inputs["scenarios"]["Economy"]["r2_a"] = 1000001
        item = costs.calculate(self.inputs)["scenarios"]["Economy"]
        self.assertEqual(item["annual_recurring_lines_usd"]["Cloudflare R2 Class A operations"], 54)

    def test_nonfinite_and_negative_cost_inputs_rejected(self):
        for value in [float("nan"), float("inf"), -1]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                costs.dec(value)

    def test_recorded_outputs_and_documented_totals_reproduce(self):
        expected = json.loads((EVIDENCE / "budget_output.json").read_text())
        actual = costs.calculate(self.inputs)
        actual["oci_gross_hosting"] = costs.oci_gross_hosting(json.loads((EVIDENCE / "oci_price_extract.json").read_text()))
        self.assertEqual(actual, expected)
        self.assertEqual([s["known_first_year_with_contingency_usd"] for s in actual["scenarios"].values()], [447.19, 639.58, 789.93])
        self.assertEqual([s["overall_project_known_first_year_exposure_usd"] for s in actual["scenarios"].values()], [1647.19, 1839.58, 1989.93])
        self.assertEqual(actual["oci_gross_hosting"]["A1 original targets"]["annual_hosting_usd"], 1614.48)
        self.assertEqual(actual["oci_gross_hosting"]["A1 three managers"]["annual_hosting_usd"], 993.96)

    def test_staging_changes_never_affect_production_subtotal_or_contingency(self):
        before = costs.calculate(self.inputs)
        self.inputs["separately_funded_staging"]["monthly_base_usd"] = 10000
        after = costs.calculate(self.inputs)
        for name, item in before["scenarios"].items():
            for field in ["known_annual_recurring_usd", "known_one_time_usd", "known_production_contingency_base_usd",
                          "contingency_on_known_costs_only_usd", "known_first_year_with_contingency_usd", "budget_status"]:
                self.assertEqual(item[field], after["scenarios"][name][field])
            self.assertAlmostEqual(after["scenarios"][name]["overall_project_known_first_year_exposure_usd"]
                                   - item["overall_project_known_first_year_exposure_usd"], 118800)

    def test_release_assurance_is_visible_and_not_double_counted_or_funded(self):
        before = costs.calculate(self.inputs)
        release = before["release_and_assurance"]
        self.assertEqual(release["recurring"]["known_total_usd"], 90)
        self.assertEqual(release["one_time"]["known_total_usd"], 25)
        self.assertEqual(release["known_included_in_production_planning_usd"], 115)
        self.assertEqual(len(release["unpriced_requiring_separate_project_funding"]), 5)
        self.assertIn("NOT_APPROVED", release["funding_status"])
        self.inputs["release_assurance_one_time_inputs_usd"]["Qualified independent accounting design assurance"] = 250
        after = costs.calculate(self.inputs)
        for name, scenario in before["scenarios"].items():
            self.assertEqual(scenario["known_first_year_with_contingency_usd"], after["scenarios"][name]["known_first_year_with_contingency_usd"])
            self.assertAlmostEqual(after["scenarios"][name]["overall_project_known_first_year_exposure_usd"]
                                   - scenario["overall_project_known_first_year_exposure_usd"], 250)

    def test_current_decision_does_not_rewrite_historical_scope_or_results(self):
        self.assertEqual(self.inputs["decision_reference"], "DEC-P2-20")
        self.assertNotIn("annual_project_ceiling", self.inputs)
        self.assertEqual(costs.calculate(self.inputs)["separately_funded_staging"]["known_total_usd"], 1200)

    def test_backup_and_account_shared_free_tier_sensitivities(self):
        self.inputs["scenarios"]["Recommended"]["backup_gb"] = 500
        self.assertEqual(costs.calculate(self.inputs)["scenarios"]["Recommended"]["known_first_year_with_contingency_usd"], 890.91)
        self.inputs["scenarios"]["Recommended"]["backup_gb"] = 200
        for field in ["r2_free_gb", "r2_free_a", "r2_free_b"]:
            self.inputs[field] = 0
        self.assertEqual(costs.calculate(self.inputs)["scenarios"]["Recommended"]["known_first_year_with_contingency_usd"], 898.83)
        self.inputs["scenarios"]["Recommended"]["backup_gb"] = 500
        result = costs.calculate(self.inputs)["scenarios"]["Recommended"]
        self.assertEqual(result["known_first_year_with_contingency_usd"], 999.81)
        self.assertEqual(result["budget_status"], "BLOCKED")


class ProbeTests(unittest.TestCase):
    def test_failures_do_not_produce_success_latency(self):
        self.assertEqual(latency.summarize([{"error": "TimeoutError"}]), {"attempted": 1, "successful": 0, "errors": 1})
        report = latency.summarize([{"dns_ms": 5, "tcp_ms": 10, "tls_ready_ms": 20, "total_ms": 25}, {"error": "SSLError"}])
        self.assertEqual(report["errors"], 1)
        self.assertEqual(report["tls_ready_ms_median"], 20)

    @patch.object(latency.socket, "getaddrinfo", return_value=[(2, 1, 6, "", ("192.0.2.1", 443))])
    @patch.object(latency.socket, "socket")
    @patch.object(latency.ssl, "create_default_context")
    def test_probe_uses_verified_default_tls_and_hostname(self, context_factory, socket_factory, resolve):
        result = latency.probe("regional.example", 2)
        context_factory.assert_called_once_with()
        context_factory.return_value.wrap_socket.assert_called_once_with(socket_factory.return_value, server_hostname="regional.example")
        socket_factory.return_value.connect.assert_called_once_with(("192.0.2.1", 443))
        self.assertEqual(result["ip"], "192.0.2.1")
        self.assertGreaterEqual(result["total_ms"], result["tls_ready_ms"])

    def test_cli_records_certificate_failures_and_defaults_to_allowed_providers(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "result.json"
            with patch("sys.argv", ["probe", str(out), "--network", "offline fixture", "--samples", "1"]), patch.object(latency, "probe", side_effect=ssl.SSLCertVerificationError()), patch.object(latency.time, "sleep"), patch("sys.stdout", new=io.StringIO()):
                latency.main()
            result = json.loads(out.read_text())
            self.assertEqual(len(result["regions"]), 7)
            self.assertTrue(all(k.startswith(("oci:", "ovh:")) for k in result["regions"]))
            self.assertTrue(all(v["successful"] == 0 and v["errors"] == 1 for v in result["regions"].values()))
            self.assertTrue(all("tls_ready_ms_median" not in v for v in result["regions"].values()))

    def test_invalid_sample_count_rejected(self):
        for value in ["0", "-1"]:
            with self.assertRaises(Exception):
                latency.positive(value)


class AuthorityTests(unittest.TestCase):
    def test_all_23_gate_verdicts_preserve_unresolved_reviews(self):
        report = (ROOT / "docs/governance/phases/PHASE-02_Completion_Report.md").read_text()
        rows = [line.split("|") for line in report.splitlines() if line.startswith("| P2-E")]
        self.assertEqual(len(rows), 23)
        verdicts = {row[1].strip(): row[-2].strip().replace("**", "").split()[0] for row in rows}
        self.assertEqual(set(verdicts), {f"P2-E{i:02}" for i in range(1, 24)})
        self.assertEqual({k for k, v in verdicts.items() if v == "PASS"},
                         {f"P2-E{i:02}" for i in [2, 4, 5, 6, 7, 8, 9, 10, 11, 12, 17, 21, 23]})
        self.assertEqual(sum(v == "BLOCKED" for v in verdicts.values()), 10)
        self.assertEqual(verdicts["P2-E22"], "BLOCKED")
        self.assertIn("Former staging-only budget conflict RESOLVED", report)

    def test_current_adr_and_all_infrastructure_rows_follow_owner_direction(self):
        adrs = list(csv.DictReader(io.StringIO((ROOT / "docs/architecture/DOC-207_ADR_Register.csv").read_text())))
        adr = next(r for r in adrs if r["ID"] == "ADR-023")
        self.assertIn("DEC-P2-20", adr["Status"])
        self.assertIn("not approved", adr["Status"])
        rows = list(csv.DictReader(io.StringIO((ROOT / "docs/architecture/DOC-209_Consolidated_Open_Decisions.csv").read_text())))
        rows = [r for r in rows if r["ID"].startswith("INF-")]
        self.assertEqual(len(rows), 14)
        self.assertTrue(all("DEC-P2-20" in r["Remaining_choice_or_evidence"] for r in rows))


if __name__ == "__main__":
    unittest.main()
