"""DEC-P2-30 P6 (#314): the eight Finance grants as data, held by named MFA administrators under step-up, changed only
by two administrators, exclusive per the control matrix, and only for the sandbox book environment."""
import uuid
from datetime import timedelta
from pathlib import Path

from django.db import DatabaseError, IntegrityError, transaction
from django.test import override_settings
from django.utils import timezone

from service import authority, policy
from service.models import (FinanceAuthorityAudit, FinanceGrant, FinanceGrantChange, FinanceGrantDecision,
                            Payment)

from .support import (ADMIN_1, ADMIN_2, FINANCE_AUTHORITY, FINANCE_PERIODS, PAYEE_ELIGIBILITY, POLICY,
                      LedgerTestCase, change_grant, staff)

ROOT = Path(__file__).resolve().parents[3]
ADMIN_3 = uuid.UUID(int=0xA3)
ALICE, BOB = uuid.UUID(int=0xB1), uuid.UUID(int=0xB2)


def request(subject, grant, *, requester=ADMIN_1, action="grant", reason="onboarding", proof=None, environment="sandbox"):
    command = {"action": action, "account_id": str(subject), "grant": grant, "environment": environment,
               "reason_code": reason}
    proof = proof or staff(requester, authority.REQUEST_PURPOSE, subject, command)
    return authority.request_change(proof, action=action, account_id=subject, grant=grant, reason_code=reason,
                                    environment=environment)


def decide(change, *, decider=ADMIN_2, outcome="approved", digest=None):
    digest = digest or change.request_digest
    command = {"change_id": str(change.id), "outcome": outcome, "request_digest": digest}
    return authority.decide_change(staff(decider, authority.DECISION_PURPOSE, change.id, command), change.id,
                                   outcome=outcome, request_digest=digest)


