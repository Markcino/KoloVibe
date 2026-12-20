"""Load a finalized basis snapshot's weights (P5-02, #314; FIN design 10 BasisProvider; DEC-P2-27 O11).

DEC-P2-27 O11 makes the allocation basis finalized qualified views per creator, never Points: `load_views` is the only
loader a run can use. The Points loader below is retained for snapshots announced before O11 and is never read by the
engine.

Points signs only the snapshot's id, period, rule version and hash (`kolovibe.points.eligible_snapshot.finalized.v1`,
service/inbox.py). The rows arrive separately; they are stored only when they reproduce the signed hash exactly, all
at once, and never change afterwards. A row is an account id and its eligible points: a relative weight with no money
value. Nothing here reads the Points database, and no function in Finance turns points into an amount.

The Points row digest below is retained only for snapshots announced before O11. Its read (DOC-205
`p2_get_internal_points_eligible_snapshots_id`) is superseded by DEC-P2-27 O11 and will not be built.

The views snapshot (audit BE-10/11) is produced by Engagement (services/engagement/service/views_snapshots.py), whose
digest reproduces `views_digest` on a shared contract vector (tests/test_views_snapshot_contract.py). Engagement serves
the rows to Finance alone at `/internal/engagement/views-snapshots/{id}`; the Finance client that fetches them and
calls `load_views` is not built yet, so no real snapshot loads, which fails closed.
"""
import hashlib
from uuid import UUID

from django.db import IntegrityError, transaction

from .event_signing import canonical
from .models import PointsSnapshot, PointsSnapshotLoad, PointsSnapshotRow

MAX_ROWS = 100_000          # engineering bound on one snapshot load, not a policy value
MAX_POINTS = 2 ** 53        # per row, and MAX_TOTAL for the snapshot: both fit the database's 64-bit integers
MAX_TOTAL = 2 ** 62


