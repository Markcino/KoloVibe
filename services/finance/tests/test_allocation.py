"""P5-02 (#314): creator-pool allocation from a finalized qualified-views snapshot (FIN design 5.3; FN-R-030 to
FN-R-034, FN-R-040; Decision J; DEC-P2-05, DEC-P2-17, DEC-P2-27 O11).

The O11 sandbox values (half-even rounding, the qualified-views basis, the shareable classes and the 30-day hold) are
the policy file's `creator_pool` object (support.CREATOR_POOL), checked against the provisional policy's live keys.
Revenue records are stepped to reconciled directly because no reconciliation slice exists yet; that stands in for it.
The payee-eligibility snapshot (DR-FIN-16) and the approver's authority (DR-FIN-06/41) are not built, so the engine and
approval refuse on their own; AllocationTestCase stands in for them, and UndecidedInputTests proves the refusal.
"""
import random
import re
import uuid
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.db import DatabaseError, IntegrityError, transaction
from django.test import override_settings
from django.utils import timezone
from service import allocation, inbox, ledger, sharing_policy, snapshots
from service.models import (AllocationLine, AllocationRun, AllocationRunRevenue, Journal, PointsSnapshotRow, Posting,
                            RevenueRecord, SharingPolicyVersion, ViewsSnapshotRow)

from .signing import SignedEvents
from .support import CREATOR_POOL, POLICY, LedgerTestCase, close_period, close_period_approval

ROOT = Path(__file__).resolve().parents[3]
NA = {"not_applicable": "sandbox_fixture_only"}
# O11 values where O11 decides; the share is an artificial fixture (the 40/60 direction is tested separately).
FIXTURE = {"creator_share_bps": 5000, "platform_share_bps": 5000, "shareable_classes": ["direct_advertising"],
           "pool_rounding": "half_even", "allocation_method": sharing_policy.ALLOCATION_METHOD,
           "allocation_basis": "finalized_qualified_views_per_creator", "hold_policy": {"hold_days": 30},
           "net_revenue_policy": NA, "reserve_policy": NA, "tax_policy": NA, "fx_policy": NA,
           "minimum_allocation": NA}
AUTHOR, APPROVER = uuid.UUID(int=1), uuid.UUID(int=2)
A, B, C = (uuid.UUID(f"00000000-0000-4000-8000-00000000000{n}") for n in (1, 2, 3))


class _Rollback(Exception):
    pass


def previous_month(month):
    year, number = int(month[:4]), int(month[5:7])
    return f"{year - 1}-12" if number == 1 else f"{year}-{number - 1:02d}"


class AllocationTestCase(SignedEvents, LedgerTestCase):
    stand_in_for_undecided_inputs = True

    def setUp(self):
        super().setUp()
        self.now = timezone.now()
        self.month = self.now.strftime("%Y-%m")
        self.pool_book = ledger.create_sandbox_book("sandbox-creator-pool", "USD")
        self.month_period = self.closed_period(self.month)
        self.approvals = 0
        if self.stand_in_for_undecided_inputs:
            patcher = patch.object(allocation, "require_eligibility_snapshot")
            patcher.start()
            self.addCleanup(patcher.stop)

    def closed_period(self, month, close=True):
        starts, ends = allocation.month_bounds(month)
        period = ledger.open_period(self.pool_book, month, starts, ends)
        if close:
            period = close_period(period)
        return period

    def policy(self, label="fixture-1", **changes):
        """An approved sandbox-fixture version. Approval authority (grants, step-up) is not built, so the test stands
        in for it; every other approval rule still runs. Each new version starts 10 s after the previous one and
        supersedes it from then on."""
        start = changes.pop("_start", None)
        version = sharing_policy.draft({**FIXTURE, **changes}, label=label, author_id=AUTHOR)
        sharing_policy.submit(version.id, actor_id=AUTHOR)
        self.approvals += 1
        with patch.object(sharing_policy, "require_approver"):
            return sharing_policy.approve(version.id, approver_id=APPROVER, evidence_ref="test-evidence:fixture",
                                          effective_from=start or self.now + timedelta(seconds=10 * self.approvals),
                                          now=self.now)

    def snapshot(self, rows, month=None):
        snapshot_id, month = uuid.uuid4(), month or self.month
        pairs = [(uuid.UUID(row["creator_account_id"]), row["qualified_views"]) for row in rows]
        digest = snapshots.views_digest(snapshot_id, month, "qualified_views_v1", pairs)
        inbox.receive(*self.snapshot_event(snapshot_id, month, digest))
        snapshots.load_views(snapshot_id, rows)
        return snapshot_id

    def records(self, *amounts, currency="USD", reconciled=True):
        ids = []
        for amount in amounts:
            message = self.invoice(amount, currency)
            inbox.receive(*message)
            record = RevenueRecord.objects.get(provider_reference=f"invoice:{message[2]['data']['invoice_id']}")
            if reconciled:  # stands in for the reconciliation slice (FN-R-023): one forward step at a time
                for state in ("recognized", "collected", "reconciled"):
                    RevenueRecord.objects.filter(pk=record.pk).update(state=state)
            ids.append(record.id)
        return ids

    def compute(self, version, snapshot_id, ids, key="allocation-run-000001", currency="USD", at=None, period=None):
        """By default, one second after the month's period ends (the latest approved version is then in force)."""
        period = period or self.month_period
        return allocation.compute(policy_version_id=version.id, period_id=period.id, snapshot_id=snapshot_id,
                                  currency=currency, revenue_record_ids=ids, idempotency_key=key,
                                  now=at or period.ends_at + timedelta(seconds=1))

    def refused(self, code, **kwargs):
        with self.assertRaises(allocation.AllocationRefused) as caught:
            self.compute(**kwargs)
        self.assertEqual(caught.exception.code, code)
        return caught.exception


