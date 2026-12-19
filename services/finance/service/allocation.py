"""Creator-pool allocation from a finalized qualified-views snapshot (P5-02, #314; FIN accounting design 5.3; FN-R-031
to FN-R-034, FN-R-040; Decision J; DEC-P2-05, DEC-P2-17, DEC-P2-27 O11).

A run divides money that already exists as revenue; qualified views only decide the proportions. Per closed
calendar-month ledger period and currency:

1. R = the sum of the chosen revenue records. Each must be reconciled, in that currency, of a class the policy lists
   as shareable (O11: network ads, direct ads, sponsorship; ticket face value never), recorded before the period's
   end, and not already in another run.
2. Creator pool = R x creator_share_bps / 10000, rounded once in the policy's `pool_rounding` (O11: half-even); the
   platform share is the complement, so pool + platform = R exactly.
3. Each creator's share = floor(pool x views / total views); the minor units left over go one each by largest
   remainder, ties by ascending account id, so the shares add up to the pool exactly.
4. The new allocations are held for the policy's hold (O11: 30 days) from computation: `hold_until`.

The basis is the period's finalized qualified views per creator, signed by Engagement, never Points (O11). Neither
views nor points become money: no rate, value or conversion per view exists, multiplying every weight by the same
factor leaves every share unchanged, and without revenue there is nothing to allocate. Every input is fixed and hashed:
the same inputs reproduce the same `run_hash` whatever order they arrive in. A run is immutable, computed at most once
per idempotency key and once per period and currency, and posts nothing: review, two-person approval and the T5
journal (FIN design 6) come later.

The period cut-off (`require_period_cutoff`) is the ledger period itself: the run names a closed ledger period whose
bounds are exactly the snapshot's calendar month in UTC (Liberia keeps GMT all year), and it runs only after the
period's end. When to close a period stays a human decision: a fin_preparer requests and a different fin_approver
approves it, 5 days after month end at the earliest (DEC-P2-30 P7; service/periods.py). The signed payee-eligibility snapshot (DR-FIN-16; `require_eligibility_snapshot`) is not
built either, so the engine still refuses every run on its own until it is.
"""
import hashlib
from datetime import datetime, timedelta, timezone as dt_timezone
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone

from . import ledger, money, policy, sharing_policy
from .event_signing import canonical
from .models import (AllocationLine, AllocationRun, AllocationRunRevenue, Period, RevenueRecord,
                     SharingPolicyVersion, ViewsSnapshot, ViewsSnapshotLoad)

MAX_RECORDS = 10_000  # engineering bound on one run, not a policy value


class AllocationRefused(ValueError):
    def __init__(self, code, detail=()):
        super().__init__(code)
        self.code, self.detail = code, tuple(detail)


