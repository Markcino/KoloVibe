"""C2 Finance console (audit WC-02): grants, grant changes and period close over the Gateway's `/admin/finance/*` routes.

Administrator only; strict DOC-205 shapes; fixed copy for refusals; every write takes a fresh Identity step-up proof
for Finance's action digest of the exact command, and an Idempotency-Key from a signed, session-bound intent.
"""

import hashlib
import json
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

DETAIL = "internal finance detail that must never be shown"
TOKEN = secrets.token_urlsafe(48)
CONFIRMATION = secrets.token_urlsafe(18)  # a random stand-in for the administrator's password


def digest(purpose, command):
    """Finance's digest, written out independently (services/finance/service/authority.py action_digest)."""
    canonical = json.dumps({"operation": purpose, "command": command}, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=True)
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def stamp(delta=timedelta(0)):
    return (datetime(2026, 12, 1, tzinfo=timezone.utc) + delta).isoformat()


class FinanceConsoleTests(TestCase):
    def setUp(self):
        self.account = {"id": str(uuid.uuid4()), "email": "admin@example.test",
                        "display_name": "Console administrator", "roles": ["administrator"]}
        self.other = str(uuid.uuid4())
        self.subject = str(uuid.uuid4())
        self.sign_in()

    def sign_in(self, role="administrator"):
        self.account["roles"] = [role]
        with patch("web.views._api", return_value=(202, {"mfa_required": True,
                                                         "challenge_token": secrets.token_urlsafe(48), "expires_in": 300})):
            self.client.post(reverse("login"), {"email": self.account["email"], "password": secrets.token_urlsafe(30)})
        with patch("web.views._api", return_value=(200, {"user": self.account, "access_token": secrets.token_urlsafe(36),
                                                         "refresh_token": str(uuid.uuid4()) + "." + secrets.token_urlsafe(48)})):
            self.assertEqual(self.client.post(reverse("login-mfa"), {"code": "012345"}).status_code, 302)

    def gateway(self, table):
        """Answer by (method, path); every non-`/me` call is recorded with its arguments."""
        calls = []

        def fake(path, **kwargs):
            if path == "/me":
                return 200, dict(self.account)
            calls.append((kwargs.get("method", "GET"), path, kwargs))
            answer = table.get((kwargs.get("method", "GET"), path), (503, {}))
            return answer(kwargs) if callable(answer) else answer
        return fake, calls

    def call(self, method, url, data=None, table=None):
        fake, calls = self.gateway(table or {})
        with patch("web.views._api", side_effect=fake):
            return getattr(self.client, method)(url, data or {}), calls

    # ---- fixtures ------------------------------------------------------------------------------------------------

    def grant(self, **extra):
        return {"id": str(uuid.uuid4()), "account_id": self.other, "grant": "fin_preparer", "environment": "sandbox",
                "granted_at": stamp(), "revoked_at": None, **extra}

    def change(self, **extra):
        command = {"action": "grant", "account_id": self.subject, "grant": "fin_auditor", "environment": "sandbox",
                   "reason_code": "quarterly_review"}
        return {"id": str(uuid.uuid4()), **command, "requested_by": self.other, "requested_at": stamp(),
                "request_digest": digest("finance.grant_change_request", command), "state": "pending",
                "decided_by": None, "decided_at": None, **extra}

    def period(self, **extra):
        return {"id": str(uuid.uuid4()), "book_id": str(uuid.uuid4()), "label": "2026-10",
                "starts_at": "2026-10-01T00:00:00+00:00", "ends_at": "2026-11-01T00:00:00+00:00", "state": "open",
                "earliest_close_at": "2026-11-06T00:00:00+00:00", "close_requested_by": None,
                "close_approved_by": None, "closed_at": None, **extra}

    def intent(self, response):
        return re.search(r'name="intent" value="([^"]+)"', response.content.decode()).group(1)

    def step_up(self, purpose):
        return lambda kwargs: (200, {"step_up_token": TOKEN, "purpose": purpose, "expires_at": stamp()})

    # ---- role and request shape ----------------------------------------------------------------------------------

    def test_a_moderator_is_refused_on_every_finance_page_before_any_gateway_call(self):
        self.client = self.client_class()
        self.sign_in("moderator")
        target = str(uuid.uuid4())
        for url in (reverse("finance"), reverse("finance-grants"), reverse("finance-grant-changes"),
                    reverse("finance-periods"), reverse("finance-grant-change-decision", args=[target]),
                    reverse("finance-period-close", args=[target])):
            for method in ("get", "post"):
                with self.subTest(url=url, method=method):
                    response, calls = self.call(method, url)
                    self.assertIn(response.status_code, (403, 405))
                    self.assertEqual(calls, [])

    def test_the_hub_makes_no_gateway_call_and_links_every_finance_page(self):
        response, calls = self.call("get", reverse("finance"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(calls, [])
        for name in ("finance-grants", "finance-grant-changes", "finance-periods", "finance-journals",
                     "finance-allocation-runs", "finance-reconciliation"):
            self.assertContains(response, f'href="{reverse(name)}"')
        self.assertNotContains(response, "Not available yet</h2><p>This page shows no data")
        self.assertEqual(self.call("get", reverse("finance") + "?x=1")[0].status_code, 400)

    def test_unknown_or_repeated_query_parameters_are_refused_before_any_call(self):
        for url in (reverse("finance-grants") + "?revoked=0", reverse("finance-grants") + "?limit=5",
                    reverse("finance-grants") + "?revoked=1&revoked=1", reverse("finance-grant-changes") + "?limit=1",
                    reverse("finance-periods") + "?book=not-a-uuid", reverse("finance-periods") + "?book_id=x"):
            with self.subTest(url=url):
                response, calls = self.call("get", url)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(calls, [])

    # ---- grants --------------------------------------------------------------------------------------------------

    def test_grants_are_listed_after_a_strict_shape_check(self):
        items = [self.grant(), self.grant(grant="fin_auditor", account_id=self.account["id"])]
        table = {("GET", "/admin/finance/grants"): (200, {"items": items, "next_cursor": None})}
        response, calls = self.call("get", reverse("finance-grants"), table=table)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, items[0]["account_id"])
        self.assertContains(response, "fin_auditor")
        self.assertEqual([call[:2] for call in calls], [("GET", "/admin/finance/grants")])
        self.assertEqual(response["Cache-Control"].count("no-store"), 1)
        revoked = self.grant(revoked_at=stamp(timedelta(days=1)))
        table = {("GET", "/admin/finance/grants?include_revoked=true"): (200, {"items": [revoked], "next_cursor": None})}
        response, calls = self.call("get", reverse("finance-grants") + "?revoked=1", table=table)
        self.assertEqual(response.status_code, 200)
        for bad in ({**items[0], "note": "x"}, {**items[0], "grant": "fin_root"}, {**items[0], "environment": "live"},
                    revoked, {**items[0], "granted_at": "2026-12-01T00:00:00"}):
            with self.subTest(item=bad):
                table = {("GET", "/admin/finance/grants"): (200, {"items": [bad], "next_cursor": None})}
                self.assertEqual(self.call("get", reverse("finance-grants"), table=table)[0].status_code, 503)
        table = {("GET", "/admin/finance/grants"): (200, {"items": [], "next_cursor": "x"})}
        self.assertEqual(self.call("get", reverse("finance-grants"), table=table)[0].status_code, 503)

    def test_a_closed_capability_or_refusal_reads_as_fixed_copy_never_the_service_text(self):
        for status, expected in ((404, 503), (503, 503), (403, 403), (429, 429)):
            table = {("GET", "/admin/finance/grants"): (status, {"detail": DETAIL})}
            response, _ = self.call("get", reverse("finance-grants"), table=table)
            self.assertEqual(response.status_code, expected)
            self.assertNotContains(response, DETAIL, status_code=expected)
        table = {("GET", "/admin/finance/periods"): (403, {"detail": DETAIL, "code": "grant_required"})}
        response, _ = self.call("get", reverse("finance-periods"), table=table)
        self.assertContains(response, "Finance periods are not available to you", status_code=403)
        self.assertNotContains(response, DETAIL, status_code=403)
        for feature in ("grants", "periods"):
            table = {("GET", f"/admin/finance/{feature}"): (403, {"detail": DETAIL, "code": "feature_unavailable"})}
            response, _ = self.call("get", reverse(f"finance-{feature}"), table=table)
            self.assertContains(response, "This feature isn&#x27;t available yet.", status_code=403)
            self.assertNotContains(response, "ask an administrator", status_code=403)
            self.assertNotContains(response, DETAIL, status_code=403)

    def grants_form(self):
        table = {("GET", "/admin/finance/grants"): (200, {"items": [], "next_cursor": None})}
        response, _ = self.call("get", reverse("finance-grants"), table=table)
        return self.intent(response), table

    def test_a_grant_change_request_takes_step_up_for_the_exact_command_and_checks_the_answer(self):
        intent, table = self.grants_form()
        command = {"action": "grant", "account_id": self.subject, "grant": "fin_auditor", "environment": "sandbox",
                   "reason_code": "quarterly_review"}
        expected = digest("finance.grant_change_request", command)
        answer = {**self.change(), "requested_by": self.account["id"], **command, "request_digest": expected}
        table = {**table, ("POST", "/me/step-up"): self.step_up("finance.grant_change_request"),
                 ("POST", "/admin/finance/grants"): (202, answer)}
        form = {"intent": intent, "action": "grant", "account_id": " " + self.subject.upper() + " ",
                "grant": "fin_auditor", "reason_code": "quarterly_review", "current_password": CONFIRMATION}
        response, calls = self.call("post", reverse("finance-grants"), form, table)
        self.assertRedirects(response, reverse("finance-grant-changes"), fetch_redirect_response=False)
        self.assertEqual([call[:2] for call in calls], [("POST", "/me/step-up"), ("POST", "/admin/finance/grants")])
        self.assertEqual(calls[0][2]["data"], {"current_password": CONFIRMATION,
                                               "purpose": "finance.grant_change_request", "resource_id": self.subject,
                                               "action_digest": expected})
        write = calls[1][2]
        self.assertEqual(write["data"], command)
        self.assertEqual(write["step_up_token"], TOKEN)
        self.assertRegex(write["idempotency_key"], r"^[A-Za-z0-9_-]{16,128}$")
        # The same form sent again reuses its key, so Finance answers with the stored result and applies nothing twice.
        _, again = self.call("post", reverse("finance-grants"), form, table)
        self.assertEqual(again[1][2]["idempotency_key"], write["idempotency_key"])
        # An answer that does not match the command is not accepted as success.
        table[("POST", "/admin/finance/grants")] = (202, {**answer, "grant": "fin_preparer"})
        self.assertEqual(self.call("post", reverse("finance-grants"), form, table)[0].status_code, 503)
        table[("POST", "/admin/finance/grants")] = (202, {**answer, "request_digest": "0" * 64})
        self.assertEqual(self.call("post", reverse("finance-grants"), form, table)[0].status_code, 503)

    def test_a_request_is_refused_before_step_up_when_invalid_for_self_or_with_a_tampered_intent(self):
        intent, table = self.grants_form()
        base = {"intent": intent, "action": "grant", "account_id": self.subject, "grant": "fin_auditor",
                "reason_code": "quarterly_review", "current_password": CONFIRMATION}
        for change, status in (({"grant": "fin_root"}, 400), ({"action": "promote"}, 400),
                               ({"account_id": "nope"}, 400), ({"reason_code": "Bad Reason"}, 400),
                               ({"account_id": self.account["id"]}, 409), ({"intent": intent + "x"}, 400),
                               ({"environment": "live"}, 400)):
            with self.subTest(change=change):
                response, calls = self.call("post", reverse("finance-grants"), {**base, **change}, table)
                self.assertEqual(response.status_code, status)
                self.assertNotIn(("POST", "/me/step-up"), [call[:2] for call in calls])
                self.assertNotIn(("POST", "/admin/finance/grants"), [call[:2] for call in calls])

    def test_a_failed_password_confirmation_sends_no_write(self):
        intent, table = self.grants_form()
        form = {"intent": intent, "action": "revoke", "account_id": self.subject, "grant": "fin_auditor",
                "reason_code": "left_team", "current_password": CONFIRMATION}
        for status in (400, 403, 429, 503):
            table[("POST", "/me/step-up")] = (status, {"detail": DETAIL})
            response, calls = self.call("post", reverse("finance-grants"), form, table)
            self.assertEqual(response.status_code, status)
            self.assertContains(response, "could not be confirmed", status_code=status)
            self.assertNotContains(response, DETAIL, status_code=status)
            self.assertEqual([call[:2] for call in calls], [("POST", "/me/step-up")])

    def test_finance_refusal_codes_become_fixed_copy(self):
        intent, table = self.grants_form()
        table[("POST", "/me/step-up")] = self.step_up("finance.grant_change_request")
        form = {"intent": intent, "action": "grant", "account_id": self.subject, "grant": "fin_auditor",
                "reason_code": "quarterly_review", "current_password": CONFIRMATION}
        for status, code, text in ((409, "change_pending", "A change is already waiting"),
                                   (409, "payee_conflict", "This account is a Finance payee"),
                                   (403, "step_up_required", "Confirm your password again"),
                                   (409, "made_up_code", "Something went wrong")):
            table[("POST", "/admin/finance/grants")] = (status, {"detail": DETAIL, "code": code})
            response, _ = self.call("post", reverse("finance-grants"), form, table)
            self.assertContains(response, text, status_code=response.status_code)
            self.assertNotContains(response, DETAIL, status_code=response.status_code)
            self.assertNotContains(response, code, status_code=response.status_code)

    # ---- grant changes -------------------------------------------------------------------------------------------

    def test_pending_changes_offer_a_decision_only_to_a_different_administrator(self):
        theirs, mine = self.change(), self.change(requested_by=self.account["id"])
        about_me = self.change(account_id=self.account["id"])
        table = {("GET", "/admin/finance/grant-changes"): (200, {"items": [theirs, mine, about_me], "next_cursor": None})}
        response, _ = self.call("get", reverse("finance-grant-changes"), table=table)
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn(reverse("finance-grant-change-decision", args=[theirs["id"]]), body)
        self.assertNotIn(reverse("finance-grant-change-decision", args=[mine["id"]]), body)
        self.assertNotIn(reverse("finance-grant-change-decision", args=[about_me["id"]]), body)
        self.assertIn(theirs["request_digest"], body)
        decided = self.change(state="approved", decided_by=self.other, decided_at=stamp())
        for bad in (decided, {**theirs, "state": "pending", "decided_by": self.other}, {**theirs, "request_digest": "x"}):
            table = {("GET", "/admin/finance/grant-changes"): (200, {"items": [bad], "next_cursor": None})}
            self.assertEqual(self.call("get", reverse("finance-grant-changes"), table=table)[0].status_code, 503)

    def test_a_decision_is_bound_to_the_change_and_its_request_digest_with_step_up(self):
        change = self.change()
        table = {("GET", "/admin/finance/grant-changes"): (200, {"items": [change], "next_cursor": None})}
        intent = self.intent(self.call("get", reverse("finance-grant-changes"), table=table)[0])
        path = f"/admin/finance/grant-changes/{change['id']}/decision"
        command = {"change_id": change["id"], "outcome": "approved", "request_digest": change["request_digest"]}
        answer = {**change, "state": "approved", "decided_by": self.account["id"], "decided_at": stamp()}
        table = {("POST", "/me/step-up"): self.step_up("finance.grant_change_decision"), ("POST", path): (202, answer)}
        url = reverse("finance-grant-change-decision", args=[change["id"]])
        response, calls = self.call("post", url, {"intent": intent, "outcome": "approved", "current_password": CONFIRMATION},
                                    table)
        self.assertRedirects(response, reverse("finance-grant-changes"), fetch_redirect_response=False)
        self.assertEqual(calls[0][2]["data"], {"current_password": CONFIRMATION, "purpose": "finance.grant_change_decision",
                                               "resource_id": change["id"],
                                               "action_digest": digest("finance.grant_change_decision", command)})
        self.assertEqual(calls[1][2]["data"], {"outcome": "approved", "request_digest": change["request_digest"]})
        self.assertEqual(calls[1][2]["step_up_token"], TOKEN)
        # The digest comes from the signed intent, never the browser; another change's intent is refused.
        for form, target in (({"intent": intent, "outcome": "approved", "current_password": CONFIRMATION,
                               "request_digest": "0" * 64}, change["id"]),
                             ({"intent": intent, "outcome": "approved", "current_password": CONFIRMATION}, str(uuid.uuid4())),
                             ({"intent": intent, "outcome": "maybe", "current_password": CONFIRMATION}, change["id"])):
            response, calls = self.call("post", reverse("finance-grant-change-decision", args=[target]), form, table)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(calls, [])
        table[("POST", path)] = (202, {**answer, "decided_by": self.other})
        self.assertEqual(self.call("post", url, {"intent": intent, "outcome": "approved", "current_password": CONFIRMATION},
                                   table)[0].status_code, 503)
        self.assertEqual(self.call("get", url)[0].status_code, 405)

    # ---- periods -------------------------------------------------------------------------------------------------

    def test_periods_offer_only_the_close_step_the_viewer_may_take(self):
        due = self.period()
        early = self.period(label="2099-01", earliest_close_at="2099-02-06T00:00:00+00:00")
        theirs = self.period(label="2026-09", state="closing", close_requested_by=self.other)
        mine = self.period(label="2026-08", state="closing", close_requested_by=self.account["id"])
        closed = self.period(label="2026-07", state="closed", close_requested_by=self.other,
                             close_approved_by=self.account["id"], closed_at=stamp())
        table = {("GET", "/admin/finance/periods"): (200, {"items": [due, early, theirs, mine, closed],
                                                             "next_cursor": None})}
        response, _ = self.call("get", reverse("finance-periods"), table=table)
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        for item, offered in ((due, True), (early, False), (theirs, True), (mine, False), (closed, False)):
            self.assertEqual(reverse("finance-period-close", args=[item["id"]]) in body, offered, item["label"])
        self.assertIn('value="close-request"', body)
        self.assertIn('value="close-approval"', body)
        for bad in ({**due, "state": "closing"}, {**closed, "closed_at": None}, {**due, "label": "x" * 33}):
            table = {("GET", "/admin/finance/periods"): (200, {"items": [bad], "next_cursor": None})}
            self.assertEqual(self.call("get", reverse("finance-periods"), table=table)[0].status_code, 503)
        book = str(uuid.uuid4())
        table = {("GET", f"/admin/finance/periods?book_id={book}"): (200, {"items": [due], "next_cursor": None})}
        self.assertEqual(self.call("get", reverse("finance-periods") + f"?book={book}", table=table)[0].status_code, 503)

    def test_a_close_request_takes_step_up_for_the_period_and_the_operation_is_bound_to_the_intent(self):
        period = self.period()
        table = {("GET", "/admin/finance/periods"): (200, {"items": [period], "next_cursor": None})}
        intent = self.intent(self.call("get", reverse("finance-periods"), table=table)[0])
        path = f"/admin/finance/periods/{period['id']}/close-request"
        answer = {**period, "state": "closing", "close_requested_by": self.account["id"]}
        table = {("POST", "/me/step-up"): self.step_up("finance.period_close_request"), ("POST", path): (202, answer)}
        url = reverse("finance-period-close", args=[period["id"]])
        form = {"intent": intent, "op": "close-request", "current_password": CONFIRMATION}
        response, calls = self.call("post", url, form, table)
        self.assertRedirects(response, reverse("finance-periods"), fetch_redirect_response=False)
        self.assertEqual(calls[0][2]["data"], {
            "current_password": CONFIRMATION, "purpose": "finance.period_close_request", "resource_id": period["id"],
            "action_digest": digest("finance.period_close_request", {"period_id": period["id"]})})
        self.assertEqual(calls[1][:2], ("POST", path))
        self.assertEqual(calls[1][2]["data"], {})
        # A request intent cannot be turned into an approval, or used for another period.
        for bad, target in (({**form, "op": "close-approval"}, period["id"]), (form, str(uuid.uuid4())),
                            ({**form, "op": "reopen"}, period["id"])):
            response, calls = self.call("post", reverse("finance-period-close", args=[target]), bad, table)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(calls, [])
        table[("POST", path)] = (409, {"detail": DETAIL, "code": "close_lag_not_elapsed"})
        response, _ = self.call("post", url, form, table)
        self.assertContains(response, "This period cannot be closed yet", status_code=409)
        table[("POST", path)] = (202, {**answer, "state": "closed"})
        self.assertEqual(self.call("post", url, form, table)[0].status_code, 503)

    def test_a_close_approval_checks_the_approver_in_the_answer(self):
        period = self.period(state="closing", close_requested_by=self.other)
        table = {("GET", "/admin/finance/periods"): (200, {"items": [period], "next_cursor": None})}
        intent = self.intent(self.call("get", reverse("finance-periods"), table=table)[0])
        path = f"/admin/finance/periods/{period['id']}/close-approval"
        answer = {**period, "state": "closed", "close_approved_by": self.account["id"], "closed_at": stamp()}
        table = {("POST", "/me/step-up"): self.step_up("finance.period_close_approval"), ("POST", path): (202, answer)}
        form = {"intent": intent, "op": "close-approval", "current_password": CONFIRMATION}
        url = reverse("finance-period-close", args=[period["id"]])
        response, calls = self.call("post", url, form, table)
        self.assertRedirects(response, reverse("finance-periods"), fetch_redirect_response=False)
        self.assertEqual(calls[0][2]["data"]["purpose"], "finance.period_close_approval")
        table[("POST", path)] = (202, {**answer, "close_approved_by": self.other})
        self.assertEqual(self.call("post", url, form, table)[0].status_code, 503)