def rows(*pairs):
    return [{"creator_account_id": str(account), "qualified_views": views} for account, views in pairs]


class LargestRemainderTests(LedgerTestCase):
    def test_shares_add_up_to_the_pool_and_leftover_units_go_by_remainder_then_account_id(self):
        lines = allocation.largest_remainder(100, [(C, 1), (A, 1), (B, 1)])
        self.assertEqual([(line[0], line[-1]) for line in lines], [(str(A), 34), (str(B), 33), (str(C), 33)])
        lines = allocation.largest_remainder(10, [(A, 1), (B, 2), (C, 4)])  # 10/7 x (1, 2, 4) = 1.43, 2.86, 5.71
        self.assertEqual([line[-1] for line in lines], [1, 3, 6])
        self.assertEqual(sum(line[-1] for line in lines), 10)
        self.assertEqual(sorted(line[4] for line in lines), [1, 2, 3])

    def test_input_order_never_changes_the_result(self):
        weights = [(uuid.UUID(int=n), n * 7919 % 101 + 1) for n in range(1, 60)]
        expected = allocation.largest_remainder(123457, weights)
        for seed in range(5):
            shuffled = weights[:]
            random.Random(seed).shuffle(shuffled)
            self.assertEqual(allocation.largest_remainder(123457, shuffled), expected)
        self.assertEqual(sum(line[-1] for line in expected), 123457)

    def test_views_have_no_money_value_only_proportions(self):
        small = allocation.largest_remainder(999, [(A, 1), (B, 2)])
        large = allocation.largest_remainder(999, [(A, 1000), (B, 2000)])
        self.assertEqual([line[-1] for line in small], [line[-1] for line in large])

    def test_zero_total_weight_is_refused(self):
        with self.assertRaises(allocation.AllocationRefused):
            allocation.largest_remainder(100, [])

    def test_month_bounds_are_one_utc_calendar_month(self):
        starts, ends = allocation.month_bounds("2026-12")
        self.assertEqual((starts.isoformat(), ends.isoformat()),
                         ("2026-12-01T00:00:00+00:00", "2027-01-01T00:00:00+00:00"))
        self.assertEqual(allocation.month_bounds("2027-02")[1].isoformat(), "2027-03-01T00:00:00+00:00")


