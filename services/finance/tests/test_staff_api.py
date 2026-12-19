"""Issues 314 and 317: the Finance staff API. Gateway-only, MFA administrator with a verified email, Gateway-attested
step-up bound to Finance's own command, two administrators and two people still enforced, idempotent writes and a
per-administrator budget."""
import json
import uuid
from datetime import datetime, timezone
from unittest.mock import patch

from django.test import RequestFactory
from django.urls import resolve

from service import authority, ledger, periods, staff_api
from service.models import (FinanceAuthorityAudit, FinanceGrantChange, FinanceStaffAttempt, FinanceStaffIdempotency,
                            Period)
from service.service_auth import CALLER_PATHS

from .support import ADMIN_1, ADMIN_2, APPROVER_STAFF, PREPARER, LedgerTestCase, change_grant, close_staff

ALICE = uuid.UUID(int=0xB1)
KEY_1, KEY_2 = "idempotency-key-0001", "idempotency-key-0002"


def attest(actor, purpose, resource, command):
    """What the Gateway puts in the envelope after Identity accepted the proof for exactly this action."""
    return {"account_id": str(actor), "purpose": purpose, "resource_id": str(resource),
            "action_digest": authority.action_digest(purpose, command)}


class StaffApiTests(LedgerTestCase):
    def setUp(self):
        super().setUp()
        self.past = ledger.open_period(self.book, "2025-01", datetime(2025, 1, 1, tzinfo=timezone.utc),
                                       datetime(2025, 2, 1, tzinfo=timezone.utc))

    def call(self, operation, data, *, actor=ADMIN_1, role="administrator", mfa=True, email=True, key=None,
             step_up=None, caller="gateway", raw=None):
        envelope = {"actor_id": str(actor), "role": role, "mfa_verified": mfa, "email_verified": email,
                    "idempotency_key": key, "origin": None, "data": data, "step_up": step_up}
        path = f"/internal/finance/{operation}"
        request = RequestFactory().post(path, data=raw if raw is not None else json.dumps(envelope).encode(),
                                        content_type="application/json")
        request.service_caller = caller
        response = staff_api.dispatch(request, operation)
        return response.status_code, json.loads(response.content)

    def grant_request(self, subject=ALICE, grant="fin_preparer", *, actor=ADMIN_1, key=KEY_1, step_up=True, **extra):
        data = {"action": "grant", "account_id": str(subject), "grant": grant, "environment": "sandbox",
                "reason_code": "onboarding", **extra}
        proof = attest(actor, authority.REQUEST_PURPOSE, subject, data) if step_up is True else step_up
        return self.call("staff_grant_change_request", data, actor=actor, key=key, step_up=proof)

    def decide(self, change, *, actor=ADMIN_2, outcome="approved", key=KEY_2, step_up=True):
        data = {"change_id": change["id"], "outcome": outcome, "request_digest": change["request_digest"]}
        proof = attest(actor, authority.DECISION_PURPOSE, change["id"], data) if step_up is True else step_up
        return self.call("staff_grant_change_decide", data, actor=actor, key=key, step_up=proof)

    # ---- routing and envelope ---------------------------------------------------------------------------------
    def test_only_the_gateway_reaches_exactly_the_staff_paths(self):
        self.assertEqual(set(CALLER_PATHS["gateway"]) - {"/internal/probe"}, set(staff_api.PATHS))
        for path in staff_api.PATHS:
            self.assertEqual(resolve(path).func, staff_api.dispatch)
            self.assertNotIn(path, CALLER_PATHS["events"])
        self.assertEqual(self.call("staff_grant_list", {}, caller="events")[0], 403)
        self.assertEqual(self.call("unknown", {})[0], 404)

    def test_only_an_mfa_administrator_with_a_verified_email_is_served(self):
        for kwargs, code in (({"role": "moderator"}, "administrator_mfa_required"),
                             ({"mfa": False}, "administrator_mfa_required"),
                             ({"email": False}, "verified_email_required")):
            with self.subTest(kwargs):
                self.assertEqual(self.call("staff_grant_list", {}, **kwargs), (403, {
                    "detail": "Finance staff request refused", "code": code}))
        self.assertFalse(FinanceAuthorityAudit.objects.exists())

    def test_malformed_envelopes_and_unknown_fields_are_refused(self):
        self.assertEqual(self.call("staff_grant_list", {}, raw=b"[]")[0], 400)
        self.assertEqual(self.call("staff_grant_list", {"cursor": "x"})[0], 400)
        self.assertEqual(self.call("staff_grant_list", {"limit": "0"})[0], 400)
        self.assertEqual(self.call("staff_grant_list", {"include_revoked": "yes"})[0], 400)
        self.assertEqual(self.call("staff_period_list", {"book_id": "not-a-uuid"})[0], 400)
        status, _ = self.grant_request(extra_field="x")
        self.assertEqual(status, 400)
        # The attestation must be the requesting administrator's.
        data = {"action": "grant", "account_id": str(ALICE), "grant": "fin_preparer", "environment": "sandbox",
                "reason_code": "onboarding"}
        self.assertEqual(self.grant_request(step_up=attest(ADMIN_2, authority.REQUEST_PURPOSE, ALICE, data))[0], 400)

    # ---- grants -----------------------------------------------------------------------------------------------
    def test_two_administrators_grant_through_the_api_and_reads_are_audited(self):
        status, change = self.grant_request()
        self.assertEqual(status, 202, change)
        self.assertEqual((change["state"], change["requested_by"], change["account_id"]),
                         ("pending", str(ADMIN_1), str(ALICE)))
        status, pending = self.call("staff_grant_change_list", {}, actor=ADMIN_2)
        self.assertEqual((status, [row["id"] for row in pending["items"]], pending["next_cursor"]),
                         (200, [change["id"]], None))
        status, decided = self.decide(pending["items"][0])
        self.assertEqual((status, decided["state"], decided["decided_by"]), (202, "approved", str(ADMIN_2)))
        self.assertTrue(authority.holds(ALICE, "fin_preparer"))
        status, grants = self.call("staff_grant_list", {"include_revoked": "true", "limit": "10"})
        self.assertEqual((status, [(row["account_id"], row["grant"]) for row in grants["items"]]),
                         (200, [(str(ALICE), "fin_preparer")]))
        self.assertEqual(list(FinanceAuthorityAudit.objects.order_by("id").values_list("kind", flat=True)),
                         ["grant_change_requested", "grant_change_list_read", "grant_change_approved",
                          "grant_list_read"])

    def test_a_write_without_step_up_or_with_a_proof_for_another_action_changes_nothing(self):
        data = {"action": "grant", "account_id": str(ALICE), "grant": "fin_approver", "environment": "sandbox",
                "reason_code": "onboarding"}
        for proof in (None, attest(ADMIN_1, authority.REQUEST_PURPOSE, ALICE, data),
                      attest(ADMIN_1, authority.DECISION_PURPOSE, ALICE, dict(data, grant="fin_preparer")),
                      attest(ADMIN_1, authority.REQUEST_PURPOSE, ADMIN_2, dict(data, grant="fin_preparer"))):
            with self.subTest(proof=proof):
                self.assertEqual(self.grant_request(step_up=proof), (403, {
                    "detail": "Finance staff request refused", "code": "step_up_required"}))
        self.assertFalse(FinanceGrantChange.objects.exists())
        self.assertFalse(FinanceStaffIdempotency.objects.exists())

    def test_the_second_administrator_rule_and_self_grant_hold_through_the_api(self):
        _, change = self.grant_request()
        self.assertEqual(self.decide(change, actor=ADMIN_1)[1]["code"], "second_administrator_required")
        self.assertEqual(self.grant_request(ADMIN_1, "fin_auditor", key="idempotency-key-0003")[1]["code"],
                         "self_grant")
        self.assertEqual(self.grant_request(ALICE, "fin_preparer", key="idempotency-key-0004")[0], 409)  # pending
        self.assertEqual(self.grant_request(environment="live", key="idempotency-key-0005")[1]["code"],
                         "book_environment_refused")
        self.assertFalse(authority.holds(ALICE, "fin_preparer"))

    def test_a_retry_replays_the_stored_answer_without_a_proof_and_a_changed_command_conflicts(self):
        status, first = self.grant_request()
        self.assertEqual(status, 202)
        self.assertEqual(self.grant_request(step_up=None), (202, first))  # no proof, no second change
        self.assertEqual(FinanceGrantChange.objects.count(), 1)
        self.assertEqual(self.grant_request(grant="fin_auditor", step_up=None)[1]["code"], "idempotency_conflict")
        # The key belongs to the administrator who used it: another administrator's retry is a new request.
        self.assertEqual(self.grant_request(actor=ADMIN_2, step_up=None)[1]["code"], "step_up_required")
        data = {"action": "grant", "account_id": str(ALICE), "grant": "fin_preparer", "environment": "sandbox",
                "reason_code": "onboarding"}
        self.assertEqual(self.call("staff_grant_change_request", data, step_up=attest(
            ADMIN_1, authority.REQUEST_PURPOSE, ALICE, data))[1]["code"], "idempotency_key_required")

    # ---- periods ----------------------------------------------------------------------------------------------
    def close(self, operation, actor, *, key, step_up=True):
        data = {"period_id": str(self.past.id)}
        purpose = periods.REQUEST_PURPOSE if operation == "staff_period_close_request" else periods.APPROVAL_PURPOSE
        proof = attest(actor, purpose, self.past.id, data) if step_up is True else step_up
        return self.call(operation, data, actor=actor, key=key, step_up=proof)

    def test_a_preparer_and_a_different_approver_close_a_period_through_the_api(self):
        close_staff()
        status, listed = self.call("staff_period_list", {"book_id": str(self.book.id)}, actor=PREPARER)
        self.assertEqual((status, [row["label"] for row in listed["items"]]), (200, ["2025-01", "2026-12"]))
        self.assertEqual(self.call("staff_period_list", {}, actor=PREPARER)[0], 200)  # every sandbox book
        self.assertEqual(self.close("staff_period_close_approve", APPROVER_STAFF, key=KEY_1)[1]["code"],
                         "close_not_requested")
        status, closing = self.close("staff_period_close_request", PREPARER, key=KEY_1)
        self.assertEqual((status, closing["state"], closing["close_requested_by"]), (202, "closing", str(PREPARER)))
        # The approver's grant is needed, and a proof for the request purpose does not approve.
        self.assertEqual(self.close("staff_period_close_approve", PREPARER, key=KEY_2)[1]["code"], "grant_required")
        wrong = attest(APPROVER_STAFF, periods.REQUEST_PURPOSE, self.past.id, {"period_id": str(self.past.id)})
        self.assertEqual(self.close("staff_period_close_approve", APPROVER_STAFF, key=KEY_2, step_up=wrong)[1]["code"],
                         "step_up_required")
        status, closed = self.close("staff_period_close_approve", APPROVER_STAFF, key=KEY_2)
        self.assertEqual((status, closed["state"], closed["close_approved_by"]), (202, "closed", str(APPROVER_STAFF)))
        self.assertEqual(Period.objects.get(pk=self.past.pk).state, Period.State.CLOSED)
        self.assertEqual(self.close("staff_period_close_approve", APPROVER_STAFF, key="idempotency-key-0009")[1]["code"],
                         "period_closed")

    def test_period_reads_need_a_finance_grant(self):
        self.assertEqual(self.call("staff_period_list", {})[1]["code"], "grant_required")

    def test_the_close_lag_is_still_enforced(self):
        close_staff()
        data = {"period_id": str(self.period.id)}  # 2026-12 closes no earlier than 5 days after its end
        status, body = self.call("staff_period_close_request", data, actor=PREPARER, key=KEY_1, step_up=attest(
            PREPARER, periods.REQUEST_PURPOSE, self.period.id, data))
        self.assertEqual((status, body["code"]), (409, "close_lag_not_elapsed"))

    # ---- budget -----------------------------------------------------------------------------------------------
    def test_each_administrator_has_a_request_budget(self):
        with patch.object(staff_api, "BUDGET", (2, staff_api.BUDGET[1])):
            self.assertEqual(self.call("staff_grant_list", {})[0], 200)
            self.assertEqual(self.call("staff_grant_list", {})[0], 200)
            self.assertEqual(self.call("staff_grant_list", {}), (429, {"detail": "Too many requests",
                                                                       "code": "rate_limited"}))
            self.assertEqual(self.call("staff_grant_list", {}, actor=ADMIN_2)[0], 200)
        self.assertEqual(FinanceStaffAttempt.objects.count(), 3)
        self.assertFalse(FinanceStaffAttempt.objects.filter(key_digest__contains=str(ADMIN_1)).exists())

    def test_staff_records_are_append_only(self):
        from django.db import DatabaseError, transaction
        self.call("staff_grant_list", {})
        self.grant_request()
        for model in (FinanceStaffAttempt, FinanceStaffIdempotency):
            with self.subTest(model.__name__), self.assertRaises(DatabaseError), transaction.atomic():
                model.objects.all().delete()

    def test_a_grant_change_by_the_fixture_path_is_listed_as_decided(self):
        change_grant(ALICE, "fin_auditor", requester=ADMIN_1, approver=ADMIN_2)
        self.assertEqual(self.call("staff_grant_change_list", {})[1]["items"], [])
