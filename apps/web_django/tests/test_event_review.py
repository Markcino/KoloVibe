"""C2 Events review pages (#317): refund review and the staff ticket read over the Gateway.

The reads call the DOC-205 `local` operations (p2_get_admin_refunds, p2_get_admin_refunds_id, p2_get_admin_tickets_id),
show nothing the schema does not allow and read every refusal as fixed copy (403 and 404 as "not available to you",
anything else as unavailable). Claim, decision and revocation (audit WC-04) are covered by test_events_admin.py.
"""

import secrets
import uuid
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from web.event_views import valid_refund, valid_refund_page, valid_ticket


def refund(**extra):
    return {"id": str(uuid.uuid4()), "state": "under_review", "version": 2, "order_id": str(uuid.uuid4()),
            "payment_id": str(uuid.uuid4()), "money": {"amount": "12.50", "currency": "LRD"},
            "reason_code": "event_not_as_described", "created_at": "2026-12-18T10:00:00+00:00",
            "kind": "buyer_request", "ticket_ids": [str(uuid.uuid4())], "approvals": 0, "approvals_required": 1,
            **extra}


def ticket(ticket_id, **extra):
    return {"id": str(ticket_id), "state": "issued", "version": 3, "event_id": str(uuid.uuid4()),
            "order_id": str(uuid.uuid4()), "ticket_type_id": str(uuid.uuid4()), "event_title": "<b>Gala</b> night",
            "starts_at": "2027-01-10T18:00:00+00:00", "admission_state": "not_admitted", **extra}


