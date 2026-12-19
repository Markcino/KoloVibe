"""The console's C2 pages (#317) must name real DOC-205 operations, and call the reads that are built.

`apps/web_django/web/planned_operations.py` lists, per page, the contract operations each page waits for
(`operations`) and the built reads it already calls through the Gateway (`reads`), with the grant each needs. This
test keeps that list honest: every operation must exist in DOC-205 with the same method and operationId, still carry
the `x-implementation` marker the page names (`planned`, or `local` for a built route), and need exactly the grants and
step-up the page names, and every page's roles must be the roles the contract allows. A page may wait for a write that
is built but cannot succeed, never for a built read: when a read is built, this test fails so the page is rewritten
to call it.
"""

import importlib.util
import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "docs/architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml"
MODULE = ROOT / "apps/web_django/web/planned_operations.py"


def load_pages():
    spec = importlib.util.spec_from_file_location("planned_operations", MODULE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.PAGES


class ConsolePlannedOperationsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.paths = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))["paths"]
        cls.pages = load_pages()

    def test_every_listed_operation_is_a_doc205_operation_with_the_marker_and_grants_the_page_names(self):
        listed = 0
        for name, page in self.pages.items():
            for method, path, operation_id, grants, marker in page["operations"] + page.get("reads", ()):
                listed += 1
                with self.subTest(page=name, operation=operation_id):
                    operation = self.paths[path][method.lower()]
                    policy = operation["x-operation-policy"]
                    self.assertEqual(operation["operationId"], operation_id)
                    self.assertIn(marker, ("planned", "local"))
                    self.assertEqual(operation["x-implementation"], marker,
                                     "the contract status changed: rewrite the page to match")
                    self.assertIs(policy["mfa"], True)
                    self.assertEqual(tuple(policy["roles"]), page["roles"])
                    named = set(re.findall(r"[a-z]+_[a-z_]+", grants))
                    self.assertEqual(named, set(policy["grants_all"]) | set(policy["grants_any"] or []))
                    self.assertEqual("step-up" in grants, bool(policy.get("step_up")))
                    if method != "GET":
                        self.assertEqual(marker, "local", "a page may name a write it waits for only once built")
        self.assertGreater(listed, 0)

    def test_a_built_read_is_called_by_its_page_never_listed_as_awaited(self):
        reads = 0
        for name, page in self.pages.items():
            for method, path, operation_id, _grants, marker in page["operations"]:
                with self.subTest(page=name, operation=operation_id):
                    if method == "GET":
                        self.assertEqual(marker, "planned", "a built read is listed as awaited: call it from the page")
            for method, path, operation_id, _grants, marker in page.get("reads", ()):
                reads += 1
                with self.subTest(page=name, operation=operation_id):
                    self.assertEqual(method, "GET", "a page reads; writes stay in `operations` until offered")
                    self.assertEqual(marker, "local")
        self.assertGreater(reads, 0)

    def test_the_events_pages_call_the_refund_and_staff_ticket_reads(self):
        self.assertEqual({read[2] for read in self.pages["events-refunds"]["reads"]},
                         {"p2_get_admin_refunds", "p2_get_admin_refunds_id"})
        self.assertEqual(self.pages["events-refunds"]["operations"], ())
        self.assertEqual({read[2] for read in self.pages["events-ticket-revocation"]["reads"]},
                         {"p2_get_admin_tickets_id"})
        self.assertEqual({op[2] for op in self.pages["events-ticket-revocation"]["operations"]},
                         {"p2_post_admin_tickets_id_revoke"})

    def test_finance_pages_are_administrator_only_and_read_only(self):
        finance = {name: page for name, page in self.pages.items() if name.startswith("finance")}
        self.assertEqual(set(finance), {"finance", "finance-journals", "finance-allocation-runs",
                                        "finance-reconciliation"})
        for name, page in finance.items():
            self.assertEqual(page["roles"], ("administrator",), name)
            self.assertTrue(page["gaps"], name)

    def test_events_and_advertising_review_pages_are_for_moderators_and_administrators(self):
        for name in ("events-refunds", "events-ticket-revocation", "advertising-fraud"):
            self.assertEqual(self.pages[name]["roles"], ("moderator", "administrator"), name)
            self.assertTrue(self.pages[name]["gaps"], name)

    def test_doc205_still_has_no_journal_read_so_the_journals_page_lists_none(self):
        journals = [path for path in self.paths if path.startswith("/admin/finance/journal")]
        self.assertEqual(journals, [], "a journal read now exists in DOC-205: list it on the journals page")


if __name__ == "__main__":
    unittest.main()
