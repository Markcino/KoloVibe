"""P5-02 (#314): creator-pool allocation from a finalized Points snapshot (FIN design 5.3; FN-R-030 to FN-R-034,
FN-R-040; Decision J; DEC-P2-05, DEC-P2-17).

Every policy value here is an obviously artificial sandbox fixture, not a recommendation. The one exception is the
test that loads the provisional 40/60 owner direction to show it cannot be activated while the other rules are open.
Revenue records are stepped to reconciled directly because no reconciliation slice exists yet; that stands in for it.
The allocation period, ledger cut-off and payee-eligibility snapshot (DR-FIN-13, DR-FIN-16) are undecided, so the
engine refuses every run on its own; AllocationTestCase stands in for them, and UndecidedInputTests proves the refusal.
"""
import random
import re
import uuid
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.db import DatabaseError, IntegrityError, transaction
from django.utils import timezone
from service import allocation, inbox, sharing_policy, snapshots
from service.models import (AllocationLine, AllocationRun, AllocationRunRevenue, Journal, PointsSnapshotRow, Posting,
                            RevenueRecord, SharingPolicyVersion)

from .signing import SignedEvents
from .support import LedgerTestCase

NA = {"not_applicable": "sandbox_fixture_only"}
FIXTURE = {"creator_share_bps": 5000, "platform_share_bps": 5000, "shareable_classes": ["direct_advertising"],
           "pool_rounding": "half_up", "allocation_method": sharing_policy.ALLOCATION_METHOD,
           "net_revenue_policy": NA, "reserve_policy": NA, "tax_policy": NA, "fx_policy": NA, "hold_policy": NA,
           "minimum_allocation": NA}
AUTHOR, APPROVER = uuid.UUID(int=1), uuid.UUID(int=2)
A, B, C = (uuid.UUID(f"00000000-0000-4000-8000-00000000000{n}") for n in (1, 2, 3))


class _Rollback(Exception):
    pass


class AllocationTestCase(SignedEvents, LedgerTestCase):
    stand_in_for_undecided_inputs = True

    def setUp(self):
        super().setUp()
        self.now = timezone.now()
        self.approvals = 0
        if self.stand_in_for_undecided_inputs:
            for name in ("require_period_cutoff", "require_eligibility_snapshot"):
                patcher = patch.object(allocation, name)
                patcher.start()
                self.addCleanup(patcher.stop)

    def policy(self, label="fixture-1", **changes):
        """An approved sandbox-fixture version. Approval authority (grants, step-up) is not built, so the test stands
        in for it; every other approval rule still runs. Each new version starts 10 s after the previous one and
        supersedes it from then on."""
        version = sharing_policy.draft({**FIXTURE, **changes}, label=label, author_id=AUTHOR)
        sharing_policy.submit(version.id, actor_id=AUTHOR)
        self.approvals += 1
        with patch.object(sharing_policy, "require_approver"):
            return sharing_policy.approve(version.id, approver_id=APPROVER, evidence_ref="test-evidence:fixture",
                                          effective_from=self.now + timedelta(seconds=10 * self.approvals),
                                          now=self.now)

    def snapshot(self, rows):
        snapshot_id, period_id = uuid.uuid4(), uuid.uuid4()
        pairs = [(uuid.UUID(row["account_id"]), row["eligible_points"]) for row in rows]
        digest = snapshots.row_digest(snapshot_id, period_id, "points_rules_v1", pairs)
        inbox.receive(*self.snapshot_event(snapshot_id, period_id, digest))
        snapshots.load(snapshot_id, rows)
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

    def compute(self, version, snapshot_id, ids, key="allocation-run-000001", currency="USD", later=True, at=None):
        """By default, 1 s into `version`'s own window; `later=False` is before any version starts."""
        if at is None:
            at = (version.effective_from or self.now) + timedelta(seconds=1) if later else self.now
        return allocation.compute(policy_version_id=version.id, snapshot_id=snapshot_id, currency=currency,
                                  revenue_record_ids=ids, idempotency_key=key, now=at)

    def refused(self, code, **kwargs):
        with self.assertRaises(allocation.AllocationRefused) as caught:
            self.compute(**kwargs)
        self.assertEqual(caught.exception.code, code)
        return caught.exception


def rows(*pairs):
    return [{"account_id": str(account), "eligible_points": points} for account, points in pairs]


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

    def test_points_have_no_money_value_only_proportions(self):
        weights = [(A, 3), (B, 5), (C, 11)]
        scaled = [(account, points * 1000003) for account, points in weights]
        amounts = [line[-1] for line in allocation.largest_remainder(9999, weights)]
        self.assertEqual([line[-1] for line in allocation.largest_remainder(9999, scaled)], amounts)
        self.assertEqual([line[-1] for line in allocation.largest_remainder(0, weights)], [0, 0, 0])

    def test_zero_total_weight_is_refused(self):
        with self.assertRaises(allocation.AllocationRefused):
            allocation.largest_remainder(100, [])


