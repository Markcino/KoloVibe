"""The console's C2 pages (#317) must name real DOC-205 operations, and call the reads that are built.

`apps/web_django/web/planned_operations.py` lists, per page, the contract operations each page waits for
(`operations`) and the built reads it already calls through the Gateway (`reads`), with the grant each needs. This
test keeps that list honest: every operation must exist in DOC-205 with the same method and operationId, still carry
the `x-implementation` marker the page names (`planned`, or `local` for a built route), and need exactly the grants and
step-up the page names, and every page's roles must be the roles the contract allows. A page may wait for a write that
is built but cannot succeed, never for a built read: when a read is built, this test fails so the page is rewritten
to call it.

The test also keeps the console honest about the Gateway (audit WC-11): every `admin/*` route the Gateway declares
(services/gateway/service/routes/*.py) must be called by a console module or listed in `GATEWAY_GAPS` with the finding
that tracks it; the built Finance pages (`FINANCE_BUILT`) must name routed DOC-205 operations that `finance_views.py`
calls; and page text may not say a route is not routed, or that the Gateway does not attest a step-up proof, when the
Gateway does.
"""

import importlib.util
import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "docs/architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml"
MODULE = ROOT / "apps/web_django/web/planned_operations.py"
CONSOLE = ROOT / "apps/web_django/web"
GATEWAY = ROOT / "services/gateway/service"
# A console call built by concatenation, which the literal scan below cannot see (web/invitation_views.py).
CALLED_INDIRECTLY = {"/admin/moderator-invitations/{}/revoke"}
# Wording that claims a Gateway route or step-up attestation is missing.
NOT_ROUTED = re.compile(r"not routed|routes no|no gateway route", re.IGNORECASE)
NOT_ATTESTED = re.compile(r"does not attest|attests no|not attested|no gateway-attested", re.IGNORECASE)


