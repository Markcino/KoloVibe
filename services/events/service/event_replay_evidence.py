"""Consumer-owned proof that a supported v2 dead-letter record was durably published."""

import hashlib
import json
import re
import uuid
from datetime import datetime, timedelta, timezone as datetime_timezone

from django.db import DatabaseError, connection, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_POST

SERVICE = "events"
RETENTION = timedelta(days=14)
MAX_BODY = 4096
HEX = re.compile(r"[0-9a-f]{64}")
EVENT_TYPE = re.compile(r"[a-z][a-z0-9_.]{0,99}")
TYPE_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")
FIELDS = {
    "record_version", "service", "route", "event_id", "event_type", "producer", "event_version",
    "envelope_digest", "attempts", "failure_class", "error_type", "dead_lettered_at",
}
SUPPORTED = {
    "finance": {
        "route": "kolovibe.events.domain_event.v1",
        "types": frozenset({
            "kolovibe.finance.payment.succeeded.v1",
            "kolovibe.finance.payment.failed.v1",
        }),
    },
}


def digest(record):
    canonical = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def validate(record):
    """Validate the replay locator and return its canonical record digest."""
    if not isinstance(record, dict) or set(record) != FIELDS:
        raise ValueError
    event_id = str(uuid.UUID(record["event_id"]))
    config = SUPPORTED.get(record["producer"])
    raw_timestamp = record["dead_lettered_at"]
    try:
        timestamp = datetime.fromisoformat(
            raw_timestamp[:-1] + "+00:00"
            if isinstance(raw_timestamp, str) and raw_timestamp.endswith("Z") else raw_timestamp
        )
    except (TypeError, ValueError):
        raise ValueError from None
    if (
        record["record_version"] != 2 or type(record["record_version"]) is not int
        or record["service"] != SERVICE or event_id != record["event_id"]
        or config is None or record["route"] != config["route"]
        or record["event_type"] not in config["types"] or not EVENT_TYPE.fullmatch(record["event_type"])
        or type(record["event_version"]) is not int or record["event_version"] != 1
        or not isinstance(record["envelope_digest"], str) or not HEX.fullmatch(record["envelope_digest"])
        or type(record["attempts"]) is not int or not 1 <= record["attempts"] <= 10
        or record["failure_class"] not in {"terminal", "transient-exhausted"}
        or (record["failure_class"] == "transient-exhausted" and record["attempts"] != 10)
        or not isinstance(record["error_type"], str) or not TYPE_NAME.fullmatch(record["error_type"])
        or not isinstance(raw_timestamp, str) or timestamp.tzinfo is None or timestamp.utcoffset() is None
    ):
        raise ValueError
    return digest(record)


def _age_is_eligible(record, *, now=None):
    dead_lettered_at = datetime.fromisoformat(
        record["dead_lettered_at"].replace("Z", "+00:00")
    ).astimezone(datetime_timezone.utc)
    current = (now or timezone.now()).astimezone(datetime_timezone.utc)
    return current - RETENTION <= dead_lettered_at <= current + timedelta(minutes=5)


def confirm(record):
    """Record the exact locator, but only after mandatory publisher confirmation returned."""
    record_digest = validate(record)
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO event_dead_letter_evidence "
            "(record_digest,consumer,route,event_id,event_type,producer,event_version,envelope_digest,dead_lettered_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (record_digest) DO NOTHING",
            [
                record_digest, record["service"], record["route"], record["event_id"], record["event_type"],
                record["producer"], record["event_version"], record["envelope_digest"],
                record["dead_lettered_at"],
            ],
        )
        cursor.execute(
            "DELETE FROM event_dead_letter_evidence WHERE confirmed_at < %s",
            [(timezone.now() - RETENTION).replace(tzinfo=None)],
        )
    return record_digest


def lookup(record, *, now=None):
    """Return the durable receipt when this consumer confirmed the matching broker publication."""
    record_digest = validate(record)
    if not _age_is_eligible(record, now=now):
        return None
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT record_digest, confirmed_at FROM event_dead_letter_evidence "
            "WHERE record_digest = %s AND consumer = %s AND route = %s "
            "AND event_id = %s AND event_type = %s AND producer = %s AND event_version = %s "
            "AND envelope_digest = %s AND dead_lettered_at = %s",
            [
                record_digest, record["service"], record["route"], record["event_id"], record["event_type"],
                record["producer"], record["event_version"], record["envelope_digest"],
                record["dead_lettered_at"],
            ],
        )
        row = cursor.fetchone()
        if row is None:
            return None
        confirmed_at = row[1]
        if isinstance(confirmed_at, str):
            confirmed_at = datetime.fromisoformat(confirmed_at.replace("Z", "+00:00"))
        if timezone.is_naive(confirmed_at):
            confirmed_at = confirmed_at.replace(tzinfo=datetime_timezone.utc)
        return {
            "consumer": SERVICE,
            "record_digest": row[0],
            "reference": "event_dead_letter_evidence:" + row[0],
            "confirmed_at": confirmed_at.astimezone(datetime_timezone.utc).isoformat(),
        }


@require_POST
def evidence(request):
    """Gateway-only authenticated lookup; the consumer is the authority, not the request body."""
    if getattr(request, "service_caller", None) != "gateway":
        return JsonResponse({"detail": "Forbidden"}, status=403)
    try:
        if len(request.body) > MAX_BODY:
            raise ValueError
        data = json.loads(request.body)
        if not isinstance(data, dict) or set(data) != {"dead_letter_record"}:
            raise ValueError
        receipt = lookup(data["dead_letter_record"])
    except (ValueError, TypeError, KeyError, AttributeError, UnicodeError):
        return JsonResponse({"detail": "Invalid dead-letter evidence"}, status=400)
    except (DatabaseError, OSError, RuntimeError):
        return JsonResponse({"detail": "Dead-letter evidence unavailable"}, status=503)
    if receipt is None:
        return JsonResponse({"detail": "Dead-letter evidence not found"}, status=409)
    return JsonResponse({
        "status": "confirmed", **receipt,
    })
