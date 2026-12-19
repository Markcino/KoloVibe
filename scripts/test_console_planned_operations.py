"""The console's "not available" pages (C2, #317) must name real, still-planned DOC-205 operations.

`apps/web_django/web/planned_operations.py` lists, per page, the contract operation each page waits for and the grant
it needs. This test keeps that list honest: every operation must exist in DOC-205 with the same method and
operationId, still be marked `planned`, and need exactly the grants the page names, and every page's roles must be
the roles the contract allows. When an operation is built, this test fails so the page is rewritten to call it.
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

    def test_every_listed_operation_is_a_planned_doc205_operation_with_the_grants_the_page_names(self):
        listed = 0
        for name, page in self.pages.items():
            for method, path, operation_id, grants in page["operations"]:
                listed += 1
                with self.subTest(page=name, operation=operation_id):
                    operation = self.paths[path][method.lower()]
                    policy = operation["x-operation-policy"]
                    self.assertEqual(operation["operationId"], operation_id)
                    self.assertEqual(operation["x-implementation"], "planned", "built: rewrite the page to call it")
                    self.assertIs(policy["mfa"], True)
                    self.assertEqual(method, "GET", "the planned pages are read-only")
                    self.assertEqual(tuple(policy["roles"]), page["roles"])
                    named = set(re.findall(r"[a-z][a-z_]+", grants)) - {"or"}
                    self.assertEqual(named, set(policy["grants_all"]) | set(policy["grants_any"] or []))
        self.assertGreater(listed, 0)

    def test_finance_pages_are_administrator_only_and_read_only(self):
        finance = {name: page for name, page in self.pages.items() if name.startswith("finance")}
        self.assertEqual(set(finance), {"finance", "finance-journals", "finance-allocation-runs",
                                        "finance-reconciliation"})
        for name, page in finance.items():
            self.assertEqual(page["roles"], ("administrator",), name)
            self.assertTrue(page["gaps"], name)

    def test_doc205_still_has_no_journal_read_so_the_journals_page_lists_none(self):
        journals = [path for path in self.paths if path.startswith("/admin/finance/journal")]
        self.assertEqual(journals, [], "a journal read now exists in DOC-205: list it on the journals page")


if __name__ == "__main__":
    unittest.main()
