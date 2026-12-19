"""DEC-P2-30 P7 (#314): calendar-month UTC periods, closed once, 5 days after month end, by a fin_preparer and then a
different fin_approver; nothing posts into a closed period."""
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from django.db import IntegrityError, transaction
from django.test import override_settings

from service import authority, ledger, periods, policy
from service.ledger import LedgerError
from service.models import FinanceAuthorityAudit, Period, PeriodCloseApproval

from .support import (ADMIN_1, ADMIN_2, APPROVER_STAFF, FINANCE_PERIODS, POLICY, PREPARER, LedgerTestCase,
                      change_grant, close_staff, staff)

LAG = timedelta(days=FINANCE_PERIODS["close_lag_days"])
AUDITOR = uuid.UUID(int=0xF3)


def as_preparer(period_id, actor=PREPARER):
    return staff(actor, periods.REQUEST_PURPOSE, period_id, {"period_id": str(period_id)})


def as_approver(period_id, actor=APPROVER_STAFF):
    return staff(actor, periods.APPROVAL_PURPOSE, period_id, {"period_id": str(period_id)})


class PeriodCloseTests(LedgerTestCase):
    def setUp(self):
        super().setUp()
        close_staff()
        self.earliest = self.period.ends_at + LAG

    def refused(self, code, call, *args, **kwargs):
        with self.assertRaises((periods.PeriodRefused, authority.AuthorityRefused)) as raised:
            call(*args, **kwargs)
        self.assertEqual(raised.exception.code, code)

    def test_a_preparer_then_a_different_approver_close_the_period_and_postings_stop(self):
        period = periods.request_close(as_preparer(self.period.id), self.period.id, now=self.earliest)
        self.assertEqual(period.state, Period.State.CLOSING)
        self.recognise(10)  # closing entries are still accepted while closing
        period = periods.approve_close(as_approver(self.period.id), self.period.id, now=self.earliest)
        self.assertEqual((period.state, period.closed_at), (Period.State.CLOSED, self.earliest))
        with self.assertRaises(LedgerError) as raised:
            self.recognise(10)
        self.assertEqual(raised.exception.code, "period_closed")
        self.refused("period_closed", periods.approve_close, as_approver(self.period.id), self.period.id,
                     now=self.earliest)
        self.refused("period_not_open", periods.request_close, as_preparer(self.period.id), self.period.id,
                     now=self.earliest)
        self.assertEqual(list(FinanceAuthorityAudit.objects.filter(subject_type="period").order_by("id")
                              .values_list("kind", "actor_id")),
                         [("period_close_requested", PREPARER), ("period_close_approved", APPROVER_STAFF)])

    def test_nothing_closes_before_five_full_days_after_month_end(self):
        too_early = self.earliest - timedelta(seconds=1)
        self.refused("close_lag_not_elapsed", periods.request_close, as_preparer(self.period.id), self.period.id,
                     now=too_early)
        periods.request_close(as_preparer(self.period.id), self.period.id, now=self.earliest)
        self.refused("close_lag_not_elapsed", periods.approve_close, as_approver(self.period.id), self.period.id,
                     now=too_early)
        self.assertEqual(Period.objects.get(pk=self.period.pk).state, Period.State.CLOSING)

    def test_each_step_needs_its_own_grant_and_step_up(self):
        self.refused("grant_required", periods.request_close, as_preparer(self.period.id, APPROVER_STAFF),
                     self.period.id, now=self.earliest)
        self.refused("grant_required", periods.request_close, as_preparer(self.period.id, ADMIN_1), self.period.id,
                     now=self.earliest)
        self.refused("step_up_required", periods.request_close, as_approver(self.period.id, PREPARER),
                     self.period.id, now=self.earliest)
        self.refused("administrator_mfa_required", periods.request_close,
                     staff(PREPARER, periods.REQUEST_PURPOSE, self.period.id, {"period_id": str(self.period.id)},
                           mfa=False), self.period.id, now=self.earliest)
        periods.request_close(as_preparer(self.period.id), self.period.id, now=self.earliest)
        self.refused("grant_required", periods.approve_close, as_approver(self.period.id, PREPARER), self.period.id,
                     now=self.earliest)
        self.assertEqual(Period.objects.get(pk=self.period.pk).state, Period.State.CLOSING)

    def test_the_requester_can_never_approve_the_same_close(self):
        # Exclusive grants already stop one account holding both; with authority stood in, the close still refuses.
        periods.request_close(as_preparer(self.period.id), self.period.id, now=self.earliest)
        with patch.object(authority, "require_grant"):
            self.refused("second_person_required", periods.approve_close, as_approver(self.period.id, PREPARER),
                         self.period.id, now=self.earliest)
        with self.assertRaises(IntegrityError), transaction.atomic():
            PeriodCloseApproval.objects.create(period=self.period, requested_by=PREPARER, approved_by=PREPARER)

    def test_the_ledger_moves_no_period_without_the_two_person_records(self):
        for _ in range(2):
            with self.assertRaises(LedgerError) as raised:
                ledger.advance_period(self.period)
            self.assertEqual(raised.exception.code, "period_close_unapproved")
            if self.period.state == Period.State.OPEN:
                self.period = periods.request_close(as_preparer(self.period.id), self.period.id, now=self.earliest)
        self.refused("close_not_requested", periods.approve_close, as_approver(self.other_period().id),
                     self.other_period().id, now=self.other_period().ends_at + LAG)

    def other_period(self):
        found = Period.objects.filter(book=self.book, label="2027-01").first()
        return found or ledger.open_period(self.book, "2027-01", datetime(2027, 1, 1, tzinfo=timezone.utc),
                                           datetime(2027, 2, 1, tzinfo=timezone.utc))

    def test_only_calendar_months_in_utc_close(self):
        odd = ledger.open_period(self.book, "odd", datetime(2027, 3, 2, tzinfo=timezone.utc),
                                 datetime(2027, 4, 2, tzinfo=timezone.utc))
        self.refused("period_not_calendar_month", periods.request_close, as_preparer(odd.id), odd.id,
                     now=odd.ends_at + LAG)
        self.assertTrue(periods.is_calendar_month_utc(self.period))
        self.refused("period_unknown", periods.request_close, as_preparer(uuid.UUID(int=9)), uuid.UUID(int=9),
                     now=self.earliest)

    def test_period_reads_need_a_finance_grant_and_are_audited(self):
        change_grant(AUDITOR, "fin_auditor", requester=ADMIN_1, approver=ADMIN_2)
        rows = periods.list_periods(staff(AUDITOR), self.book.id)
        self.assertEqual([(row["label"], row["state"], row["earliest_close_at"]) for row in rows],
                         [("2026-12", "open", self.earliest.isoformat())])
        self.assertTrue(FinanceAuthorityAudit.objects.filter(kind="period_list_read", actor_id=AUDITOR).exists())
        self.refused("grant_required", periods.list_periods, staff(ADMIN_1), self.book.id)
        self.refused("administrator_mfa_required", periods.list_periods, staff(AUDITOR, mfa=False), self.book.id)

    def test_without_the_period_policy_no_period_closes(self):
        for broken in (None, {**FINANCE_PERIODS, "close_by": ["fin_approver", "fin_preparer"]},
                       {**FINANCE_PERIODS, "period": "calendar_month"}, {**FINANCE_PERIODS, "close_lag_days": "5"},
                       {**FINANCE_PERIODS, "close_lag_days": -1}):
            settings = {k: v for k, v in POLICY.items() if k != "finance_periods"}
            if broken is not None:
                settings["finance_periods"] = broken
            with self.subTest(broken=broken), override_settings(FINANCE_POLICY=settings), \
                    self.assertRaises(policy.PolicyUnavailable):
                periods.request_close(as_preparer(self.period.id), self.period.id, now=self.earliest)
        self.assertEqual(Period.objects.get(pk=self.period.pk).state, Period.State.OPEN)
