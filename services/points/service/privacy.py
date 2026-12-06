"""Points privacy participation without changing the append-only non-cash ledger."""
import uuid

from django.db import transaction
from django.db.models import Q

from .events import (
    ERASURE_CONFIRMED, ERASURE_REQUESTED, EXPORT_DELIVERED, EXPORT_REQUESTED, SERVICE,
    accept_once, record_reply,
)
from .models import AuditEvent, DailyAwardCount, PointsEntry, QualificationReceipt

EXPORT_ROW_LIMIT = 5000


def _request(payload):
    if not isinstance(payload, dict) or set(payload) != {"request_id", "account_id", "service"} \
            or payload["service"] != SERVICE:
        raise ValueError("Invalid Points privacy request")
    for field in ("request_id", "account_id"):
        try:
            if str(uuid.UUID(payload[field])) != payload[field]:
                raise ValueError
        except (KeyError, TypeError, ValueError, AttributeError):
            raise ValueError("Invalid Points privacy request") from None
    return payload["request_id"], payload["account_id"]


def erase(event_id, payload):
    request_id, account_id = _request(payload)
    with transaction.atomic():
        if not accept_once(event_id, ERASURE_REQUESTED):
            return False
        checks = {
            "points_ledger": PointsEntry.objects.filter(creator_user_id=account_id),
            "qualification_receipts": QualificationReceipt.objects.filter(creator_user_id=account_id),
            "daily_counts": DailyAwardCount.objects.filter(creator_user_id=account_id),
            "audit_events": AuditEvent.objects.filter(
                Q(actor_id=account_id) | Q(subject_type="account", subject_id=account_id)),
        }
        record_reply(
            ERASURE_CONFIRMED,
            {"request_id": request_id, "account_id": account_id, "service": SERVICE,
             "counts": {}, "retained": [name for name, rows in checks.items() if rows.exists()]},
            account_id=account_id, correlation_id=request_id,
        )
        return True


# ---- Access export ---------------------------------------------------------
def _plain(value):
    if isinstance(value, uuid.UUID):
        return str(value)
    return value.isoformat() if hasattr(value, "isoformat") else value


def _rows(queryset, fields):
    rows = list(queryset.order_by("pk").values_list(*fields)[:EXPORT_ROW_LIMIT + 1])
    return [
        {field.replace("__", "_"): _plain(value) for field, value in zip(fields, row)}
        for row in rows[:EXPORT_ROW_LIMIT]
    ], len(rows) > EXPORT_ROW_LIMIT


def export(event_id, payload):
    request_id, account_id = _request(payload)
    with transaction.atomic():
        if not accept_once(event_id, EXPORT_REQUESTED):
            return False
        tables = {
            "points_entries": (
                PointsEntry.objects.filter(creator_user_id=account_id),
                ("entry_id", "source_decision_id", "entry_type", "rule_version",
                 "reversal_of_id", "reason_code", "video_id"),
            ),
            "qualification_receipts": (
                QualificationReceipt.objects.filter(creator_user_id=account_id),
                ("id", "status", "reason_code"),
            ),
        }
        data, truncated = {}, []
        for name, (queryset, fields) in tables.items():
            data[name], cut = _rows(queryset, fields)
            if cut:
                truncated.append(name)
        audit = AuditEvent.objects.filter(
            Q(actor_id=account_id) | Q(subject_type="account", subject_id=account_id))
        withheld = {
            "points_values": PointsEntry.objects.filter(creator_user_id=account_id),
            "qualification_values": QualificationReceipt.objects.filter(creator_user_id=account_id),
            "daily_counts": DailyAwardCount.objects.filter(creator_user_id=account_id),
            "audit_events": audit,
        }
        record_reply(
            EXPORT_DELIVERED,
            {"request_id": request_id, "account_id": account_id, "service": SERVICE, "data": data,
             "withheld": [name for name, rows in withheld.items() if rows.exists()], "truncated": truncated},
            account_id=account_id, correlation_id=request_id,
        )
        return True
