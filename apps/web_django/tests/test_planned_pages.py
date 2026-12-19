"""C2 consoles (#317): pages whose owning service has no staff read route yet.

They must say "not available", name the planned contract operation, make no Gateway call beyond the session check,
refuse a role the page does not allow, and accept nothing but a bare GET.
"""

import secrets
import uuid
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from web.planned_operations import PAGES

# The Finance hub, grants and periods are real pages now (test_finance_console.py); these three still wait for reads.
FINANCE = ("finance-journals", "finance-allocation-runs", "finance-reconciliation")
# The Events pages now call the Gateway (test_event_review.py); only ad fraud is still a planned review page.
REVIEW = ("advertising-fraud",)


class PlannedPageTests(TestCase):
    def setUp(self):
        self.account = {"id": str(uuid.uuid4()), "email": "admin@example.test",
                        "display_name": "Console administrator", "roles": ["administrator"]}

    def sign_in(self, role):
        self.account["roles"] = [role]
        with patch("web.views._api", return_value=(202, {"mfa_required": True,
                                                         "challenge_token": secrets.token_urlsafe(48), "expires_in": 300})):
            self.client.post(reverse("login"), {"email": self.account["email"], "password": secrets.token_urlsafe(30)})
        with patch("web.views._api", return_value=(200, {"user": self.account, "access_token": secrets.token_urlsafe(36),
                                                         "refresh_token": str(uuid.uuid4()) + "." + secrets.token_urlsafe(48)})):
            self.assertEqual(self.client.post(reverse("login-mfa"), {"code": "012345"}).status_code, 302)

    def request(self, method, path, data=None):
        calls = []

        def fake(request_path, **kwargs):
            if request_path == "/me":
                return 200, dict(self.account)
            calls.append(request_path)
            return 503, {}
        with patch("web.views._api", side_effect=fake):
            return getattr(self.client, method)(path, data or {}), calls

    def test_every_finance_page_is_a_planned_administrator_only_page(self):
        for name in FINANCE:
            self.assertEqual(PAGES[name]["roles"], ("administrator",), name)

    def test_only_pages_without_built_reads_are_served_as_planned(self):
        # A built read a planned page does not call yet must be a tracked Gateway gap (audit BE-26: the ad fraud
        # reads, WC-06), so the page cannot silently stay planned.
        from web.planned_operations import GATEWAY_GAPS

        for name in FINANCE + REVIEW:
            for _method, path, *_rest in PAGES[name].get("reads", ()):
                self.assertIn(path.replace("{id}", "{}"), GATEWAY_GAPS, name)

    def test_an_administrator_sees_not_available_and_the_planned_operations_with_no_gateway_call(self):
        self.sign_in("administrator")
        for name in FINANCE + REVIEW:
            with self.subTest(page=name):
                response, calls = self.request("get", reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(calls, [])
                body = response.content.decode()
                self.assertIn("Not available yet", body)
                self.assertNotIn("<form", body.split("<main", 1)[-1].split("</main>", 1)[0])
                for _method, path, operation_id, _grants, _marker in PAGES[name]["operations"]:
                    self.assertIn(path, body)
                    self.assertIn(operation_id, body)
                self.assertEqual(response["Cache-Control"].count("no-store"), 1)

    def test_the_finance_overview_links_each_finance_page_and_the_nav_offers_it_to_administrators_only(self):
        self.sign_in("administrator")
        response, _ = self.request("get", reverse("finance"))
        for name in FINANCE:
            self.assertContains(response, f'href="{reverse(name)}"')
        response, _ = self.request("get", reverse("account"))
        self.assertContains(response, f'href="{reverse("finance")}"')
        self.client = self.client_class()
        self.sign_in("moderator")
        response, _ = self.request("get", reverse("account"))
        self.assertNotContains(response, f'href="{reverse("finance")}"')

    def test_a_moderator_is_refused_before_anything_is_shown(self):
        self.sign_in("moderator")
        for name in FINANCE:
            with self.subTest(page=name):
                response, calls = self.request("get", reverse(name))
                self.assertEqual(response.status_code, 403)
                self.assertNotIn("Planned operations", response.content.decode())
                self.assertEqual(calls, [])

    def test_a_moderator_sees_the_events_and_advertising_review_pages_with_no_gateway_call(self):
        self.sign_in("moderator")
        for name in REVIEW:
            with self.subTest(page=name):
                self.assertEqual(PAGES[name]["roles"], ("moderator", "administrator"))
                response, calls = self.request("get", reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "Not available yet")
                self.assertEqual(calls, [])
        response, _ = self.request("get", reverse("account"))
        for name in ("events-refunds", "advertising-fraud"):
            self.assertContains(response, f'href="{reverse(name)}"')

    def test_query_parameters_and_unsafe_methods_are_refused(self):
        self.sign_in("administrator")
        for name in FINANCE + REVIEW:
            with self.subTest(page=name):
                response, calls = self.request("get", reverse(name) + "?cursor=" + str(uuid.uuid4()))
                self.assertEqual(response.status_code, 400)
                for method in ("post", "put", "patch", "delete"):
                    response, more = self.request(method, reverse(name))
                    self.assertEqual(response.status_code, 405)
                    calls += more
                self.assertEqual(calls, [])