def load_module():
    spec = importlib.util.spec_from_file_location("planned_operations", MODULE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_pages():
    return load_module().PAGES


def normalize(path):
    """`/admin/x/{}` for a Gateway or console path: every path parameter becomes `{}`, any query is dropped."""
    return re.sub(r"<[^>]+>|\{[^}]*\}", "{}", path.split("?", 1)[0]).rstrip("/")


def gateway_admin_routes():
    routed = set()
    for source in sorted((GATEWAY / "routes").glob("*.py")):
        for match in re.finditer(r"""f?["'](?:api/v1/)?(admin/[^"'?]+)["']""", source.read_text(encoding="utf-8")):
            routed.add(normalize("/" + match.group(1)))
    return routed


def console_calls():
    """Gateway paths the console's modules name as string literals (plain data in planned_operations.py excluded)."""
    called = set(CALLED_INDIRECTLY)
    for source in sorted(CONSOLE.glob("*.py")):
        if source.name in ("urls.py", "planned_operations.py"):
            continue
        for match in re.finditer(r"""f?["'](/admin/[^"'?]*)""", source.read_text(encoding="utf-8")):
            called.add(normalize(match.group(1)))
    return called


def attested_operations():
    """DOC-205 operationIds whose Events step-up proof the Gateway consumes and attests (events.py STEP_UP)."""
    source = (GATEWAY / "events.py").read_text(encoding="utf-8")
    block = re.search(r"^STEP_UP = \{(.*?)^\}", source, re.MULTILINE | re.DOTALL)
    return set(re.findall(r'"(p2_[a-z0-9_]+)"', block.group(1))) if block else set()


def page_text(page):
    return " ".join((page["summary"], *page["gaps"]))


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
        # Revocation is offered now (audit WC-04): the ticket page links to Events enforcement, which calls it.
        self.assertEqual(self.pages["events-ticket-revocation"]["operations"], ())

    def test_planned_finance_pages_are_administrator_only_and_read_only(self):
        finance = {name: page for name, page in self.pages.items() if name.startswith("finance")}
        self.assertEqual(set(finance), {"finance-journals", "finance-allocation-runs", "finance-reconciliation"})
        for name, page in finance.items():
            self.assertEqual(page["roles"], ("administrator",), name)
            self.assertTrue(page["gaps"], name)

    def test_built_finance_pages_call_routed_doc205_operations_with_their_grants_and_step_up(self):
        built = load_module().FINANCE_BUILT
        routed = gateway_admin_routes()
        source = (CONSOLE / "finance_views.py").read_text(encoding="utf-8")
        called = {normalize(match) for match in re.findall(r"""["'](/admin/finance/[^"'?]*)""", source)}
        for name, operations in built.items():
            for method, path, operation_id, grants, marker in operations:
                with self.subTest(page=name, operation=operation_id):
                    operation = self.paths[path][method.lower()]
                    policy = operation["x-operation-policy"]
                    self.assertEqual(operation["operationId"], operation_id)
                    self.assertEqual(marker, "local")
                    self.assertEqual(operation["x-implementation"], "local")
                    self.assertEqual(tuple(policy["roles"]), ("administrator",))
                    self.assertIs(policy["mfa"], True)
                    named = set(re.findall(r"[a-z]+_[a-z_]+", grants))
                    self.assertEqual(named, set(policy["grants_all"]) | set(policy["grants_any"] or []))
                    self.assertEqual("step-up" in grants, bool(policy.get("step_up")))
                    self.assertIn(normalize(path), routed, "the Gateway no longer routes this operation")
                    self.assertIn(normalize(path), called, "the Finance page does not call this operation")
        finance_routes = {path for path in routed if path.startswith("/admin/finance/")}
        listed = {normalize(path) for operations in built.values() for _m, path, *_rest in operations}
        self.assertEqual(finance_routes, listed, "a Finance admin route is routed but no Finance page lists it")

    def test_every_gateway_admin_route_is_called_by_the_console_or_listed_as_a_known_gap(self):
        gaps = load_module().GATEWAY_GAPS
        routed, called = gateway_admin_routes(), console_calls()
        self.assertGreater(len(routed), 20)
        uncovered = sorted(routed - called - set(gaps))
        self.assertEqual(uncovered, [], "a Gateway admin route has no console page and is not listed in GATEWAY_GAPS")
        for path, finding in gaps.items():
            with self.subTest(path=path):
                self.assertIn(path, routed, "GATEWAY_GAPS lists a path the Gateway does not route")
                self.assertNotIn(path, called, "GATEWAY_GAPS lists a path the console now calls: remove it")
                self.assertTrue(finding)
        for path in CALLED_INDIRECTLY:
            self.assertIn(path, routed)

    def test_page_text_never_says_a_routed_operation_is_not_routed(self):
        routed = gateway_admin_routes()
        for name, page in self.pages.items():
            text = page_text(page)
            with self.subTest(page=name):
                listed = {normalize(path) for _m, path, *_rest in page["operations"] + page.get("reads", ())}
                if listed & routed:
                    self.assertIsNone(NOT_ROUTED.search(text), "the page says a route is missing that is routed")
                # "routes no `/admin/x/*`" is stale as soon as anything under /admin/x/ is routed.
                for prefix in re.findall(r"`(/admin/[a-z0-9/_-]+)/\*`", text):
                    if any(path.startswith(prefix + "/") for path in routed):
                        self.assertIsNone(NOT_ROUTED.search(text), f"{prefix}/* is routed now")

    def test_no_console_text_says_the_gateway_does_not_attest_a_step_up_it_attests(self):
        attested = attested_operations()
        self.assertTrue({"p2_post_admin_refunds_id_claim", "p2_post_admin_refunds_id_decision",
                         "p2_post_admin_tickets_id_revoke"} <= attested)
        for name, page in self.pages.items():
            named = {operation_id for _m, _p, operation_id, *_rest in page["operations"] + page.get("reads", ())}
            named |= set(re.findall(r"p2_[a-z0-9_]+", page_text(page)))
            with self.subTest(page=name):
                if named & attested or name.startswith("events-"):
                    self.assertIsNone(NOT_ATTESTED.search(page_text(page)))
        sources = [*CONSOLE.glob("*.py"), *(ROOT / "apps/web_django/templates").glob("events_*.html"),
                   ROOT / "apps/web_django/README.md"]
        for source in sources:
            with self.subTest(source=source.name):
                self.assertIsNone(NOT_ATTESTED.search(source.read_text(encoding="utf-8")),
                                  "stale wording: the Gateway attests the Events step-up proof (PR #455)")

    def test_events_and_advertising_review_pages_are_for_moderators_and_administrators(self):
        for name in ("events-refunds", "events-ticket-revocation", "advertising-fraud"):
            self.assertEqual(self.pages[name]["roles"], ("moderator", "administrator"), name)
            self.assertTrue(self.pages[name]["gaps"], name)

    def test_doc205_still_has_no_journal_read_so_the_journals_page_lists_none(self):
        journals = [path for path in self.paths if path.startswith("/admin/finance/journal")]
        self.assertEqual(journals, [], "a journal read now exists in DOC-205: list it on the journals page")


if __name__ == "__main__":
    unittest.main()