class EventReviewTests(TestCase):
    def setUp(self):
        self.account = {"id": str(uuid.uuid4()), "email": "admin@example.test",
                        "display_name": "Console administrator", "roles": ["administrator"]}

    def sign_in(self, role="moderator"):
        self.account["roles"] = [role]
        with patch("web.views._api", return_value=(202, {"mfa_required": True,
                                                         "challenge_token": secrets.token_urlsafe(48), "expires_in": 300})):
            self.client.post(reverse("login"), {"email": self.account["email"], "password": secrets.token_urlsafe(30)})
        with patch("web.views._api", return_value=(200, {"user": self.account, "access_token": secrets.token_urlsafe(36),
                                                         "refresh_token": str(uuid.uuid4()) + "." + secrets.token_urlsafe(48)})):
            self.assertEqual(self.client.post(reverse("login-mfa"), {"code": "012345"}).status_code, 302)

    def request(self, path, answers, method="get", data=None):
        """`answers` maps a Gateway path to (status, body); every call is recorded with its method and token."""
        calls = []

        def fake(request_path, **kwargs):
            if request_path == "/me":
                return 200, dict(self.account)
            calls.append((request_path, kwargs.get("method", "GET"), bool(kwargs.get("token"))))
            return answers.get(request_path, (503, {}))
        with patch("web.views._api", side_effect=fake):
            return getattr(self.client, method)(path, data or {}), calls

    @staticmethod
    def main(response):
        return response.content.decode().split("<main", 1)[-1].split("</main>", 1)[0]

    # --- refund review queue ------------------------------------------------------------------------------------------

    def test_the_queue_lists_refunds_from_the_gateway_with_no_buyer_identity_and_no_form(self):
        self.sign_in()
        items = [refund(), refund(kind="event_cancellation", approvals_required=2, approvals=1)]
        response, calls = self.request(reverse("events-refunds"),
                                       {"/admin/refunds": (200, {"items": items, "next_cursor": None})})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(calls, [("/admin/refunds", "GET", True)])
        body = self.main(response)
        for item in items:
            self.assertIn(reverse("events-refund", args=[item["id"]]), body)
        self.assertIn("12.50 LRD", body)
        self.assertIn("1 of 2", body)
        self.assertNotIn("<form", body)
        self.assertEqual(response["Cache-Control"].count("no-store"), 1)

    def test_the_queue_pages_with_a_validated_cursor(self):
        self.sign_in()
        items = [refund(), refund()]
        cursor = str(uuid.uuid4())
        response, calls = self.request(reverse("events-refunds") + "?cursor=" + cursor, {
            f"/admin/refunds?cursor={cursor}": (200, {"items": items, "next_cursor": items[-1]["id"]})})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(calls, [(f"/admin/refunds?cursor={cursor}", "GET", True)])
        self.assertContains(response, "cursor=" + items[-1]["id"])
        self.assertContains(response, "First page")

    def test_bad_queries_are_refused_before_any_gateway_call(self):
        self.sign_in()
        for query in ("?cursor=not-a-uuid", "?assignment=me", f"?cursor={uuid.uuid4()}&cursor={uuid.uuid4()}",
                      "?limit=5"):
            with self.subTest(query=query):
                response, calls = self.request(reverse("events-refunds") + query, {})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(calls, [])
        response, calls = self.request(reverse("events-refund", args=[uuid.uuid4()]) + "?x=1", {})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(calls, [])

    def test_a_malformed_or_overlong_answer_is_never_shown(self):
        self.sign_in()
        leaked = refund(buyer_email="buyer@example.test")
        for page in ({"items": [leaked], "next_cursor": None},
                     {"items": [refund()], "next_cursor": None, "extra": 1},
                     {"items": [refund(money={"amount": "1e9", "currency": "LRD"})], "next_cursor": None},
                     {"items": [refund(state="Under Review")], "next_cursor": None},
                     {"items": [refund()], "next_cursor": str(uuid.uuid4())},
                     {"items": [refund(ticket_ids=["x"])], "next_cursor": None},
                     {"items": []}):
            with self.subTest(page=page):
                response, _ = self.request(reverse("events-refunds"), {"/admin/refunds": (200, page)})
                self.assertEqual(response.status_code, 503)
                self.assertNotIn("buyer@example.test", response.content.decode())
                self.assertContains(response, "Events review is unavailable", status_code=503)

    def test_refusals_read_as_fixed_copy_and_never_echo_the_gateway(self):
        self.sign_in()
        for status, expected, shown in ((403, 403, "not available to you"), (404, 404, "not available to you"),
                                        (503, 503, "Events review is unavailable"),
                                        (500, 503, "Events review is unavailable"),
                                        (409, 503, "Events review is unavailable")):
            with self.subTest(status=status):
                response, _ = self.request(reverse("events-refunds"), {
                    "/admin/refunds": (status, {"detail": "A refund review grant is required <script>",
                                                "code": "review_grant_required"})})
                self.assertEqual(response.status_code, expected)
                self.assertContains(response, shown, status_code=expected)
                self.assertNotIn("review_grant_required", response.content.decode())
                self.assertNotIn("<script>", response.content.decode())

    def test_an_expired_gateway_session_signs_the_reviewer_out(self):
        self.sign_in()
        response, _ = self.request(reverse("events-refunds"), {"/admin/refunds": (401, {})})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/login/?expired=1")

    # --- one refund -------------------------------------------------------------------------------------------------

    def test_one_refund_is_shown_with_its_claim_and_decision_forms_and_links_its_tickets(self):
        self.sign_in("administrator")
        item = refund()
        response, calls = self.request(reverse("events-refund", args=[item["id"]]),
                                       {f"/admin/refunds/{item['id']}": (200, item)})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(calls, [(f"/admin/refunds/{item['id']}", "GET", True)])
        body = self.main(response)
        self.assertIn(item["order_id"], body)
        self.assertIn(item["payment_id"], body)
        self.assertIn(reverse("events-ticket", args=[item["ticket_ids"][0]]), body)
        # WC-04: the Gateway attests the Events step-up proof (PR #455); the page offers claim and decision forms.
        self.assertNotIn("does not attest", body)
        self.assertEqual(body.count('method="post"'), 2)
        self.assertIn('value="claim"', body)
        self.assertIn('value="decision"', body)

    def test_a_refund_with_another_id_or_unknown_fields_is_not_shown(self):
        self.sign_in()
        target = uuid.uuid4()
        for item in (refund(), refund(id=str(target), approver_account_id=str(uuid.uuid4()))):
            with self.subTest(item=item):
                response, _ = self.request(reverse("events-refund", args=[target]),
                                           {f"/admin/refunds/{target}": (200, item)})
                self.assertEqual(response.status_code, 503)

    def test_an_unknown_refund_reads_like_one_the_reviewer_may_not_see(self):
        self.sign_in()
        target = uuid.uuid4()
        missing, _ = self.request(reverse("events-refund", args=[target]), {f"/admin/refunds/{target}": (404, {})})
        refused, _ = self.request(reverse("events-refund", args=[target]), {f"/admin/refunds/{target}": (403, {})})
        self.assertEqual(self.main(missing), self.main(refused))

    # --- ticket revocation and the staff ticket read ------------------------------------------------------------------

    def test_the_revocation_page_makes_no_gateway_call_and_offers_a_ticket_lookup(self):
        self.sign_in()
        response, calls = self.request(reverse("events-ticket-revocation"), {})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(calls, [])
        body = self.main(response)
        self.assertIn(reverse("events-enforcement"), body)
        self.assertNotIn("not available yet", body)
        self.assertNotIn("cannot succeed", body)
        self.assertNotIn("attests no", body)
        self.assertEqual(body.count("<form"), 1)
        self.assertIn('<form method="get"', body)
        self.assertNotIn('method="post"', body)

    def test_the_lookup_opens_a_valid_ticket_id_and_refuses_anything_else(self):
        self.sign_in()
        target = uuid.uuid4()
        response, calls = self.request(reverse("events-ticket-revocation") + f"?ticket={str(target).upper()}", {})
        self.assertRedirects(response, reverse("events-ticket", args=[target]), fetch_redirect_response=False)
        self.assertEqual(calls, [])
        response, calls = self.request(reverse("events-ticket-revocation") + "?ticket=../admin", {})
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "8-4-4-4-12", status_code=400)
        response, calls = self.request(reverse("events-ticket-revocation") + "?other=1", {})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(calls, [])

    def test_the_staff_ticket_read_shows_the_version_and_escapes_the_title(self):
        self.sign_in()
        target = uuid.uuid4()
        response, calls = self.request(reverse("events-ticket", args=[target]),
                                       {f"/admin/tickets/{target}": (200, ticket(target))})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(calls, [(f"/admin/tickets/{target}", "GET", True)])
        body = self.main(response)
        self.assertIn("&lt;b&gt;Gala&lt;/b&gt; night", body)
        self.assertNotIn("<b>Gala</b>", body)
        self.assertIn("the version a revocation must name", body)
        self.assertNotIn("<form", body)

    def test_a_ticket_answer_with_a_credential_or_buyer_is_not_shown(self):
        self.sign_in()
        target = uuid.uuid4()
        for item in (ticket(target, credential="secret-qr"), ticket(target, account_id=str(uuid.uuid4())),
                     ticket(uuid.uuid4()), ticket(target, admission_state="maybe")):
            with self.subTest(item=item):
                response, _ = self.request(reverse("events-ticket", args=[target]),
                                           {f"/admin/tickets/{target}": (200, item)})
                self.assertEqual(response.status_code, 503)
                self.assertNotIn("secret-qr", response.content.decode())

    def test_a_ticket_refusal_reads_as_no_access(self):
        self.sign_in()
        target = uuid.uuid4()
        for status in (403, 404):
            response, _ = self.request(reverse("events-ticket", args=[target]), {f"/admin/tickets/{target}": (status, {})})
            self.assertEqual(response.status_code, status)
            self.assertContains(response, "This ticket is not available to you", status_code=status)

    # --- methods, roles ---------------------------------------------------------------------------------------------

    def test_unsafe_methods_are_refused_on_every_events_page_with_no_gateway_call(self):
        self.sign_in()
        target = uuid.uuid4()
        for path in (reverse("events-refunds"), reverse("events-refund", args=[target]),
                     reverse("events-ticket-revocation"), reverse("events-ticket", args=[target])):
            for method in ("post", "put", "patch", "delete"):
                if method == "post" and path == reverse("events-refund", args=[target]):
                    continue  # claim and decision (audit WC-04); test_events_admin.py covers them
                with self.subTest(path=path, method=method):
                    response, calls = self.request(path, {}, method=method)
                    self.assertEqual(response.status_code, 405)
                    self.assertEqual(calls, [])