def _sha(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def month_bounds(month):
    """"2026-12" -> (2026-12-01T00:00Z, 2027-01-01T00:00Z): one calendar month (`allocation_period`) in UTC."""
    year, number = int(month[:4]), int(month[5:7])
    start = datetime(year, number, 1, tzinfo=dt_timezone.utc)
    return start, datetime(year + number // 12, number % 12 + 1, 1, tzinfo=dt_timezone.utc)


def require_period_cutoff(period, snapshot, now):
    """The run's ledger period is closed, is exactly the snapshot's calendar month, and has ended (FIN design 5.3)."""
    if period.state != Period.State.CLOSED:
        raise AllocationRefused("period_not_closed")
    if (period.starts_at, period.ends_at) != month_bounds(snapshot.period):
        raise AllocationRefused("period_mismatch")
    if now < period.ends_at:
        raise AllocationRefused("period_not_ended")


def require_eligibility_snapshot(snapshot):
    """The signed payee-eligibility snapshot recorded in each run (FIN design 5.3; DR-FIN-16; FN-R-032). It is
    undecided and not built, so every run is refused here."""
    raise AllocationRefused("eligibility_snapshot_unavailable")


def largest_remainder(pool, weights):
    """[(account id, weight, floor, remainder, rank, adjustment, amount)] in account order. `weights` are positive
    integers keyed by account id; the amounts sum to `pool` exactly."""
    total = sum(weight for _, weight in weights)
    if type(pool) is not int or pool < 0 or total <= 0:
        raise AllocationRefused("zero_eligible_weight")
    rows = sorted((str(account), weight, *divmod(pool * weight, total)) for account, weight in weights)
    left = pool - sum(row[2] for row in rows)
    ranking = sorted(range(len(rows)), key=lambda i: (-rows[i][3], rows[i][0]))
    rank = {index: position for position, index in enumerate(ranking, start=1)}
    return [(account, weight, floor, remainder, rank[i], int(rank[i] <= left), floor + int(rank[i] <= left))
            for i, (account, weight, floor, remainder) in enumerate(rows)]


def _inputs(version, period, snapshot, currency, record_ids):
    return {"policy_version": str(version.id), "policy_hash": version.content_hash, "period": str(period.id),
            "basis": "finalized_qualified_views_per_creator", "snapshot": str(snapshot.snapshot_id),
            "snapshot_period": snapshot.period, "snapshot_hash": snapshot.snapshot_hash, "currency": currency,
            "revenue_records": sorted(str(record) for record in record_ids)}


def _revenue(record_ids, currency, shareable, cutoff):
    records = list(RevenueRecord.objects.select_for_update().filter(id__in=record_ids).order_by("id"))
    if len(records) != len(record_ids):
        raise AllocationRefused("revenue_unknown")
    for record in records:
        if record.currency != currency:
            raise AllocationRefused("currency_mismatch", [str(record.id)])
        if record.state != RevenueRecord.State.RECONCILED or record.source_class not in shareable:
            raise AllocationRefused("revenue_not_shareable", [str(record.id)])
        if record.recorded_at >= cutoff:
            raise AllocationRefused("revenue_after_cutoff", [str(record.id)])
    if AllocationRunRevenue.objects.filter(revenue_record__in=records).exists():
        raise AllocationRefused("revenue_already_allocated")
    return records


def compute(*, policy_version_id, period_id, snapshot_id, currency, revenue_record_ids, idempotency_key, now=None):
    """Compute and store one run, or return the identical run already stored under `idempotency_key`."""
    now = now or timezone.now()
    if not isinstance(idempotency_key, str) or not 16 <= len(idempotency_key) <= 128:
        raise AllocationRefused("idempotency_key")
    if not isinstance(revenue_record_ids, (list, tuple, set, frozenset)) or not revenue_record_ids:
        raise AllocationRefused("no_revenue")  # no revenue, no pool: points alone never produce money
    try:
        ids = [UUID(str(record)) for record in revenue_record_ids]
    except ValueError:
        raise AllocationRefused("revenue_invalid") from None
    if len(ids) > MAX_RECORDS or len(set(ids)) != len(ids):
        raise AllocationRefused("revenue_invalid")
    version = SharingPolicyVersion.objects.filter(pk=policy_version_id).first()
    period = Period.objects.filter(pk=period_id).first()
    snapshot = ViewsSnapshot.objects.filter(snapshot_id=snapshot_id).first()
    if version is None:
        raise AllocationRefused("policy_unknown")
    if period is None:
        raise AllocationRefused("period_unknown")
    if snapshot is None:
        raise AllocationRefused("snapshot_unknown")
    inputs = _inputs(version, period, snapshot, currency, ids)
    inputs_hash = _sha(inputs)
    try:
        with transaction.atomic():
            existing = AllocationRun.objects.filter(idempotency_key=idempotency_key).first()
            if existing is not None:
                if existing.inputs_hash != inputs_hash:
                    raise AllocationRefused("idempotency_conflict")
                return existing
            try:
                parameters = sharing_policy.active_parameters(version, now)
            except sharing_policy.PolicyRefused as refused:
                raise AllocationRefused(refused.code, refused.parameters) from None
            try:
                ledger.approved_currency(currency)
            except (ledger.LedgerError, policy.PolicyUnavailable):
                raise AllocationRefused("currency_not_approved") from None
            if not ViewsSnapshotLoad.objects.filter(snapshot=snapshot).exists():
                raise AllocationRefused("snapshot_not_verified")
            require_period_cutoff(period, snapshot, now)
            require_eligibility_snapshot(snapshot)
            if AllocationRun.objects.filter(period=period, currency=currency).exists():
                raise AllocationRefused("period_already_allocated")
            weights = list(snapshot.rows.values_list("creator_account_id", "qualified_views"))
            if not weights:
                raise AllocationRefused("zero_eligible_weight")
            records = _revenue(ids, currency, parameters["shareable_classes"], period.ends_at)
            revenue = sum(record.amount_minor for record in records)
            if revenue > money.MAX_MINOR:
                raise AllocationRefused("revenue_out_of_range")
            pool = money.divide(revenue * parameters["creator_share_bps"], 10000, parameters["pool_rounding"])
            lines = largest_remainder(pool, weights)
            hold_days = parameters["hold_policy"]["hold_days"]
            outputs = {"revenue_total": revenue, "creator_pool": pool, "platform_share": revenue - pool,
                       "total_weight": sum(weight for _, weight in weights), "hold_days": hold_days,
                       "lines": [[account, weight, amount] for account, weight, *_, amount in lines]}
            run = AllocationRun.objects.create(
                idempotency_key=idempotency_key, policy_version=version, policy_hash=version.content_hash,
                period=period, basis_snapshot=snapshot, snapshot_hash=snapshot.snapshot_hash, currency=currency,
                hold_days=hold_days, hold_until=now + timedelta(days=hold_days),
                revenue_total_minor=revenue, creator_pool_minor=pool, platform_share_minor=revenue - pool,
                total_weight=outputs["total_weight"], inputs_hash=inputs_hash,
                run_hash=_sha({"inputs": inputs, "outputs": outputs}), computed_at=now)
            AllocationRunRevenue.objects.bulk_create([AllocationRunRevenue(run=run, revenue_record=record)
                                                      for record in records])
            AllocationLine.objects.bulk_create([
                AllocationLine(run=run, account_id=account, weight=weight, floor_minor=floor, remainder=remainder,
                               rank=rank, adjustment_minor=adjustment, amount_minor=amount)
                for account, weight, floor, remainder, rank, adjustment, amount in lines])
            return run
    except IntegrityError:
        # A concurrent run took this key, or one of these records: answer with the winner or refuse. Any other
        # integrity failure (a check constraint) is a defect and is raised as it is.
        existing = AllocationRun.objects.filter(idempotency_key=idempotency_key).first()
        if existing is not None:
            if existing.inputs_hash == inputs_hash:
                return existing
            raise AllocationRefused("idempotency_conflict") from None
        if AllocationRunRevenue.objects.filter(revenue_record_id__in=ids).exists():
            raise AllocationRefused("revenue_already_allocated") from None
        if AllocationRun.objects.filter(period_id=period.id, currency=currency).exists():
            raise AllocationRefused("period_already_allocated") from None
        raise


def recompute_hash(run):
    """The run hash recomputed from the stored inputs and lines alone (FN-R-034), for a verifier or a reviewer."""
    inputs = _inputs(run.policy_version, run.period, run.basis_snapshot, run.currency,
                     run.revenue.values_list("revenue_record_id", flat=True))
    lines = sorted([str(line.account_id), line.weight, line.amount_minor] for line in run.lines.all())
    outputs = {"revenue_total": run.revenue_total_minor, "creator_pool": run.creator_pool_minor,
               "platform_share": run.platform_share_minor, "total_weight": run.total_weight,
               "hold_days": run.hold_days, "lines": lines}
    return _sha({"inputs": inputs, "outputs": outputs})