class AllocationRunTests(AllocationTestCase):
    def test_a_run_splits_reconciled_revenue_conserves_every_minor_unit_and_holds_it(self):
        version = self.policy()
        snapshot_id = self.snapshot(rows((A, 1), (B, 1), (C, 1)))
        ids = self.records("6.00", "4.01")  # R = 1001; pool = 1001 x 5000 / 10000 = 500.5 -> half-even 500
        at = self.month_period.ends_at + timedelta(seconds=1)
        run = self.compute(version, snapshot_id, ids, at=at)
        self.assertEqual((run.revenue_total_minor, run.creator_pool_minor, run.platform_share_minor),
                         (1001, 500, 501))
        lines = {line.account_id: line.amount_minor for line in run.lines.all()}
        self.assertEqual(lines, {A: 167, B: 167, C: 166})
        self.assertEqual(sum(lines.values()), run.creator_pool_minor)
        self.assertEqual((run.total_weight, run.period_id, run.basis_snapshot_id), (3, self.month_period.id,
                                                                                    snapshot_id))
        self.assertEqual((run.hold_days, run.hold_until), (30, at + timedelta(days=30)))  # O11: 30-day hold
        self.assertEqual(allocation.recompute_hash(run), run.run_hash)
        self.assertEqual(set(run.revenue.values_list("revenue_record_id", flat=True)), set(ids))
        # Nothing is posted: review, approval and the T5 journal are later slices.
        self.assertEqual((Journal.objects.count(), Posting.objects.count()), (0, 0))

    def test_the_pool_rounds_half_even_once(self):
        snapshot_id = self.snapshot(rows((A, 2), (B, 1)))
        version = self.policy()
        usd = self.compute(version, snapshot_id, self.records("10.01"))  # 500.5 -> 500 (even)
        lrd = self.compute(version, snapshot_id, self.records("10.03", currency="LRD"), currency="LRD",
                           key="allocation-run-000002")  # 501.5 -> 502 (even)
        self.assertEqual((usd.creator_pool_minor, lrd.creator_pool_minor), (500, 502))
        for run, total in ((usd, 1001), (lrd, 1003)):
            self.assertEqual(run.creator_pool_minor + run.platform_share_minor, total)
            self.assertEqual(sum(run.lines.values_list("amount_minor", flat=True)), run.creator_pool_minor)

    def test_the_same_inputs_in_any_order_reproduce_the_same_run_hash(self):
        version = self.policy()
        snapshot_id = self.snapshot(rows(*[(uuid.UUID(int=n), n) for n in range(1, 30)]))
        ids = self.records("1.00", "2.03", "17.11", "0.07")
        hashes = []
        for seed in range(3):
            shuffled = ids[:]
            random.Random(seed).shuffle(shuffled)
            try:
                with transaction.atomic():
                    hashes.append(self.compute(version, snapshot_id, shuffled, key=f"allocation-run-order-{seed}"
                                               ).run_hash)
                    raise _Rollback  # forget the run so the same records can be computed again from scratch
            except _Rollback:
                pass
        self.assertEqual(len(set(hashes)), 1)
        self.assertEqual(AllocationRun.objects.count(), 0)

    def test_a_run_is_computed_once_per_key_and_once_per_period_and_currency(self):
        version = self.policy()
        snapshot_id = self.snapshot(rows((A, 1), (B, 3)))
        ids = self.records("5.00", "7.00")
        run = self.compute(version, snapshot_id, ids)
        self.assertEqual(self.compute(version, snapshot_id, list(reversed(ids))).id, run.id)
        self.assertEqual((AllocationRun.objects.count(), AllocationLine.objects.count(),
                          AllocationRunRevenue.objects.count()), (1, 2, 2))
        self.refused("idempotency_conflict", version=version, snapshot_id=snapshot_id, ids=ids[:1])
        self.refused("period_already_allocated", version=version, snapshot_id=snapshot_id,
                     ids=self.records("1.00"), key="allocation-run-000002")
        with self.assertRaises(IntegrityError), transaction.atomic():  # a record enters at most one run
            AllocationRunRevenue.objects.create(run=run, revenue_record_id=ids[0])
        self.assertEqual(AllocationRun.objects.count(), 1)

    def test_a_run_and_its_lines_can_never_be_edited_or_deleted(self):
        run = self.compute(self.policy(), self.snapshot(rows((A, 1))), self.records("1.00"))
        attempts = (lambda: AllocationRun.objects.filter(pk=run.pk).update(creator_pool_minor=1),
                    lambda: AllocationRun.objects.filter(pk=run.pk).update(hold_until=self.now),
                    lambda: AllocationRun.objects.filter(pk=run.pk).delete(),
                    lambda: AllocationLine.objects.filter(run=run).update(amount_minor=1),
                    lambda: AllocationLine.objects.filter(run=run).delete(),
                    lambda: AllocationRunRevenue.objects.filter(run=run).delete(),
                    lambda: ViewsSnapshotRow.objects.update(qualified_views=99),
                    lambda: ViewsSnapshotRow.objects.all().delete())
        for attempt in attempts:
            with self.assertRaises((IntegrityError, DatabaseError)), transaction.atomic():
                attempt()
        self.assertEqual(AllocationRun.objects.get().creator_pool_minor, 50)


class PeriodCutoffTests(AllocationTestCase):
    def setUp(self):
        super().setUp()
        self.version = self.policy()

    def test_a_run_needs_its_closed_period_to_be_the_snapshot_month_and_to_have_ended(self):
        snapshot_id, ids = self.snapshot(rows((A, 1))), self.records("10.00")
        self.refused("period_not_ended", version=self.version, snapshot_id=snapshot_id, ids=ids,
                     at=self.month_period.ends_at - timedelta(seconds=1))
        earlier = self.closed_period(previous_month(self.month))
        self.refused("period_mismatch", version=self.version, snapshot_id=snapshot_id, ids=ids, period=earlier,
                     at=self.month_period.ends_at + timedelta(seconds=1))
        self.assertEqual(AllocationRun.objects.count(), 0)

    def test_an_open_or_closing_period_is_refused(self):
        month = previous_month(self.month)
        snapshot_id = self.snapshot(rows((A, 1)), month=month)
        period = self.closed_period(month, close=False)
        for _ in range(2):
            self.refused("period_not_closed", version=self.version, snapshot_id=snapshot_id,
                         ids=self.records("1.00"), period=period, at=self.month_period.ends_at + timedelta(seconds=1))
            if period.state == "open":
                period = close_period(period, approve=False)
            else:
                period = close_period_approval(period)

    def test_revenue_recorded_after_the_period_end_waits_for_a_later_period(self):
        month = previous_month(self.month)
        snapshot_id, period = self.snapshot(rows((A, 1)), month=month), self.closed_period(month)
        self.refused("revenue_after_cutoff", version=self.version, snapshot_id=snapshot_id, ids=self.records("1.00"),
                     period=period, at=self.month_period.ends_at + timedelta(seconds=1))