class AllocationRunTests(AllocationTestCase):
    def test_a_run_splits_reconciled_revenue_and_conserves_every_minor_unit(self):
        version = self.policy()
        snapshot_id = self.snapshot(rows((A, 1), (B, 1), (C, 1)))
        ids = self.records("6.00", "4.01")  # R = 1001; pool = 1001 x 5000 / 10000 = 500.5 -> half_up 501
        run = self.compute(version, snapshot_id, ids)
        self.assertEqual((run.revenue_total_minor, run.creator_pool_minor, run.platform_share_minor),
                         (1001, 501, 500))
        lines = {line.account_id: line.amount_minor for line in run.lines.all()}
        self.assertEqual(lines, {A: 167, B: 167, C: 167})
        self.assertEqual(sum(lines.values()), run.creator_pool_minor)
        self.assertEqual(run.total_weight, 3)
        self.assertEqual(allocation.recompute_hash(run), run.run_hash)
        self.assertEqual(set(run.revenue.values_list("revenue_record_id", flat=True)), set(ids))
        # Nothing is posted: review, approval and the T5 journal are later slices.
        self.assertEqual((Journal.objects.count(), Posting.objects.count()), (0, 0))

    def test_the_pool_rounds_once_in_the_policys_own_mode(self):
        ids = {mode: self.records("10.01") for mode in ("half_up", "half_even", "down")}
        snapshot_id = self.snapshot(rows((A, 2), (B, 1)))
        expected = {"half_up": 501, "half_even": 500, "down": 500}  # 1001 x 5000 / 10000 = 500.5
        for n, (mode, records) in enumerate(ids.items()):
            run = self.compute(self.policy(f"fixture-{mode}", pool_rounding=mode), snapshot_id, records,
                               key=f"allocation-run-rounding-{n}")
            with self.subTest(mode=mode):
                self.assertEqual(run.creator_pool_minor, expected[mode])
                self.assertEqual(run.creator_pool_minor + run.platform_share_minor, 1001)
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

    def test_a_run_is_computed_once_per_key_and_a_record_enters_one_run(self):
        version = self.policy()
        snapshot_id = self.snapshot(rows((A, 1), (B, 3)))
        ids = self.records("5.00", "7.00")
        run = self.compute(version, snapshot_id, ids)
        self.assertEqual(self.compute(version, snapshot_id, list(reversed(ids))).id, run.id)
        self.assertEqual((AllocationRun.objects.count(), AllocationLine.objects.count(),
                          AllocationRunRevenue.objects.count()), (1, 2, 2))
        self.refused("idempotency_conflict", version=version, snapshot_id=snapshot_id, ids=ids[:1])
        self.refused("revenue_already_allocated", version=version, snapshot_id=snapshot_id, ids=ids[:1],
                     key="allocation-run-000002")
        self.assertEqual(AllocationRun.objects.count(), 1)

    def test_a_run_and_its_lines_can_never_be_edited_or_deleted(self):
        run = self.compute(self.policy(), self.snapshot(rows((A, 1))), self.records("1.00"))
        attempts = (lambda: AllocationRun.objects.filter(pk=run.pk).update(creator_pool_minor=1),
                    lambda: AllocationLine.objects.filter(run=run).update(amount_minor=1),
                    lambda: AllocationLine.objects.filter(run=run).delete(),
                    lambda: AllocationRunRevenue.objects.filter(run=run).delete(),
                    lambda: PointsSnapshotRow.objects.update(eligible_points=99))
        for attempt in attempts:
            with self.assertRaises((IntegrityError, DatabaseError)), transaction.atomic():
                attempt()
        self.assertEqual(AllocationRun.objects.get().creator_pool_minor, 50)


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
                     later=False)

    def test_a_snapshot_whose_rows_are_not_verified_cannot_be_used(self):
        snapshot_id = uuid.uuid4()
        inbox.receive(*self.snapshot_event(snapshot_id, uuid.uuid4(), "ab" * 32))
        self.refused("snapshot_not_verified", version=self.policy(), snapshot_id=snapshot_id, ids=self.ids)

    def test_only_reconciled_revenue_of_a_shareable_class_in_the_run_currency_enters_a_pool(self):
        version = self.policy()
        recorded = self.records("3.00", reconciled=False)
        self.refused("revenue_not_shareable", version=version, snapshot_id=self.snapshot_id, ids=recorded)
        lrd = self.records("3.00", currency="LRD")
        self.refused("currency_mismatch", version=version, snapshot_id=self.snapshot_id, ids=self.ids + lrd)
        sponsorship_only = self.policy("fixture-sponsorship", shareable_classes=["sponsorship"])
        self.refused("revenue_not_shareable", version=sponsorship_only, snapshot_id=self.snapshot_id, ids=self.ids)
        self.refused("revenue_unknown", version=version, snapshot_id=self.snapshot_id, ids=[uuid.uuid4()])
        self.refused("currency_not_approved", version=version, snapshot_id=self.snapshot_id, ids=self.ids,
                     currency="EUR")
        self.assertEqual(AllocationRun.objects.count(), 0)

    def test_points_alone_never_produce_money(self):
        self.refused("no_revenue", version=self.policy(), snapshot_id=self.snapshot_id, ids=[])
        self.assertEqual(AllocationRun.objects.count(), 0)

    def test_a_snapshot_with_no_eligible_weight_allocates_nothing(self):
        self.refused("zero_eligible_weight", version=self.policy(), snapshot_id=self.snapshot(rows()), ids=self.ids)
        self.assertEqual(AllocationRun.objects.count(), 0)


