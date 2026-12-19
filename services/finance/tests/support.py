"""Ledger test fixtures. The chart and currencies here are test data, not an approved chart (DR-FIN-04)."""
import uuid
from datetime import datetime, timedelta, timezone
from itertools import count

from django.test import TestCase, override_settings

from service import authority, ledger, periods

# `creator_pool` mirrors the DEC-P2-27 O11 sandbox values in the provisional policy's live `finance` keys
# (test_allocation.CreatorPoolPolicyFileTests checks it against the YAML).
CREATOR_POOL = {"decision_reference": "DEC-P2-27 O11", "rounding_mode": "half_even",
                "allocation_basis": "finalized_qualified_views_per_creator",
                "shareable_source_classes": ["network_advertising", "direct_advertising", "sponsorship"],
                "allocation_hold_days": 30, "statements": "in_app_only"}
# `finance_authority`, `finance_periods` and `payee_eligibility` mirror the DEC-P2-30 P6 and P7 sandbox values in the
# provisional policy's live `finance` keys (test_authority.PolicyFileTests checks them against the YAML).
FINANCE_AUTHORITY = {"decision_reference": "DEC-P2-30 P6",
                     "grants": ["fin_preparer", "fin_approver", "fin_releaser", "fin_reconciler", "fin_policy_author",
                                "fin_policy_approver", "fin_auditor", "fin_fraud"],
                     "holders": "named_administrators_with_mfa_and_step_up", "grant_change_administrators": 2,
                     "book_guard": "sandbox_and_live_books_separate"}
FINANCE_PERIODS = {"decision_reference": "DEC-P2-30 P7", "period": "calendar_month_utc", "close_lag_days": 5,
                   "close_by": ["fin_preparer", "fin_approver"]}
PAYEE_ELIGIBILITY = {"decision_reference": "DEC-P2-30 P7",
                     "conditions": ["active", "not_restricted_or_suspended", "age_18_or_over", "verified_email",
                                    "creator_agreement_accepted"],
                     "minimum_age_years": 18, "jurisdictions": ["LR"], "currency_conversion": "none"}
POLICY = {"currencies": {"USD": 2, "LRD": 2}, "creator_pool": CREATOR_POOL, "finance_authority": FINANCE_AUTHORITY,
          "finance_periods": FINANCE_PERIODS, "payee_eligibility": PAYEE_ELIGIBILITY}
_keys = count(1)


def staff(actor_id, purpose=None, resource_id=None, command=None, *, role="administrator", mfa=True):
    """The proof the Gateway would attest: an MFA administrator, with step-up for `purpose` when one is named."""
    step_up = None if purpose is None else {
        "account_id": str(actor_id), "purpose": purpose, "resource_id": None if resource_id is None else str(resource_id),
        "action_digest": authority.action_digest(purpose, command)}
    return authority.StaffProof(actor_id, role, mfa, step_up)


def change_grant(subject, grant, *, requester, approver, action="grant", reason="test_fixture"):
    """A grant change by two administrators, through the real request and decision."""
    command = {"action": action, "account_id": str(subject), "grant": grant, "environment": "sandbox",
               "reason_code": reason}
    change = authority.request_change(staff(requester, authority.REQUEST_PURPOSE, subject, command), action=action,
                                      account_id=subject, grant=grant, reason_code=reason)
    decision = {"change_id": str(change.id), "outcome": "approved", "request_digest": change.request_digest}
    return authority.decide_change(staff(approver, authority.DECISION_PURPOSE, change.id, decision),
                                   change.id, outcome="approved", request_digest=change.request_digest)


ADMIN_1, ADMIN_2 = uuid.UUID(int=0xA1), uuid.UUID(int=0xA2)
PREPARER, APPROVER_STAFF = uuid.UUID(int=0xF1), uuid.UUID(int=0xF2)


def close_staff():
    """A fin_preparer and a different fin_approver, each granted by two administrators."""
    if not authority.holds(PREPARER, "fin_preparer"):
        change_grant(PREPARER, "fin_preparer", requester=ADMIN_1, approver=ADMIN_2)
    if not authority.holds(APPROVER_STAFF, "fin_approver"):
        change_grant(APPROVER_STAFF, "fin_approver", requester=ADMIN_1, approver=ADMIN_2)


def close_period(period, *, approve=True):
    """Close a calendar-month period through the real two-person workflow, at its earliest allowed instant."""
    close_staff()
    at = period.ends_at + timedelta(days=FINANCE_PERIODS["close_lag_days"])
    command = {"period_id": str(period.id)}
    period = periods.request_close(staff(PREPARER, periods.REQUEST_PURPOSE, period.id, command), period.id, now=at)
    return close_period_approval(period) if approve else period


def close_period_approval(period):
    """The approver's step of `close_period`, for a period already in closing."""
    at = period.ends_at + timedelta(days=FINANCE_PERIODS["close_lag_days"])
    command = {"period_id": str(period.id)}
    return periods.approve_close(staff(APPROVER_STAFF, periods.APPROVAL_PURPOSE, period.id, command), period.id,
                                 now=at)


def key():
    return f"test-journal-{next(_keys):012d}"


@override_settings(FINANCE_POLICY=POLICY)
class LedgerTestCase(TestCase):
    def setUp(self):
        ledger.sync_currencies()
        self.book = ledger.create_sandbox_book("sandbox-test", "USD")
        self.period = ledger.open_period(self.book, "2026-12", datetime(2026, 12, 1, tzinfo=timezone.utc),
                                         datetime(2027, 1, 1, tzinfo=timezone.utc))
        self.receivable = self.account("1200", "asset")
        self.revenue = self.account("4100", "revenue")
        self.lrd_bank = self.account("1100", "asset", currency="LRD")
        self.lrd_revenue = self.account("4100", "revenue", currency="LRD")

    def account(self, code, type, currency="USD", book=None):
        return ledger.open_account(book or self.book, code=code, name=f"Test {code}", type=type, currency=currency)

    def recognise(self, amount, idempotency_key=None, period=None):
        return ledger.post(self.book, kind="revenue_recognized", template="T1", period=period or self.period,
                           idempotency_key=idempotency_key or key(),
                           postings=[(self.receivable, "debit", amount), (self.revenue, "credit", amount)])