class FailClosedTests(AllocationTestCase):
    def setUp(self):
        super().setUp()
        self.snapshot_id = self.snapshot(rows((A, 1), (B, 1)))
        self.ids = self.records("10.00")

    def test_without_an_approved_policy_nothing_is_computed(self):
        version = sharing_policy.draft(FIXTURE, label="unapproved", author_id=AUTHOR)
        self.refused("policy_not_approved", version=version, snapshot_id=self.snapshot_id, ids=self.ids)
        sharing_policy.submit(version.id, actor_id=AUTHOR)
        self.refused("policy_not_approved", version=version, snapshot_id=self.snapshot_id, ids=self.ids)
        self.assertEqual(AllocationRun.objects.count(), 0)

    def test_an_approved_policy_is_not_used_before_it_takes_effect(self):
        self.refused("policy_not_effective", version=self.policy(), snapshot_id=self.snapshot_id, ids=self.ids,
                     at=self.now)

    def test_a_snapshot_whose_rows_are_not_verified_cannot_be_used(self):
        snapshot_id = uuid.uuid4()
        inbox.receive(*self.snapshot_event(snapshot_id, previous_month(self.month), "ab" * 32))
        self.refused("snapshot_not_verified", version=self.policy(), snapshot_id=snapshot_id, ids=self.ids)

    def test_a_points_snapshot_id_is_not_a_basis(self):
        self.refused("snapshot_unknown", version=self.policy(), snapshot_id=uuid.uuid4(), ids=self.ids)

    def test_only_reconciled_revenue_of_a_shareable_class_in_the_run_currency_enters_a_pool(self):
        version = self.policy()
        recorded = self.records("3.00", reconciled=False)
        self.refused("revenue_not_shareable", version=version, snapshot_id=self.snapshot_id, ids=recorded)
        lrd = self.records("3.00", currency="LRD")
        self.refused("currency_mismatch", version=version, snapshot_id=self.snapshot_id, ids=self.ids + lrd)
        sponsorship_only = self.policy("fixture-sponsorship", shareable_classes=["sponsorship"])
        self.refused("revenue_not_shareable", version=sponsorship_only, snapshot_id=self.snapshot_id, ids=self.ids)
        self.refused("revenue_unknown", version=sponsorship_only, snapshot_id=self.snapshot_id, ids=[uuid.uuid4()])
        self.refused("currency_not_approved", version=sponsorship_only, snapshot_id=self.snapshot_id, ids=self.ids,
                     currency="EUR")
        self.assertEqual(AllocationRun.objects.count(), 0)

    def test_views_alone_never_produce_money(self):
        self.refused("no_revenue", version=self.policy(), snapshot_id=self.snapshot_id, ids=[])
        self.assertEqual(AllocationRun.objects.count(), 0)

    def test_a_snapshot_with_no_views_allocates_nothing(self):
        snapshot_id = self.snapshot(rows(), month=previous_month(self.month))
        self.refused("zero_eligible_weight", version=self.policy(), snapshot_id=snapshot_id, ids=self.ids,
                     period=self.closed_period(previous_month(self.month)),
                     at=self.month_period.ends_at + timedelta(seconds=1))

    def test_a_change_to_the_owner_approved_values_stops_every_run_of_an_older_version(self):
        version = self.policy()
        changed = {**POLICY, "creator_pool": {**CREATOR_POOL, "allocation_hold_days": 45}}
        with override_settings(FINANCE_POLICY=changed):
            refused = self.refused("parameter_not_approved", version=version, snapshot_id=self.snapshot_id,
                                   ids=self.ids)
        self.assertEqual(refused.detail, ("hold_policy",))
        with override_settings(FINANCE_POLICY={"currencies": POLICY["currencies"]}):
            self.refused("policy_file_unavailable", version=version, snapshot_id=self.snapshot_id, ids=self.ids)
        self.assertEqual(AllocationRun.objects.count(), 0)


