"""Creator-pool allocation from a finalized Points snapshot (P5-02, #314; FIN accounting design 5.3; FN-R-031 to
FN-R-034, FN-R-040; Decision J; DEC-P2-05, DEC-P2-17).

A run divides money that already exists as revenue; points only decide the proportions. Per currency:

1. R = the sum of the chosen revenue records. Each must be reconciled, in that currency, of a class the policy lists
   as shareable, and not already in another run.
2. Creator pool = R x creator_share_bps / 10000, rounded once in the policy's `pool_rounding`; the platform share is
   the complement, so pool + platform = R exactly.
3. Each eligible account's share = floor(pool x points / total points); the minor units left over go one each by
   largest remainder, ties by ascending account id, so the shares add up to the pool exactly.

Points never become money: no rate, value or conversion per point exists, multiplying every weight by the same factor
leaves every share unchanged, and without revenue there is nothing to allocate. Every input is fixed and hashed: the
same inputs reproduce the same `run_hash` whatever order they arrive in. A run is immutable, computed at most once per
idempotency key, and posts nothing: review, two-person approval and the T5 journal (FIN design 6) come later.

The engine refuses every run on its own while two of FIN design 5.3's fixed inputs do not exist: the allocation period
with its ledger cut-off (DR-FIN-13; `require_period_cutoff`), and the signed payee-eligibility snapshot (DR-FIN-16;
`require_eligibility_snapshot`). When they are decided and built they become hashed inputs of the run, the snapshot's
period must match the run's, and only eligible payees are allocated. Until then no run is computed, whatever state
revenue reaches.
"""
import hashlib
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone

from . import ledger, money, policy, sharing_policy
from .event_signing import canonical
from .models import (AllocationLine, AllocationRun, AllocationRunRevenue, PointsSnapshot, PointsSnapshotLoad,
                     RevenueRecord, SharingPolicyVersion)

MAX_RECORDS = 10_000  # engineering bound on one run, not a policy value


class AllocationRefused(ValueError):
    def __init__(self, code, detail=()):
        super().__init__(code)
        self.code, self.detail = code, tuple(detail)


def _sha(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def require_period_cutoff(snapshot):
    """The allocation period, its match to the snapshot's period and the ledger cut-off (FIN design 5.3; DR-FIN-13).
    The period and cut-off rule is undecided, so every run is refused here."""
    raise AllocationRefused("period_cutoff_undecided")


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


def _inputs(version, snapshot, currency, record_ids):
    return {"policy_version": str(version.id), "policy_hash": version.content_hash,
            "snapshot": str(snapshot.snapshot_id), "snapshot_hash": snapshot.snapshot_hash, "currency": currency,
            "revenue_records": sorted(str(record) for record in record_ids)}


def _revenue(record_ids, currency, shareable):
    records = list(RevenueRecord.objects.select_for_update().filter(id__in=record_ids).order_by("id"))
    if len(records) != len(record_ids):
        raise AllocationRefused("revenue_unknown")
    for record in records:
        if record.currency != currency:
            raise AllocationRefused("currency_mismatch", [str(record.id)])
        if record.state != RevenueRecord.State.RECONCILED or record.source_class not in shareable:
            raise AllocationRefused("revenue_not_shareable", [str(record.id)])
    if AllocationRunRevenue.objects.filter(revenue_record__in=records).exists():
        raise AllocationRefused("revenue_already_allocated")
    return records


def compute(*, policy_version_id, snapshot_id, currency, revenue_record_ids, idempotency_key, now=None):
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
    snapshot = PointsSnapshot.objects.filter(snapshot_id=snapshot_id).first()
    if version is None:
        raise AllocationRefused("policy_unknown")
    if snapshot is None:
        raise AllocationRefused("snapshot_unknown")
    inputs = _inputs(version, snapshot, currency, ids)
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
            if not PointsSnapshotLoad.objects.filter(snapshot=snapshot).exists():
                raise AllocationRefused("snapshot_not_verified")
            require_period_cutoff(snapshot)
            require_eligibility_snapshot(snapshot)
            weights = list(snapshot.rows.values_list("account_id", "eligible_points"))
            records = _revenue(ids, currency, parameters["shareable_classes"])
            revenue = sum(record.amount_minor for record in records)
            if revenue > money.MAX_MINOR:
                raise AllocationRefused("revenue_out_of_range")
            pool = money.divide(revenue * parameters["creator_share_bps"], 10000, parameters["pool_rounding"])
            lines = largest_remainder(pool, weights)
            outputs = {"revenue_total": revenue, "creator_pool": pool, "platform_share": revenue - pool,
                       "total_weight": sum(weight for _, weight in weights),
                       "lines": [[account, weight, amount] for account, weight, *_, amount in lines]}
            run = AllocationRun.objects.create(
                idempotency_key=idempotency_key, policy_version=version, policy_hash=version.content_hash,
                snapshot=snapshot, snapshot_hash=snapshot.snapshot_hash, currency=currency,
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
        raise


def recompute_hash(run):
    """The run hash recomputed from the stored inputs and lines alone (FN-R-034), for a verifier or a reviewer."""
    inputs = _inputs(run.policy_version, run.snapshot, run.currency,
                     run.revenue.values_list("revenue_record_id", flat=True))
    lines = sorted([str(line.account_id), line.weight, line.amount_minor] for line in run.lines.all())
    outputs = {"revenue_total": run.revenue_total_minor, "creator_pool": run.creator_pool_minor,
               "platform_share": run.platform_share_minor, "total_weight": run.total_weight, "lines": lines}
    return _sha({"inputs": inputs, "outputs": outputs})
