"""The finalized monthly qualified-views snapshot for Finance (DEC-P2-27 O11; audit BE-10 and BE-11; catalogue
`kolovibe.engagement.qualified_views_snapshot.finalized.v1`, Finance consumer services/finance/service/inbox.py).

A snapshot covers one calendar month in UTC, the same month boundaries as Finance's periods. It can be finalized only
after the month has ended: a qualification is stamped with the server's own time, so no later write can add a view to
a past month. Rule `qualified_watch_v1` counts each server-qualified play (DEC-003, `QualifiedWatch`) whose
qualification time falls in the month, per creator account, and leaves out every play still covered by an active
fraud hold on that account and video when the snapshot is taken (held views never weigh an allocation). Self-plays
never qualify (the Gateway refuses them). A creator with no counted play has no row.

Finalizing is idempotent: the first call stores the snapshot, its rows and the ids-only domain fact in one
transaction; every later call for the month returns the stored snapshot and writes nothing. The fact carries the id,
month, rule version and the hash of the rows only. Finance reads the rows separately, signed, from
`/internal/engagement/views-snapshots/<id>`, and stores them only when they reproduce the signed hash. The hash rule
is Finance's (`snapshots.views_digest`): SHA-256 of the canonical JSON of the snapshot id, the month, the rule version
and every [creator account id, qualified views] pair in account order.
"""
import hashlib
import json
import re
from datetime import UTC, datetime

from django.db import IntegrityError, transaction
from django.db.models import Count, Exists, OuterRef, Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from . import events
from .event_signing import canonical
from .models import FraudHold, QualifiedWatch, ViewsSnapshot, ViewsSnapshotRow

RULE_VERSION = "qualified_watch_v1"
PERIOD = re.compile(r"(20[0-9]{2})-(0[1-9]|1[0-2])")
MAX_ROWS = 100_000  # Finance's bound on one snapshot load (snapshots.MAX_ROWS)


class SnapshotRefused(ValueError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def month_bounds(period):
    match = PERIOD.fullmatch(period) if isinstance(period, str) else None
    if match is None:
        raise SnapshotRefused("period_invalid")
    year, month = int(match.group(1)), int(match.group(2))
    start = datetime(year, month, 1, tzinfo=UTC)
    end = datetime(year + month // 12, month % 12 + 1, 1, tzinfo=UTC)
    return start, end


def digest(snapshot_id, period, rule_version, rows):
    """Finance's verification rule (services/finance/service/snapshots.py views_digest), byte for byte."""
    ordered = sorted([str(account), views] for account, views in rows)
    return hashlib.sha256(canonical({"snapshot_id": str(snapshot_id), "period": period, "rule_version": rule_version,
                                     "rows": ordered})).hexdigest()


def _counted(start, end):
    held = FraudHold.objects.filter(account_id=OuterRef("account_id"), video_id=OuterRef("video_id"), active=True).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()))
    return (QualifiedWatch.objects.filter(qualified_at__gte=start, qualified_at__lt=end)
            .exclude(Exists(held)).values("creator_user_id").annotate(views=Count("id")).order_by("creator_user_id"))


def finalize(period, *, now=None):
    """(snapshot, created). Refuses a month that has not ended."""
    start, end = month_bounds(period)
    if (now or timezone.now()) < end:
        raise SnapshotRefused("period_open")
    existing = ViewsSnapshot.objects.filter(period=period).first()
    if existing is not None:
        return existing, False
    try:
        with transaction.atomic():
            rows = [(row["creator_user_id"], row["views"]) for row in _counted(start, end)]
            if len(rows) > MAX_ROWS:
                raise SnapshotRefused("snapshot_too_large")
            snapshot = ViewsSnapshot(period=period, rule_version=RULE_VERSION, row_count=len(rows),
                                     total_views=sum(views for _, views in rows))
            snapshot.snapshot_hash = digest(snapshot.snapshot_id, period, RULE_VERSION, rows)
            snapshot.save(force_insert=True)
            ViewsSnapshotRow.objects.bulk_create([ViewsSnapshotRow(snapshot=snapshot, creator_account_id=account,
                                                                   qualified_views=views) for account, views in rows])
            events.record_domain_event(
                events.VIEWS_SNAPSHOT_FINALIZED, aggregate_id=snapshot.snapshot_id, aggregate_version=1,
                data={"snapshot_id": str(snapshot.snapshot_id), "period": period, "rule_version": RULE_VERSION,
                      "snapshot_hash": snapshot.snapshot_hash})
    except IntegrityError:
        existing = ViewsSnapshot.objects.filter(period=period).first()
        if existing is None:
            raise
        return existing, False  # a concurrent finalization of the same month won
    return snapshot, True


@never_cache
@require_POST
def snapshot_rows(request, snapshot_id):
    """Finance alone reads a finalized snapshot's rows (signed POST, empty JSON body; no query string)."""
    if getattr(request, "service_caller", None) != "finance":
        return JsonResponse({"detail": "Forbidden", "code": "forbidden"}, status=403)
    try:
        if request.GET or json.loads(request.body or b"{}") != {}:
            raise ValueError
    except ValueError:
        return JsonResponse({"detail": "Invalid request", "code": "invalid_request"}, status=400)
    snapshot = ViewsSnapshot.objects.filter(pk=snapshot_id).first()
    if snapshot is None:
        return JsonResponse({"detail": "Not found", "code": "not_found"}, status=404)
    rows = [{"creator_account_id": str(account), "qualified_views": views}
            for account, views in snapshot.rows.order_by("creator_account_id").values_list("creator_account_id",
                                                                                           "qualified_views")]
    return JsonResponse({"snapshot_id": str(snapshot.snapshot_id), "period": snapshot.period,
                         "rule_version": snapshot.rule_version, "snapshot_hash": snapshot.snapshot_hash,
                         "rows": rows})