class SnapshotLoadTests(AllocationTestCase):
    def test_rows_load_only_when_they_reproduce_the_signed_hash(self):
        snapshot_id, month = uuid.uuid4(), self.month
        good = rows((A, 10), (B, 20))
        digest = snapshots.views_digest(snapshot_id, month, "qualified_views_v1",
                                        [(uuid.UUID(r["creator_account_id"]), r["qualified_views"]) for r in good])
        inbox.receive(*self.snapshot_event(snapshot_id, month, digest))
        for bad, code in ((rows((A, 10), (B, 21)), "snapshot_hash_mismatch"), (rows((A, 10)), "snapshot_hash_mismatch"),
                          (rows((A, 10), (A, 20)), "snapshot_rows_duplicate"), (rows((A, 0)), "snapshot_rows_invalid"),
                          (rows((A, 1.5)), "snapshot_rows_invalid"),
                          ([{"creator_account_id": str(A)}], "snapshot_rows_invalid"),
                          ([{"account_id": str(A), "eligible_points": 10}], "snapshot_rows_invalid")):
            with self.subTest(bad=bad), self.assertRaises(snapshots.SnapshotRefused) as caught:
                snapshots.load_views(snapshot_id, bad)
            self.assertEqual(caught.exception.code, code)
        self.assertEqual(ViewsSnapshotRow.objects.count(), 0)
        loaded = snapshots.load_views(snapshot_id, list(reversed(good)))
        self.assertEqual((loaded.row_count, loaded.total_views), (2, 30))
        self.assertEqual(snapshots.load_views(snapshot_id, good).pk, loaded.pk)
        self.assertEqual(ViewsSnapshotRow.objects.count(), 2)
        with self.assertRaises(snapshots.SnapshotRefused):
            snapshots.load_views(uuid.uuid4(), good)


class SharingPolicyTests(AllocationTestCase):
    def submitted(self, label="policy-under-review", **changes):
        version = sharing_policy.draft({**FIXTURE, **changes}, label=label, author_id=AUTHOR)
        return sharing_policy.submit(version.id, actor_id=AUTHOR)

    def approve(self, version, **changes):
        arguments = {"approver_id": APPROVER, "evidence_ref": "test-evidence:fixture",
                     "effective_from": self.now + timedelta(days=1), "now": self.now, **changes}
        with self.assertRaises(sharing_policy.PolicyRefused) as caught:
            sharing_policy.approve(version.id, **arguments)
        version.refresh_from_db()
        self.assertEqual(version.status, "submitted")
        return caught.exception

    def test_the_provisional_40_60_direction_cannot_be_activated_while_other_rules_are_open(self):
        direction = {name: None for name in sharing_policy.PARAMETERS}
        direction.update(creator_share_bps=4000, platform_share_bps=6000)  # DEC-P2-05 provisional owner direction
        version = sharing_policy.draft(direction, label="dec-p2-05-provisional", author_id=AUTHOR)
        sharing_policy.submit(version.id, actor_id=AUTHOR)
        with patch.object(sharing_policy, "require_approver"):
            refused = self.approve(version)
        self.assertEqual(refused.code, "parameter_not_approved")
        self.assertEqual(set(refused.parameters), set(sharing_policy.PARAMETERS) - {"creator_share_bps",
                                                                                     "platform_share_bps"})

    def test_a_version_must_agree_with_the_owner_approved_o11_values(self):
        cases = {"pool_rounding": "half_up", "shareable_classes": ["direct_advertising", "ticket_platform_fee"],
                 "hold_policy": {"hold_days": 10}}
        with patch.object(sharing_policy, "require_approver"):
            for n, (name, value) in enumerate(cases.items()):
                with self.subTest(name=name):
                    refused = self.approve(self.submitted(f"disagrees-{n}", **{name: value}))
                    self.assertEqual((refused.code, refused.parameters), ("parameter_not_approved", (name,)))
            with override_settings(FINANCE_POLICY={"currencies": POLICY["currencies"]}):
                self.assertEqual(self.approve(self.submitted("no-file")).code, "policy_file_unavailable")
        # Every O11 shareable class may be listed; ticket face value can never be, whatever the file says.
        self.policy("all-o11-classes", shareable_classes=list(CREATOR_POOL["shareable_source_classes"]))
        for classes in (["ticket_face_value"], ["sponsorship", "ticket_face_value"]):
            with self.assertRaises(sharing_policy.PolicyRefused) as caught:
                sharing_policy.draft({**FIXTURE, "shareable_classes": classes}, label="face-value", author_id=AUTHOR)
            self.assertEqual(caught.exception.code, "parameter_unsupported")

    def test_approval_fails_closed_until_finance_grants_and_step_up_exist(self):
        self.assertEqual(self.approve(self.submitted()).code, "approver_authority_unavailable")

    def test_approval_needs_a_different_approver_independent_evidence_and_a_future_start(self):
        version = self.submitted()
        with patch.object(sharing_policy, "require_approver"):
            self.assertEqual(self.approve(version, approver_id=AUTHOR).code, "self_approval")
            self.assertEqual(self.approve(version, evidence_ref="").code, "independent_evidence_missing")
            self.assertEqual(self.approve(version, effective_from=self.now).code, "retroactive_effect")
            draft = sharing_policy.draft(FIXTURE, label="still-a-draft", author_id=AUTHOR)
            with self.assertRaises(sharing_policy.PolicyRefused) as caught:
                sharing_policy.approve(draft.id, approver_id=APPROVER, evidence_ref="test-evidence:fixture",
                                       effective_from=self.now + timedelta(days=1), now=self.now)
            self.assertEqual(caught.exception.code, "policy_state")
        with self.assertRaises(sharing_policy.PolicyRefused) as caught:
            sharing_policy.submit(draft.id, actor_id=APPROVER)
        self.assertEqual(caught.exception.code, "not_author")

    def test_no_parameter_has_a_default_and_unbuilt_rules_are_refused(self):
        cases = ({k: v for k, v in FIXTURE.items() if k != "tax_policy"},
                 {**FIXTURE, "surprise": 1})
        for parameters in cases:
            with self.subTest(parameters=parameters), self.assertRaises(sharing_policy.PolicyRefused) as caught:
                sharing_policy.draft(parameters, label="malformed", author_id=AUTHOR)
            self.assertEqual(caught.exception.code, "policy_malformed")
        unsupported = {"creator_share_bps": 40.0, "pool_rounding": "bankers", "reserve_policy": {"basis_points": 500},
                       "tax_policy": 0, "fx_policy": {"rate": "1.00"}, "shareable_classes": ["ticket_face_value"],
                       "allocation_method": "pro_rata_floor", "allocation_basis": "eligible_points",
                       "hold_policy": {"hold_days": 0}}
        for name, value in unsupported.items():
            with self.subTest(name=name), self.assertRaises(sharing_policy.PolicyRefused) as caught:
                sharing_policy.draft({**FIXTURE, name: value}, label=f"bad-{name}", author_id=AUTHOR)
            self.assertEqual((caught.exception.code, caught.exception.parameters), ("parameter_unsupported", (name,)))
        with self.assertRaises(sharing_policy.PolicyRefused):
            sharing_policy.draft({**FIXTURE, "platform_share_bps": 6000}, label="does-not-add-up", author_id=AUTHOR)
        self.assertEqual(SharingPolicyVersion.objects.count(), 0)

    def test_a_version_never_changes_and_only_sandbox_fixtures_exist(self):
        version = self.policy()
        for change in ({"parameters": {**FIXTURE, "creator_share_bps": 9000}}, {"content_hash": "0" * 64},
                       {"author_id": APPROVER}):
            with self.subTest(change=change), self.assertRaises((IntegrityError, DatabaseError)), \
                    transaction.atomic():
                SharingPolicyVersion.objects.filter(pk=version.pk).update(**change)
        with self.assertRaises((IntegrityError, DatabaseError)), transaction.atomic():
            SharingPolicyVersion.objects.filter(pk=version.pk).delete()
        with self.assertRaises(IntegrityError), transaction.atomic():
            SharingPolicyVersion.objects.create(label="live", environment="live", parameters=FIXTURE,
                                                content_hash=sharing_policy.content_hash(FIXTURE), author_id=AUTHOR)
        with self.assertRaises(IntegrityError), transaction.atomic():  # approved without a distinct approver
            SharingPolicyVersion.objects.create(label="self", status="approved", parameters=FIXTURE,
                                                content_hash=sharing_policy.content_hash(FIXTURE), author_id=AUTHOR,
                                                approver_id=AUTHOR, independent_evidence_ref="x",
                                                effective_from=self.now, approved_at=self.now)


