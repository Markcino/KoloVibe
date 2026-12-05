"""Replay Finance payment facts from the authoritative ledger-owned outbox, never from a DLQ payload."""

import hashlib
import json
import os
import re
import uuid
from datetime import datetime

from django.conf import settings
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import event_signing, fact_publisher, payments
from .models import Payment, PaymentFact

SERVICE = "finance"
CONSUMER = "events"
ROUTE = fact_publisher.TASK
HEX = re.compile(r"[0-9a-f]{64}")
REASON = re.compile(r"[a-z][a-z0-9_.-]{1,63}")
TICKET = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,127}")
FIELDS = {
    "record_version", "producer", "consumer", "route", "event_id", "event_type",
    "event_version", "envelope_digest", "dead_letter_record", "reason_code", "change_ticket",
}
DEAD_LETTER_FIELDS = {
    "record_version", "service", "route", "event_id", "event_type", "producer", "event_version",
    "envelope_digest", "attempts", "failure_class", "error_type", "dead_lettered_at",
}
ERROR_TYPE = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")


def action_digest(command):
    canonical = json.dumps(
        {"operation": "event_replay", "command": command},
        sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False,
    )
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def _validate_command(command):
    if not isinstance(command, dict) or set(command) != FIELDS:
        raise ValueError
    event_id = str(uuid.UUID(command["event_id"]))
    if (
        event_id != command["event_id"] or command["record_version"] != 2
        or type(command["record_version"]) is not int or command["producer"] != SERVICE
        or command["consumer"] != CONSUMER or command["route"] != ROUTE
        or command["event_type"] not in fact_publisher.TYPES
        or type(command["event_version"]) is not int or command["event_version"] != 1
        or not isinstance(command["envelope_digest"], str) or not HEX.fullmatch(command["envelope_digest"])
        or not isinstance(command["reason_code"], str) or not REASON.fullmatch(command["reason_code"])
        or not isinstance(command["change_ticket"], str) or not TICKET.fullmatch(command["change_ticket"])
    ):
        raise ValueError
    _validate_dead_letter_record(command["dead_letter_record"], command)
    return event_id


def _validate_dead_letter_record(record, command):
    if not isinstance(record, dict) or set(record) != DEAD_LETTER_FIELDS:
        raise ValueError
    timestamp = record["dead_lettered_at"]
    try:
        parsed_timestamp = datetime.fromisoformat(
            timestamp[:-1] + "+00:00" if isinstance(timestamp, str) and timestamp.endswith("Z") else timestamp
        )
    except (TypeError, ValueError):
        raise ValueError from None
    if (
        record["record_version"] != 2 or type(record["record_version"]) is not int
        or record["service"] != CONSUMER or record["route"] != ROUTE
        or record["event_id"] != command["event_id"] or record["event_type"] != command["event_type"]
        or record["producer"] != SERVICE
        or type(record["event_version"]) is not int or record["event_version"] != command["event_version"]
        or record["envelope_digest"] != command["envelope_digest"]
        or type(record["attempts"]) is not int or not 1 <= record["attempts"] <= 10
        or record["failure_class"] not in {"terminal", "transient-exhausted"}
        or (record["failure_class"] == "transient-exhausted" and record["attempts"] != 10)
        or not isinstance(record["error_type"], str) or not ERROR_TYPE.fullmatch(record["error_type"])
        or parsed_timestamp.tzinfo is None or parsed_timestamp.utcoffset() is None
    ):
        raise ValueError


def _authoritative_fact(command, event_id):
    fact = PaymentFact.objects.select_for_update().filter(pk=event_id).first()
    if fact is None or fact.type != command["event_type"]:
        return None
    payment = Payment.objects.select_for_update().filter(pk=fact.payment_id).first()
    if payment is None:
        return None
    if fact.aggregate_version != payment.version:
        return None
    if fact.type == fact_publisher.SUCCEEDED:
        if payment.state != Payment.State.SUCCEEDED or payment.journal_id is None:
            return None
        expected = {
            "order_id": str(payment.order_id),
            "payment_id": str(payment.id),
            "journal_id": str(payment.journal_id),
            "money": payments.view(payment)["money"],
        }
    elif fact.type == fact_publisher.FAILED:
        if payment.state != Payment.State.FAILED or payment.journal_id is not None:
            return None
        expected = {
            "order_id": str(payment.order_id),
            "payment_id": str(payment.id),
            "reason_code": payment.failure_code,
        }
    else:
        return None
    if fact.data != expected:
        return None
    try:
        envelope = fact_publisher.envelope(fact)
    except (ValueError, TypeError, fact_publisher.UnpublishableFact, payments.policy.PolicyUnavailable):
        return None
    if (
        envelope["event_id"] != event_id or envelope["producer"] != SERVICE
        or envelope["type"] != command["event_type"]
        or envelope["schema_version"] != command["event_version"]
        or event_signing.body_digest(envelope) != command["envelope_digest"]
    ):
        return None
    return fact, envelope


@require_POST
def replay(request):
    if getattr(request, "service_caller", None) != "gateway":
        return JsonResponse({"detail": "Forbidden"}, status=403)
    if (
        getattr(settings, "ENVIRONMENT", None) != "local"
        or os.environ.get("KOLOVIBE_LOCAL_EVENT_REPLAY_ENABLED") != "1"
    ):
        return JsonResponse({"detail": "Replay unavailable"}, status=403)
    try:
        if len(request.body) > 4096:
            raise ValueError
        data = json.loads(request.body)
        if not isinstance(data, dict) or set(data) != {
            "replay_id", "actor_id", "role", "mfa_verified", "step_up", "command", "action_digest",
        }:
            raise ValueError
        replay_id = str(uuid.UUID(data["replay_id"]))
        actor_id = str(uuid.UUID(data["actor_id"]))
        command = data["command"]
        event_id = _validate_command(command)
        expected_digest = action_digest(command)
        proof = data["step_up"]
        if (
            data["role"] != "administrator" or data["mfa_verified"] is not True
            or data["action_digest"] != expected_digest
            or not isinstance(proof, dict) or set(proof) != {"account_id", "purpose", "resource_id", "action_digest"}
            or proof != {
                "account_id": actor_id, "purpose": "finance.event_replay",
                "resource_id": event_id, "action_digest": expected_digest,
            }
        ):
            raise ValueError
    except (KeyError, ValueError, TypeError, AttributeError, UnicodeError):
        return JsonResponse({"detail": "Invalid replay request"}, status=400)

    try:
        with transaction.atomic():
            authoritative = _authoritative_fact(command, event_id)
            if authoritative is None:
                return JsonResponse({"detail": "Authoritative event unavailable"}, status=409)
            fact, envelope = authoritative
            fact_publisher.publish_fact(_broker_app(), fact)
            if fact.published_at is None:
                PaymentFact.objects.filter(pk=fact.pk, published_at__isnull=True).update(
                    published_at=timezone.now(),
                )
    except (OSError, RuntimeError, ValueError, TypeError, fact_publisher.UnpublishableFact):
        return JsonResponse({"detail": "Replay unavailable"}, status=503)
    return JsonResponse({
        "status": "queued", "replay_id": replay_id, "producer": SERVICE,
        "consumer": CONSUMER, "route": ROUTE, "event_id": event_id,
        "event_type": envelope["type"], "event_version": envelope["schema_version"],
        "envelope_digest": command["envelope_digest"],
    }, status=202)


def _broker_app():
    from .broker import build_app

    return build_app()