class SnapshotLoadTests(AllocationTestCase):
    def test_rows_load_only_when_they_reproduce_the_signed_hash(self):
        snapshot_id, period_id = uuid.uuid4(), uuid.uuid4()
        good = rows((A, 10), (B, 20))
        digest = snapshots.row_digest(snapshot_id, period_id, "points_rules_v1",
                                      [(uuid.UUID(r["account_id"]), r["eligible_points"]) for r in good])
        inbox.receive(*self.snapshot_event(snapshot_id, period_id, digest))
        for bad, code in ((rows((A, 10), (B, 21)), "snapshot_hash_mismatch"), (rows((A, 10)), "snapshot_hash_mismatch"),
                          (rows((A, 10), (A, 20)), "snapshot_rows_duplicate"), (rows((A, 0)), "snapshot_rows_invalid"),
                          (rows((A, 1.5)), "snapshot_rows_invalid"), ([{"account_id": str(A)}], "snapshot_rows_invalid")):
            with self.subTest(bad=bad), self.assertRaises(snapshots.SnapshotRefused) as caught:
                snapshots.load(snapshot_id, bad)
            self.assertEqual(caught.exception.code, code)
        self.assertEqual(PointsSnapshotRow.objects.count(), 0)
        loaded = snapshots.load(snapshot_id, list(reversed(good)))
        self.assertEqual((loaded.row_count, loaded.total_points), (2, 30))
        self.assertEqual(snapshots.load(snapshot_id, good).pk, loaded.pk)
        self.assertEqual(PointsSnapshotRow.objects.count(), 2)
        with self.assertRaises(snapshots.SnapshotRefused):
            snapshots.load(uuid.uuid4(), good)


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
                       "allocation_method": "pro_rata_floor"}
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

    def setUp(self):
        super().setUp()
        self.snapshot_id = self.snapshot(rows((A, 1), (B, 1)))

    def test_approval_supersedes_the_previous_version_at_the_new_start(self):
        old, new = self.policy("old"), self.policy("new", creator_share_bps=2000, platform_share_bps=8000)
        old.refresh_from_db()
        self.assertEqual((old.status, old.effective_until), ("superseded", new.effective_from))
        self.assertEqual(sharing_policy.in_force(old.effective_from + timedelta(seconds=1)).pk, old.pk)
        self.assertEqual(sharing_policy.in_force(new.effective_from).pk, new.pk)
        self.assertIsNone(sharing_policy.in_force(self.now))
        # The old version applies only inside its window; the new one only inside its own.
        self.refused("policy_not_in_force", version=old, snapshot_id=self.snapshot_id, ids=self.records("10.00"),
                     at=new.effective_from + timedelta(seconds=1))
        self.refused("policy_not_effective", version=new, snapshot_id=self.snapshot_id, ids=self.records("10.00"),
                     at=old.effective_from + timedelta(seconds=1))
        run = self.compute(old, self.snapshot_id, self.records("10.00"), key="allocation-run-old-window")
        self.assertEqual(run.creator_pool_minor, 500)
        run = self.compute(new, self.snapshot_id, self.records("10.00"), key="allocation-run-new-window")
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
    """Review finding 3: the engine refuses on its own while the period, ledger cut-off and payee-eligibility snapshot
    (FIN design 5.3; DR-FIN-13, DR-FIN-16) are undecided, even with reconciled revenue and an approved policy."""
    stand_in_for_undecided_inputs = False

    def test_every_run_is_refused_until_the_period_cutoff_and_eligibility_exist(self):
        version, snapshot_id, ids = self.policy(), self.snapshot(rows((A, 1))), self.records("10.00")
        self.refused("period_cutoff_undecided", version=version, snapshot_id=snapshot_id, ids=ids)
        with patch.object(allocation, "require_period_cutoff"):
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


class NoPointsToCashTests(LedgerTestCase):
    """Decision J: Points are relative weights, never money. Finance has no rate, value or conversion for a point."""
    FORBIDDEN = re.compile(r"(points?_(to|per)_(cash|money|usd|lrd|minor)|(cash|money|value|rate|price)_per_point"
                           r"|point_(value|rate|price)|redeem)", re.IGNORECASE)

    def test_no_finance_source_defines_a_points_to_money_path(self):
        source = Path(__file__).resolve().parents[1] / "service"
        offenders = [str(path) for path in source.rglob("*.py") if self.FORBIDDEN.search(path.read_text())]
        self.assertEqual(offenders, [])

    def test_a_snapshot_row_holds_a_weight_and_no_money_field(self):
        fields = {field.name for field in PointsSnapshotRow._meta.get_fields()}
        self.assertEqual(fields, {"id", "snapshot", "account_id", "eligible_points"})