def _refused_by_database(test, queryset, **change):
    with test.assertRaises((IntegrityError, DatabaseError)), transaction.atomic():
        queryset.update(**change)


class ApprovalImmutabilityTests(AllocationTestCase):
    """Review finding 1: once approved, nothing about the approval can change, in the database itself."""

    def test_an_approved_version_cannot_be_backdated_reset_or_reattributed(self):
        version = self.policy()
        approved = SharingPolicyVersion.objects.filter(pk=version.pk)
        for change in ({"effective_from": self.now - timedelta(days=30)}, {"status": "draft"},
                       {"status": "submitted"}, {"approver_id": uuid.UUID(int=3)},
                       {"independent_evidence_ref": "test-evidence:other"},
                       {"approved_at": self.now - timedelta(days=1)},
                       {"effective_until": self.now + timedelta(days=1)}):
            with self.subTest(change=change):
                _refused_by_database(self, approved, **change)
        stored = approved.get()
        self.assertEqual((stored.status, stored.effective_from, stored.approver_id, stored.effective_until),
                         ("approved", version.effective_from, APPROVER, None))

    def test_status_moves_only_forward_one_step_and_a_superseded_version_is_final(self):
        draft = sharing_policy.draft(FIXTURE, label="direct-jump", author_id=AUTHOR)
        drafts = SharingPolicyVersion.objects.filter(pk=draft.pk)
        _refused_by_database(self, drafts, status="approved", approver_id=APPROVER,
                             independent_evidence_ref="test-evidence:x", effective_from=self.now,
                             approved_at=self.now)
        _refused_by_database(self, drafts, status="superseded")
        first = self.policy("first")
        self.policy("second")  # supersedes the first from its own start
        superseded = SharingPolicyVersion.objects.filter(pk=first.pk)
        self.assertEqual(superseded.get().status, "superseded")
        for change in ({"status": "approved"}, {"effective_until": self.now + timedelta(days=9)},
                       {"effective_from": self.now}):
            with self.subTest(change=change):
                _refused_by_database(self, superseded, **change)


