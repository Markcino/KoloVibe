"""Finance's signed, service-owned privacy participation.

The monetary ledger and all append-only financial evidence are never changed here. A privacy request only reports
their existence under stable retained category names. No provider reference, destination or secret is exported.
"""
import uuid

from django.db import transaction
from django.db.models import Q

from .events import (
    ERASURE_CONFIRMED, ERASURE_REQUESTED, EXPORT_DELIVERED, EXPORT_REQUESTED, SERVICE,
    accept_once, record_reply,
)
from .models import (
    AllocationLine, Payment, PaymentProviderOutcome, PaymentProviderSubmission,
    PaymentWebhookReceipt, PointsSnapshotRow, SharingPolicyVersion,
)

EXPORT_ROW_LIMIT = 5000


def _request(payload, expected_service=SERVICE):
    if not isinstance(payload, dict) or set(payload) != {"request_id", "account_id", "service"} \
            or payload["service"] != expected_service:
        raise ValueError("Invalid Finance privacy request")
    for field in ("request_id", "account_id"):
        try:
            if str(uuid.UUID(payload[field])) != payload[field]:
                raise ValueError
        except (KeyError, TypeError, ValueError, AttributeError):
            raise ValueError("Invalid Finance privacy request") from None
    return payload["request_id"], payload["account_id"]


def _retained(account_id):
    checks = {
        "payment_ledger_evidence": Payment.objects.filter(Q(buyer_id=account_id) | Q(organizer_id=account_id)),
        "allocation_records": AllocationLine.objects.filter(account_id=account_id),
        "points_snapshot_weights": PointsSnapshotRow.objects.filter(account_id=account_id),
        "policy_authorship": SharingPolicyVersion.objects.filter(Q(author_id=account_id) | Q(approver_id=account_id)),
        "provider_submissions": PaymentProviderSubmission.objects.filter(
            payment__in=Payment.objects.filter(Q(buyer_id=account_id) | Q(organizer_id=account_id))),
        "provider_evidence": PaymentProviderOutcome.objects.filter(
            payment__in=Payment.objects.filter(Q(buyer_id=account_id) | Q(organizer_id=account_id))),
        "provider_webhook_receipts": PaymentWebhookReceipt.objects.filter(
            payment__in=Payment.objects.filter(Q(buyer_id=account_id) | Q(organizer_id=account_id))),
    }
    return [name for name, queryset in checks.items() if queryset.exists()]


def erase(event_id, payload):
    """Record an honest retained-only confirmation. Finance ledgers are never modified."""
    request_id, account_id = _request(payload)
    with transaction.atomic():
        if not accept_once(event_id, ERASURE_REQUESTED):
            return False
        record_reply(
            ERASURE_CONFIRMED,
            {"request_id": request_id, "account_id": account_id, "service": SERVICE,
             "counts": {}, "retained": _retained(account_id)},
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
    """Deliver a bounded owner-only subset; provider and accounting internals are named as withheld."""
    request_id, account_id = _request(payload)
    payments = Payment.objects.filter(Q(buyer_id=account_id) | Q(organizer_id=account_id))
    with transaction.atomic():
        if not accept_once(event_id, EXPORT_REQUESTED):
            return False
        categories = {
            "payments": (payments, (
                "id", "order_id", "event_id", "currency", "state",
            )),
            "allocation_lines": (AllocationLine.objects.filter(account_id=account_id), (
                "run_id", "run__currency", "rank",
            )),
            "points_snapshot_weights": (PointsSnapshotRow.objects.filter(account_id=account_id), (
                "snapshot_id",
            )),
        }
        # AllocationLine has no currency column: obtain that value through its immutable run.
        data = {}
        truncated = []
        for name, (queryset, fields) in categories.items():
            rows, cut = _rows(queryset, fields)
            data[name] = rows
            if cut:
                truncated.append(name)
        withheld_checks = {
            "monetary_ledger": payments.filter(journal__isnull=False),
            "provider_submissions": PaymentProviderSubmission.objects.filter(payment__in=payments),
            "provider_outcomes": PaymentProviderOutcome.objects.filter(payment__in=payments),
            "provider_webhook_receipts": PaymentWebhookReceipt.objects.filter(payment__in=payments),
            "payment_amounts": payments,
            "allocation_values": AllocationLine.objects.filter(account_id=account_id),
            "points_snapshot_values": PointsSnapshotRow.objects.filter(account_id=account_id),
            "policy_authorship": SharingPolicyVersion.objects.filter(
                Q(author_id=account_id) | Q(approver_id=account_id)),
        }
        record_reply(
            EXPORT_DELIVERED,
            {"request_id": request_id, "account_id": account_id, "service": SERVICE, "data": data,
             "withheld": [name for name, rows in withheld_checks.items() if rows.exists()],
             "truncated": truncated},
            account_id=account_id, correlation_id=request_id,
        )
        return True