class SnapshotRefused(ValueError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def row_digest(snapshot_id, period_id, rule_version, rows):
    """SHA-256 of the canonical snapshot: its identity and every (account id, points) pair in account order."""
    ordered = sorted([str(account), points] for account, points in rows)
    return hashlib.sha256(canonical({"snapshot_id": str(snapshot_id), "period_id": str(period_id),
                                     "rule_version": rule_version, "rows": ordered})).hexdigest()


def _rows(raw):
    if not isinstance(raw, list) or len(raw) > MAX_ROWS:
        raise SnapshotRefused("snapshot_rows_invalid")
    rows, seen = [], set()
    for row in raw:
        if not isinstance(row, dict) or set(row) != {"account_id", "eligible_points"}:
            raise SnapshotRefused("snapshot_rows_invalid")
        try:
            account = UUID(row["account_id"])
        except (ValueError, TypeError, AttributeError):
            raise SnapshotRefused("snapshot_rows_invalid") from None
        points = row["eligible_points"]
        if str(account) != row["account_id"] or type(points) is not int or not 0 < points <= MAX_POINTS:
            raise SnapshotRefused("snapshot_rows_invalid")
        if account in seen:
            raise SnapshotRefused("snapshot_rows_duplicate")
        seen.add(account)
        rows.append((account, points))
    if sum(points for _, points in rows) > MAX_TOTAL:
        raise SnapshotRefused("snapshot_rows_invalid")
    return rows


def load(snapshot_id, raw_rows):
    """Verify `raw_rows` ([{"account_id", "eligible_points"}]) against the signed hash and store them once. Loading the
    same rows again returns the existing load; anything that does not reproduce the hash is refused."""
    snapshot = PointsSnapshot.objects.filter(snapshot_id=snapshot_id).first()
    if snapshot is None:
        raise SnapshotRefused("snapshot_unknown")
    rows = _rows(raw_rows)
    digest = row_digest(snapshot.snapshot_id, snapshot.period_id, snapshot.rule_version, rows)
    if digest != snapshot.snapshot_hash:
        raise SnapshotRefused("snapshot_hash_mismatch")
    existing = PointsSnapshotLoad.objects.filter(snapshot=snapshot).first()
    if existing is not None:
        return existing  # the rows that reproduce this hash are, by construction, the rows already stored
    try:
        with transaction.atomic():
            loaded = PointsSnapshotLoad.objects.create(snapshot=snapshot, row_count=len(rows),
                                                       total_points=sum(points for _, points in rows))
            PointsSnapshotRow.objects.bulk_create(
                [PointsSnapshotRow(snapshot=snapshot, account_id=account, eligible_points=points)
                 for account, points in sorted(rows)])
            return loaded
    except IntegrityError:  # a concurrent load of the same verified rows won
        existing = PointsSnapshotLoad.objects.filter(snapshot=snapshot).first()
        if existing is None:
            raise
        return existing


# ---- qualified views per creator (DEC-P2-27 O11: the allocation basis; never Points) --------------------------------
def views_digest(snapshot_id, period, rule_version, rows):
    """SHA-256 of the canonical views snapshot: its identity, its month and every (creator account id, qualified
    views) pair in account order. Engagement's producer uses the same rule (see the module docstring)."""
    ordered = sorted([str(account), views] for account, views in rows)
    return hashlib.sha256(canonical({"snapshot_id": str(snapshot_id), "period": period, "rule_version": rule_version,
                                     "rows": ordered})).hexdigest()


def _views_rows(raw):
    if not isinstance(raw, list) or len(raw) > MAX_ROWS:
        raise SnapshotRefused("snapshot_rows_invalid")
    rows, seen = [], set()
    for row in raw:
        if not isinstance(row, dict) or set(row) != {"creator_account_id", "qualified_views"}:
            raise SnapshotRefused("snapshot_rows_invalid")
        try:
            account = UUID(row["creator_account_id"])
        except (ValueError, TypeError, AttributeError):
            raise SnapshotRefused("snapshot_rows_invalid") from None
        views = row["qualified_views"]
        if str(account) != row["creator_account_id"] or type(views) is not int or not 0 < views <= MAX_POINTS:
            raise SnapshotRefused("snapshot_rows_invalid")
        if account in seen:
            raise SnapshotRefused("snapshot_rows_duplicate")
        seen.add(account)
        rows.append((account, views))
    if sum(views for _, views in rows) > MAX_TOTAL:
        raise SnapshotRefused("snapshot_rows_invalid")
    return rows


def load_views(snapshot_id, raw_rows):
    """Verify `raw_rows` ([{"creator_account_id", "qualified_views"}]) against the signed hash and store them once.
    Loading the same rows again returns the existing load; anything that does not reproduce the hash is refused."""
    from .models import ViewsSnapshot, ViewsSnapshotLoad, ViewsSnapshotRow

    snapshot = ViewsSnapshot.objects.filter(snapshot_id=snapshot_id).first()
    if snapshot is None:
        raise SnapshotRefused("snapshot_unknown")
    rows = _views_rows(raw_rows)
    if views_digest(snapshot.snapshot_id, snapshot.period, snapshot.rule_version, rows) != snapshot.snapshot_hash:
        raise SnapshotRefused("snapshot_hash_mismatch")
    existing = ViewsSnapshotLoad.objects.filter(snapshot=snapshot).first()
    if existing is not None:
        return existing
    try:
        with transaction.atomic():
            loaded = ViewsSnapshotLoad.objects.create(snapshot=snapshot, row_count=len(rows),
                                                      total_views=sum(views for _, views in rows))
            ViewsSnapshotRow.objects.bulk_create(
                [ViewsSnapshotRow(snapshot=snapshot, creator_account_id=account, qualified_views=views)
                 for account, views in sorted(rows)])
            return loaded
    except IntegrityError:
        existing = ViewsSnapshotLoad.objects.filter(snapshot=snapshot).first()
        if existing is None:
            raise
        return existing