class PolicyInForceTests(AllocationTestCase):
    """Review finding 2: exactly one version is in force at any instant, and only it can be used."""

    def test_approval_supersedes_the_previous_version_at_the_new_start(self):
        snapshot_id = self.snapshot(rows((A, 1), (B, 1)))
        end = self.month_period.ends_at
        old = self.policy("old")
        new = self.policy("new", creator_share_bps=2000, platform_share_bps=8000, _start=end + timedelta(days=1))
        old.refresh_from_db()
        self.assertEqual((old.status, old.effective_until), ("superseded", new.effective_from))
        self.assertEqual(sharing_policy.in_force(end).pk, old.pk)
        self.assertEqual(sharing_policy.in_force(new.effective_from).pk, new.pk)
        self.assertIsNone(sharing_policy.in_force(self.now))
        # The old version applies only inside its window; the new one only inside its own.
        in_new = new.effective_from + timedelta(seconds=1)
        self.refused("policy_not_in_force", version=old, snapshot_id=snapshot_id, ids=self.records("10.00"), at=in_new)
        self.refused("policy_not_effective", version=new, snapshot_id=snapshot_id, ids=self.records("10.00"))
        run = self.compute(old, snapshot_id, self.records("10.00"), key="allocation-run-old-window")
        self.assertEqual(run.creator_pool_minor, 500)
        run = self.compute(new, snapshot_id, self.records("10.00", currency="LRD"), currency="LRD", at=in_new,
                           key="allocation-run-new-window")
        self.assertEqual(run.creator_pool_minor, 200)

    def test_a_new_version_must_start_after_the_one_it_replaces_and_two_cannot_be_approved(self):
        current = self.policy("current")
        later = sharing_policy.draft(FIXTURE, label="overlapping", author_id=AUTHOR)
        sharing_policy.submit(later.id, actor_id=AUTHOR)
        with patch.object(sharing_policy, "require_approver"), \
                self.assertRaises(sharing_policy.PolicyRefused) as caught:
            sharing_policy.approve(later.id, approver_id=APPROVER, evidence_ref="test-evidence:fixture",
                                   effective_from=current.effective_from, now=self.now)
        self.assertEqual(caught.exception.code, "effective_overlap")
        current.refresh_from_db()
        self.assertEqual(current.status, "approved")
        with self.assertRaises(IntegrityError), transaction.atomic():
            SharingPolicyVersion.objects.create(
                label="second-approved", status="approved", parameters=FIXTURE,
                content_hash=sharing_policy.content_hash(FIXTURE), author_id=AUTHOR, approver_id=APPROVER,
                independent_evidence_ref="test-evidence:x", effective_from=self.now, approved_at=self.now)


class UndecidedInputTests(AllocationTestCase):
    """The engine refuses on its own while the payee-eligibility snapshot (FIN design 5.3; DR-FIN-16) is not built,
    even with reconciled revenue, a closed period, a verified views snapshot and an approved policy."""
    stand_in_for_undecided_inputs = False

    def test_every_run_is_refused_until_the_eligibility_snapshot_exists(self):
        version, snapshot_id, ids = self.policy(), self.snapshot(rows((A, 1))), self.records("10.00")
        self.refused("eligibility_snapshot_unavailable", version=version, snapshot_id=snapshot_id, ids=ids)
        self.assertEqual((AllocationRun.objects.count(), AllocationRunRevenue.objects.count()), (0, 0))


class RevenueStateTests(AllocationTestCase):
    def test_a_revenue_record_moves_only_one_step_forward(self):
        record = RevenueRecord.objects.filter(pk=self.records("1.00", reconciled=False)[0])
        for state in ("collected", "reconciled"):  # skipping a step
            with self.subTest(state=state):
                _refused_by_database(self, record, state=state)
        record.update(state="recognized")
        _refused_by_database(self, record, state="recorded")  # backwards
        record.update(state="collected")
        record.update(state="reconciled")
        _refused_by_database(self, record, state="collected")
        self.assertEqual(record.get().state, "reconciled")

    def test_a_pool_beyond_the_largest_amount_is_refused(self):
        version, snapshot_id = self.policy(), self.snapshot(rows((A, 1)))
        ids = self.records("46116860184273879.04", "46116860184273879.04")  # 2 x 2^62 minor units > 2^63 - 1
        self.refused("revenue_out_of_range", version=version, snapshot_id=snapshot_id, ids=ids)