class GrantChangeTests(LedgerTestCase):
    def refused(self, code, call, *args, **kwargs):
        with self.assertRaises(authority.AuthorityRefused) as raised:
            call(*args, **kwargs)
        self.assertEqual(raised.exception.code, code)

    def test_two_administrators_grant_and_every_step_is_audited(self):
        change = request(ALICE, "fin_preparer")
        self.assertFalse(authority.holds(ALICE, "fin_preparer"))  # a request alone changes nothing
        decide(change)
        self.assertTrue(authority.holds(ALICE, "fin_preparer"))
        self.assertEqual(list(FinanceAuthorityAudit.objects.order_by("id").values_list("kind", "actor_id",
                                                                                         "account_id")),
                         [("grant_change_requested", ADMIN_1, ALICE), ("grant_change_approved", ADMIN_2, ALICE)])

    def test_the_requester_cannot_approve_their_own_request(self):
        change = request(ALICE, "fin_preparer")
        self.refused("second_administrator_required", decide, change, decider=ADMIN_1)
        self.assertFalse(authority.holds(ALICE, "fin_preparer"))
        with self.assertRaises(IntegrityError), transaction.atomic():  # the database refuses it as well
            FinanceGrantDecision.objects.create(change=change, outcome="approved", requested_by=ADMIN_1,
                                                account_id=ALICE, decided_by=ADMIN_1)

    def test_no_administrator_grants_to_themselves(self):
        self.refused("self_grant", request, ADMIN_1, "fin_auditor", requester=ADMIN_1)
        change = request(ADMIN_2, "fin_auditor")
        self.refused("self_grant", decide, change, decider=ADMIN_2)
        with self.assertRaises(IntegrityError), transaction.atomic():
            FinanceGrantChange.objects.create(action="grant", account_id=ADMIN_3, grant="fin_auditor",
                                              reason_code="x", requested_by=ADMIN_3, request_digest="0" * 64)

    def test_only_an_mfa_administrator_with_the_exact_step_up_may_act(self):
        command = {"action": "grant", "account_id": str(ALICE), "grant": "fin_preparer", "environment": "sandbox",
                   "reason_code": "onboarding"}
        other = dict(command, grant="fin_approver")
        for code, proof in (
            ("administrator_mfa_required", staff(ADMIN_1, authority.REQUEST_PURPOSE, ALICE, command, role="user")),
            ("administrator_mfa_required", staff(ADMIN_1, authority.REQUEST_PURPOSE, ALICE, command, mfa=False)),
            ("step_up_required", staff(ADMIN_1)),
            ("step_up_required", staff(ADMIN_1, authority.DECISION_PURPOSE, ALICE, command)),
            ("step_up_required", staff(ADMIN_1, authority.REQUEST_PURPOSE, BOB, command)),
            ("step_up_required", staff(ADMIN_1, authority.REQUEST_PURPOSE, ALICE, other)),
            ("step_up_required", authority.StaffProof(ADMIN_1, "administrator", True, {
                **staff(ADMIN_2, authority.REQUEST_PURPOSE, ALICE, command).step_up})),
        ):
            with self.subTest(code=code, proof=proof):
                self.refused(code, request, ALICE, "fin_preparer", proof=proof)
        self.assertEqual(FinanceGrantChange.objects.count(), 0)
        self.assertEqual(FinanceAuthorityAudit.objects.count(), 0)

    def test_exclusive_grants_are_refused_at_request_at_approval_and_at_every_action(self):
        change_grant(ALICE, "fin_preparer", requester=ADMIN_1, approver=ADMIN_2)
        for exclusive in ("fin_approver", "fin_releaser", "fin_auditor"):
            with self.subTest(exclusive=exclusive):
                self.refused("exclusive_grant_conflict", request, ALICE, exclusive)
        # Two requests that are each fine alone: the second approval is refused.
        first, second = request(BOB, "fin_policy_author"), request(BOB, "fin_policy_approver")
        decide(first)
        self.refused("exclusive_grant_conflict", decide, second)
        self.assertFalse(authority.holds(BOB, "fin_policy_approver"))
        # A conflicting row written around the code still voids both grants at the next action.
        FinanceGrant.objects.create(account_id=ALICE, grant="fin_approver", change=request(ALICE, "fin_fraud"))
        self.assertFalse(authority.holds(ALICE, "fin_preparer"))
        self.assertFalse(authority.holds(ALICE, "fin_approver"))

    def test_the_auditor_holds_nothing_else_and_non_exclusive_grants_combine(self):
        change_grant(ALICE, "fin_auditor", requester=ADMIN_1, approver=ADMIN_2)
        for grant in FINANCE_AUTHORITY["grants"]:
            if grant != "fin_auditor":
                with self.subTest(grant=grant):
                    self.refused("exclusive_grant_conflict", request, ALICE, grant)
        change_grant(BOB, "fin_preparer", requester=ADMIN_1, approver=ADMIN_2)
        change_grant(BOB, "fin_fraud", requester=ADMIN_1, approver=ADMIN_2)
        self.assertTrue(authority.holds(BOB, "fin_preparer") and authority.holds(BOB, "fin_fraud"))

    def test_a_payee_holds_no_grant(self):
        Payment.objects.create(order_id=uuid.uuid4(), buyer_id=uuid.uuid4(), event_id=uuid.uuid4(), organizer_id=ALICE,
                               currency="USD", amount_minor=100, organizer_payable_minor=90, platform_fee_minor=10,
                               fee_policy_id=uuid.uuid4(), pricing_snapshot_hash="0" * 64,
                               expires_at=timezone.now() + timedelta(minutes=10))
        self.refused("payee_conflict", request, ALICE, "fin_approver")

    def test_revocation_takes_two_administrators_and_applies_at_once(self):
        change_grant(ALICE, "fin_approver", requester=ADMIN_1, approver=ADMIN_2)
        self.refused("grant_exists", request, ALICE, "fin_approver")
        self.refused("grant_not_held", request, BOB, "fin_approver", action="revoke")
        revoke = request(ALICE, "fin_approver", action="revoke", requester=ADMIN_2)
        self.assertTrue(authority.holds(ALICE, "fin_approver"))
        self.refused("second_administrator_required", decide, revoke, decider=ADMIN_2)
        decide(revoke, decider=ADMIN_3)
        self.assertFalse(authority.holds(ALICE, "fin_approver"))
        change_grant(ALICE, "fin_approver", requester=ADMIN_1, approver=ADMIN_3)  # a later re-grant is a new row
        self.assertEqual(FinanceGrant.objects.filter(account_id=ALICE).count(), 2)
        self.assertTrue(authority.holds(ALICE, "fin_approver"))

    def test_a_decision_is_once_bound_to_the_request_and_a_rejection_grants_nothing(self):
        change = request(ALICE, "fin_reconciler")
        self.refused("change_pending", request, ALICE, "fin_reconciler", requester=ADMIN_3)
        self.refused("request_changed", decide, change, digest="f" * 64)
        decide(change, outcome="rejected")
        self.refused("change_decided", decide, change)
        self.assertFalse(authority.holds(ALICE, "fin_reconciler"))
        self.assertEqual(FinanceAuthorityAudit.objects.filter(kind="grant_change_rejected").count(), 1)

    def test_only_the_sandbox_environment_and_the_approved_grants_exist(self):
        self.refused("book_environment_refused", request, ALICE, "fin_preparer", environment="live")
        self.refused("invalid_request", request, ALICE, "fin_superuser")
        self.refused("invalid_request", request, ALICE, "fin_preparer", reason="")
        with self.assertRaises(IntegrityError), transaction.atomic():
            FinanceGrantChange.objects.create(action="grant", account_id=ALICE, grant="fin_preparer",
                                              environment="live", reason_code="x", requested_by=ADMIN_1,
                                              request_digest="0" * 64)

    def test_grant_records_are_append_only(self):
        change_grant(ALICE, "fin_preparer", requester=ADMIN_1, approver=ADMIN_2)
        for model in (FinanceGrant, FinanceGrantChange, FinanceGrantDecision, FinanceAuthorityAudit):
            with self.subTest(model=model.__name__):
                with self.assertRaises(DatabaseError), transaction.atomic():
                    model.objects.all().delete()
                with self.assertRaises(DatabaseError), transaction.atomic():
                    model.objects.update(**({"kind": "grant_list_read"} if model is FinanceAuthorityAudit else
                                            {"account_id": BOB}))
        self.assertTrue(authority.holds(ALICE, "fin_preparer"))

    def test_the_grant_list_is_an_audited_administrator_read(self):
        change_grant(ALICE, "fin_preparer", requester=ADMIN_1, approver=ADMIN_2)
        rows = authority.list_grants(staff(ADMIN_3))
        self.assertEqual([(row["account_id"], row["grant"], row["revoked_at"]) for row in rows],
                         [(str(ALICE), "fin_preparer", None)])
        self.assertTrue(FinanceAuthorityAudit.objects.filter(kind="grant_list_read", actor_id=ADMIN_3).exists())
        self.refused("administrator_mfa_required", authority.list_grants, staff(ADMIN_3, mfa=False))
        self.refused("administrator_mfa_required", authority.list_grants, staff(ALICE, role="user"))

    def test_without_the_authority_policy_every_grant_action_is_unavailable(self):
        for broken in (None, {**FINANCE_AUTHORITY, "grant_change_administrators": 1},
                       {**FINANCE_AUTHORITY, "grants": FINANCE_AUTHORITY["grants"][:-1]},
                       {**FINANCE_AUTHORITY, "book_guard": "shared"}, {**FINANCE_AUTHORITY, "holders": "anyone"}):
            settings = {k: v for k, v in POLICY.items() if k != "finance_authority"}
            if broken is not None:
                settings["finance_authority"] = broken
            with self.subTest(broken=broken), override_settings(FINANCE_POLICY=settings):
                with self.assertRaises(policy.PolicyUnavailable):
                    request(ALICE, "fin_preparer")
                with self.assertRaises(policy.PolicyUnavailable):
                    authority.require_grant(staff(ALICE), "fin_preparer", "x.y", None, {})
        self.assertEqual(FinanceGrantChange.objects.count(), 0)