class EventValidatorTests(TestCase):
    def test_minimal_refund_is_valid_and_bounds_are_enforced(self):
        minimal = {key: value for key, value in refund().items()
                   if key in {"id", "state", "version", "order_id", "reason_code", "created_at"}}
        self.assertTrue(valid_refund(minimal))
        self.assertFalse(valid_refund({**minimal, "version": 0}))
        self.assertFalse(valid_refund({**minimal, "version": True}))
        self.assertFalse(valid_refund({**minimal, "approvals": 3}))
        # Audit BE-06: the staff delivery state of an approved refund, and Finance's refusal code once it stopped.
        self.assertTrue(valid_refund({**minimal, "delivery_state": "delivery_failed",
                                      "delivery_failure_code": "refund_amount_zero"}))
        self.assertFalse(valid_refund({**minimal, "delivery_state": "sent"}))
        self.assertFalse(valid_refund({**minimal, "delivery_failure_code": "Bad Code"}))
        self.assertFalse(valid_refund({**minimal, "created_at": "2026-12-18T10:00:00"}))
        self.assertFalse(valid_refund({**minimal, "kind": "other"}))
        self.assertFalse(valid_refund({**minimal, "ticket_ids": [str(uuid.uuid4())] * 2}))
        self.assertFalse(valid_refund_page({"items": [minimal] * 101, "next_cursor": None}, None))
        self.assertFalse(valid_refund_page({"items": [minimal, minimal], "next_cursor": None}, None))
        self.assertFalse(valid_refund_page({"items": [minimal], "next_cursor": None}, minimal["id"]))
        self.assertFalse(valid_ticket(ticket(uuid.uuid4(), event_title="x" * 201), None))