class CreatorPoolPolicyFileTests(LedgerTestCase):
    """The test file's `creator_pool` is the DEC-P2-27 O11 block, moved into the provisional policy's live keys."""

    def test_the_o11_values_are_the_live_finance_keys(self):
        import yaml

        document = yaml.safe_load((ROOT / "docs/architecture/PHASE-02_Provisional_Policy.yaml").read_text())
        live, approved = document["finance"], document["dec_p2_27"]["finance_sandbox"]
        self.assertEqual(live["rounding_mode"], CREATOR_POOL["rounding_mode"])
        self.assertEqual(live["allocation_basis"], CREATOR_POOL["allocation_basis"])
        self.assertEqual(live["creator_shareable_source_classes"], CREATOR_POOL["shareable_source_classes"])
        self.assertEqual(live["allocation_hold_days"], CREATOR_POOL["allocation_hold_days"])
        self.assertEqual(live["statements"], CREATOR_POOL["statements"])
        self.assertFalse(live["ticket_face_value_creator_shareable"])
        self.assertEqual((approved["rounding_mode"], approved["allocation_basis"], approved["allocation_hold_days"],
                          approved["statements"]), (live["rounding_mode"], live["allocation_basis"],
                                                    live["allocation_hold_days"], live["statements"]))
        names = {"network_ads": "network_advertising", "direct_ads": "direct_advertising", "sponsorship": "sponsorship"}
        self.assertEqual([names[item] for item in approved["shareable_sources"]],
                         live["creator_shareable_source_classes"])

    def test_a_malformed_or_partial_creator_pool_block_is_unavailable(self):
        from service import policy

        for broken in ({}, {**CREATOR_POOL, "rounding_mode": None}, {**CREATOR_POOL, "allocation_hold_days": "30"},
                       {**CREATOR_POOL, "allocation_basis": "eligible_points"},
                       {**CREATOR_POOL, "shareable_source_classes": ["ticket_face_value"]},
                       {**CREATOR_POOL, "statements": "email"}, {k: v for k, v in CREATOR_POOL.items()
                                                                 if k != "decision_reference"}):
            with self.subTest(broken=broken), override_settings(FINANCE_POLICY={**POLICY, "creator_pool": broken}), \
                    self.assertRaises(policy.PolicyUnavailable):
                policy.creator_pool_rules()
        self.assertEqual(policy.creator_pool_rules()["allocation_hold_days"], 30)


class DomainWorkerRoutingTests(SignedEvents, LedgerTestCase):
    def setUp(self):
        super().setUp()
        import os
        patcher = patch.dict(os.environ, {  # the same local, unconnected broker settings as test_privacy
            "KOLOVIBE_RABBITMQ_URL": "amqps://finance:p@localhost:5671/kv",
            "KOLOVIBE_BROKER_CONNECT_TIMEOUT_SECONDS": "2", "KOLOVIBE_BROKER_PUBLISH_TIMEOUT_SECONDS": "3",
            "KOLOVIBE_BROKER_CONFIRM_TIMEOUT_SECONDS": "4", "KOLOVIBE_DEAD_LETTER_MODE": "log"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_worker_routes_signed_revenue_and_views_facts_to_the_inbox(self):
        from service import domain_worker

        self.assertEqual(domain_worker.INBOX_PRODUCERS, inbox.PRODUCERS)
        message = self.invoice("2.50")
        self.assertEqual(domain_worker.receive_event.run(*message), "accepted")
        self.assertEqual(domain_worker.receive_event.run(*message), "replayed")
        snapshot = self.snapshot_event(uuid.uuid4(), "2026-10", "ab" * 32)
        self.assertEqual(domain_worker.receive_event.run(*snapshot), "accepted")
        from service import event_signing
        with self.assertRaises(event_signing.UnverifiedEvent):
            domain_worker.receive_event.run(*self.points_snapshot_event(uuid.uuid4(), uuid.uuid4(), "ab" * 32))

    def test_a_missing_policy_file_is_retried_never_guessed(self):
        from service import domain_worker, policy

        with override_settings(FINANCE_POLICY={}), self.assertRaises(policy.PolicyUnavailable):
            domain_worker.receive_event.run(*self.invoice("2.50"))
        self.assertEqual(RevenueRecord.objects.count(), 0)


class NoPointsToCashTests(LedgerTestCase):
    """Decision J and O11: Points and views are relative weights at most, never money."""
    FORBIDDEN = re.compile(r"(points?_(to|per)_(cash|money|usd|lrd|minor)"
                           r"|(cash|money|value|rate|price)_per_(point|view)"
                           r"|(point|view)_(value|rate|price)|redeem)", re.IGNORECASE)

    def test_no_finance_source_defines_a_points_or_views_to_money_path(self):
        source = Path(__file__).resolve().parents[1] / "service"
        offenders = [str(path) for path in source.rglob("*.py") if self.FORBIDDEN.search(path.read_text())]
        self.assertEqual(offenders, [])

    def test_a_snapshot_row_holds_a_weight_and_no_money_field(self):
        self.assertEqual({field.name for field in ViewsSnapshotRow._meta.get_fields()},
                         {"id", "snapshot", "creator_account_id", "qualified_views"})
        self.assertEqual({field.name for field in PointsSnapshotRow._meta.get_fields()},
                         {"id", "snapshot", "account_id", "eligible_points"})

    def test_the_engine_never_reads_points(self):
        source = (Path(__file__).resolve().parents[1] / "service" / "allocation.py").read_text()
        self.assertNotIn("PointsSnapshot", source)
        self.assertNotIn("eligible_points", source)
