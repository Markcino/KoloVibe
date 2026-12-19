"""Replay signed Engagement facts from the producer-owned outbox, never from a dead-letter payload."""

import hashlib
import json
import os
import re
import uuid
from datetime import datetime

from django.conf import settings
from django.db import connection, transaction
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from . import event_signing
from .models import Comment, CreatorFollow

SERVICE = "engagement"
CONSUMER = "identity"
ROUTE = "kolovibe.identity.domain_event.v1"
TYPES = frozenset({
    "kolovibe.engagement.comment.created.v1",
    "kolovibe.engagement.comment.removed.v1",
    "kolovibe.engagement.follow.created.v1",
})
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
DOMAIN_FIELDS = event_signing.ENVELOPE_FIELDS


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
        or command["event_type"] not in TYPES or type(command["event_version"]) is not int
        or command["event_version"] != 1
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


def _load_envelope(event_id, event_type, event_version, envelope_digest):
    with connection.cursor() as cursor:
        if connection.vendor == "postgresql":
            cursor.execute(
                "SELECT event_type, payload FROM event_outbox WHERE id = %s FOR UPDATE",
                [event_id],
            )
        else:
            cursor.execute(
                "SELECT event_type, payload FROM event_outbox WHERE id = %s",
                [event_id],
            )
        row = cursor.fetchone()
    if row is None:
        return None
    stored_type, envelope = row
    if isinstance(envelope, str):
        envelope = json.loads(envelope)
    if (
        stored_type != event_type or not isinstance(envelope, dict) or set(envelope) != DOMAIN_FIELDS
        or type(envelope.get("schema_version")) is not int or envelope["schema_version"] != event_version
        or envelope.get("event_id") != event_id or envelope.get("producer") != SERVICE
        or envelope.get("type") != event_type or not isinstance(envelope.get("data"), dict)
        or envelope.get("payload_hash") != event_signing.body_digest(envelope["data"])
        or event_signing.body_digest(envelope) != envelope_digest
    ):
        return None
    return envelope


def _revalidate_domain_state(envelope):
    """Recheck the producer's present comment/follow state before re-emitting a stale delivery."""
    data = envelope["data"]
    event_type = envelope["type"]
    if event_type == "kolovibe.engagement.follow.created.v1":
        if set(data) != {"follower_id", "creator_id"}:
            return False
        return (
            envelope["aggregate_id"] == data.get("creator_id")
            and CreatorFollow.objects.select_for_update().filter(
                account_id=data.get("follower_id"), creator_id=data.get("creator_id"),
            ).exists()
        )
    if event_type == "kolovibe.engagement.comment.created.v1":
        if set(data) != {"comment_id", "video_id", "parent_id"}:
            return False
        item = Comment.objects.select_for_update().filter(pk=data.get("comment_id")).first()
        return bool(
            item is not None and envelope["aggregate_id"] == str(item.id)
            and envelope["aggregate_version"] == item.version
            and data.get("video_id") == str(item.video_id)
            and data.get("parent_id") == (str(item.parent_id) if item.parent_id else None)
            and item.state == Comment.State.PUBLISHED and not item.platform_hidden
        )
    if event_type == "kolovibe.engagement.comment.removed.v1":
        if set(data) != {"comment_id", "video_id", "reason_code"}:
            return False
        item = Comment.objects.select_for_update().filter(pk=data.get("comment_id")).first()
        return bool(
            item is not None and envelope["aggregate_id"] == str(item.id)
            and envelope["aggregate_version"] == item.version
            and data.get("video_id") == str(item.video_id)
            and item.state == Comment.State.REMOVED
        )
    return False


def _publish(envelope):
    from .events import _destination
    from .celery_app import app

    task, queue, options = _destination(envelope["type"])
    app.send_task(
        task,
        args=event_signing.domain_wire_args(envelope, audience=CONSUMER),
        queue=queue,
        task_id=envelope["event_id"],
        delivery_mode=2,
        **options,
    )


@require_POST
def replay(request):
    if getattr(request, "service_caller", None) != "gateway":
        return JsonResponse({"detail": "Forbidden"}, status=403)
    local_enabled = (
        getattr(settings, "ENVIRONMENT", None) == "local"
        and os.environ.get("KOLOVIBE_LOCAL_EVENT_REPLAY_ENABLED") == "1"
    )
    staging_enabled = (
        getattr(settings, "ENVIRONMENT", None) in ("staging", "production")
        and "event_replay" in getattr(settings, "STAGING_CAPABILITIES", ())
    )
    if not (local_enabled or staging_enabled):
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
                "account_id": actor_id, "purpose": "engagement.event_replay",
                "resource_id": event_id, "action_digest": expected_digest,
            }
        ):
            raise ValueError
    except (KeyError, ValueError, TypeError, AttributeError, UnicodeError):
        return JsonResponse({"detail": "Invalid replay request"}, status=400)

    try:
        with transaction.atomic():
            envelope = _load_envelope(
                event_id, command["event_type"], command["event_version"], command["envelope_digest"],
            )
            if envelope is None or not _revalidate_domain_state(envelope):
                return JsonResponse({"detail": "Authoritative event unavailable"}, status=409)
            _publish(envelope)
            with connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE event_outbox SET published_at = COALESCE(published_at, now()), attempts = attempts + 1 "
                    "WHERE id = %s",
                    [event_id],
                )
    except (OSError, RuntimeError, ValueError, TypeError):
        return JsonResponse({"detail": "Replay unavailable"}, status=503)
    return JsonResponse({
        "status": "queued", "replay_id": replay_id, "producer": SERVICE,
        "consumer": CONSUMER, "route": ROUTE, "event_id": event_id,
        "event_type": command["event_type"], "event_version": 1,
        "envelope_digest": command["envelope_digest"],
    }, status=202)
