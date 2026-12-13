"""Ledger test fixtures. The chart and currencies here are test data, not an approved chart (DR-FIN-04)."""
from datetime import datetime, timezone
from itertools import count

from django.test import TestCase, override_settings

from service import ledger

# `creator_pool` mirrors the DEC-P2-27 O11 sandbox values in the provisional policy's live `finance` keys
# (test_allocation.CreatorPoolPolicyFileTests checks it against the YAML).
CREATOR_POOL = {"decision_reference": "DEC-P2-27 O11", "rounding_mode": "half_even",
                "allocation_basis": "finalized_qualified_views_per_creator",
                "shareable_source_classes": ["network_advertising", "direct_advertising", "sponsorship"],
                "allocation_hold_days": 30, "statements": "in_app_only"}
POLICY = {"currencies": {"USD": 2, "LRD": 2}, "creator_pool": CREATOR_POOL}
_keys = count(1)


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