class PolicyFileTests(LedgerTestCase):
    """The test policy's P6 and P7 objects are the DEC-P2-30 values, moved into the provisional policy's live keys."""

    def test_the_p6_and_p7_values_are_the_live_finance_keys(self):
        import yaml

        document = yaml.safe_load((ROOT / "docs/architecture/PHASE-02_Provisional_Policy.yaml").read_text())
        live, approved = document["finance"], document["dec_p2_30"]
        authority_block, periods_block = approved["finance_authority"], approved["finance_periods_and_eligibility"]
        self.assertEqual(live["finance_grants"], authority_block["grants"])
        self.assertEqual(FINANCE_AUTHORITY["grants"], authority_block["grants"])
        self.assertEqual(live["finance_grant_holders"], authority_block["holders"])
        self.assertEqual(FINANCE_AUTHORITY["holders"], authority_block["holders"])
        self.assertEqual(live["finance_grant_change_administrators"], authority_block["grant_change_approvers"])
        self.assertEqual(FINANCE_AUTHORITY["grant_change_administrators"], authority_block["grant_change_approvers"])
        self.assertEqual(live["book_guard"], authority_block["book_guard"])
        self.assertEqual(FINANCE_AUTHORITY["book_guard"], authority_block["book_guard"])
        self.assertEqual((live["period"], live["period_close_lag_days"], live["period_close_by"]),
                         (periods_block["period"], periods_block["close_lag_days"], periods_block["close_by"]))
        self.assertEqual((FINANCE_PERIODS["period"], FINANCE_PERIODS["close_lag_days"], FINANCE_PERIODS["close_by"]),
                         (periods_block["period"], periods_block["close_lag_days"], periods_block["close_by"]))
        self.assertEqual(live["eligible_creator"], periods_block["eligible_creator"])
        self.assertEqual(PAYEE_ELIGIBILITY["conditions"], periods_block["eligible_creator"])
        self.assertEqual(live["eligible_jurisdiction_pilot"], periods_block["eligible_jurisdiction_pilot"])
        self.assertEqual(PAYEE_ELIGIBILITY["jurisdictions"], periods_block["eligible_jurisdiction_pilot"])
        self.assertEqual(live["currency_conversion"], periods_block["currency_conversion"])
        self.assertEqual(PAYEE_ELIGIBILITY["currency_conversion"], periods_block["currency_conversion"])
        self.assertEqual(PAYEE_ELIGIBILITY["minimum_age_years"], live["minimum_financial_age_years"])
        self.assertFalse(approved["production_enforcement"])
