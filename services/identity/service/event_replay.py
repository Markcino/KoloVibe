"""Identity-owned authorization and audit coordination for version-2 event replay."""

import hashlib
import json
import re
import uuid
from datetime import datetime

from django.db import DatabaseError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .accounts import _body, _error, _session_for_access
from .models import Account, EventReplayRecord, LoginSession
from .security_audit import record
from . import event_replay_evidence, step_up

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
PRODUCERS = {
    "engagement": {
        "consumer": "identity",
        "route": "kolovibe.identity.domain_event.v1",
        "types": frozenset({
            "kolovibe.engagement.comment.created.v1",
            "kolovibe.engagement.comment.removed.v1",
            "kolovibe.engagement.follow.created.v1",
        }),
    },
    "finance": {
        "consumer": "events",
        "route": "kolovibe.events.domain_event.v1",
        "types": frozenset({
            "kolovibe.finance.payment.succeeded.v1",
            "kolovibe.finance.payment.failed.v1",
        }),
    },
}


def action_digest(command):
    """Bind the one-use Identity step-up to every replay locator and the audited reason."""
    canonical = json.dumps(
        {"operation": "event_replay", "command": command},
        sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False,
    )
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def validate_command(command):
    if not isinstance(command, dict) or set(command) != FIELDS:
        raise ValueError
    producer = command["producer"]
    config = PRODUCERS.get(producer)
    if (
        config is None
        or command["record_version"] != 2 or type(command["record_version"]) is not int
        or command["consumer"] != config["consumer"]
        or command["route"] != config["route"]
        or command["event_type"] not in config["types"]
        or type(command["event_version"]) is not int or command["event_version"] != 1
        or not isinstance(command["envelope_digest"], str) or not HEX.fullmatch(command["envelope_digest"])
        or not isinstance(command["reason_code"], str) or not REASON.fullmatch(command["reason_code"])
        or not isinstance(command["change_ticket"], str) or not TICKET.fullmatch(command["change_ticket"])
    ):
        raise ValueError
    event_id = str(uuid.UUID(command["event_id"]))
    if event_id != command["event_id"]:
        raise ValueError
    _validate_dead_letter_record(command["dead_letter_record"], command, config)
    return event_id


def _validate_dead_letter_record(record, command, config):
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
        or record["service"] != config["consumer"] or record["route"] != config["route"]
        or record["event_id"] != command["event_id"] or record["event_type"] != command["event_type"]
        or record["producer"] != command["producer"]
        or type(record["event_version"]) is not int or record["event_version"] != command["event_version"]
        or record["envelope_digest"] != command["envelope_digest"]
        or type(record["attempts"]) is not int or not 1 <= record["attempts"] <= 10
        or record["failure_class"] not in {"terminal", "transient-exhausted"}
        or (record["failure_class"] == "transient-exhausted" and record["attempts"] != 10)
        or not isinstance(record["error_type"], str) or not ERROR_TYPE.fullmatch(record["error_type"])
        or parsed_timestamp.tzinfo is None or parsed_timestamp.utcoffset() is None
    ):
        raise ValueError


@require_POST
def start(request):
    """Consume the replay-specific proof and durably audit intent before contacting a producer."""
    if getattr(request, "service_caller", None) != "gateway":
        return _error("Forbidden", 403)
    try:
        data = _body(request, {"access_token", "step_up_token", "command", "action_digest"})
        if set(data) != {"access_token", "step_up_token", "command", "action_digest"}:
            raise ValueError
        token, raw, command, supplied_digest = (
            data["access_token"], data["step_up_token"], data["command"], data["action_digest"]
        )
        event_id = validate_command(command)
        if (
            not isinstance(token, str) or not token or len(token) > 2048
            or not isinstance(raw, str) or not 32 <= len(raw) <= 128
            or not isinstance(supplied_digest, str) or not HEX.fullmatch(supplied_digest)
            or supplied_digest != action_digest(command)
        ):
            raise ValueError
    except (KeyError, ValueError, TypeError, AttributeError, UnicodeError):
        return _error("Invalid replay request", 400)

    purpose = f"{command['producer']}.event_replay"
    with transaction.atomic():
        if command["consumer"] == "identity":
            try:
                evidence = event_replay_evidence.lookup(command["dead_letter_record"])
            except (DatabaseError, OSError, RuntimeError):
                return _error("Replay evidence unavailable", 503)
            if evidence is None:
                return _error("Replay evidence missing", 409)
        session = _session_for_access(token)
        if session is None:
            return _error("Invalid session", 401)
        locked_session = LoginSession.objects.select_for_update().filter(
            pk=session.pk, revoked_at__isnull=True, expires_at__gt=timezone.now(),
        ).first()
        if locked_session is None:
            return _error("Invalid session", 401)
        account = Account.objects.select_for_update().filter(
            pk=locked_session.account_id, is_active=True,
        ).first()
        if (account is None or account.role != Account.Role.ADMINISTRATOR
                or locked_session.authenticated_role != Account.Role.ADMINISTRATOR
                or locked_session.mfa_verified_at is None):
            return _error("Administrator MFA required", 403)
        if not step_up._consume(
            locked_session, raw, purpose, command["producer"], uuid.UUID(event_id), supplied_digest,
        ):
            record("account.step_up_rejected", account.id)
            record("account.event_replay_refused", account.id)
            return _error("Step-up required", 403)
        record("account.step_up_consumed", account.id)
        replay = EventReplayRecord.objects.create(
            actor=account,
            producer=command["producer"],
            consumer=command["consumer"],
            route=command["route"],
            event_id=event_id,
            event_type=command["event_type"],
            record_version=command["record_version"],
            event_version=command["event_version"],
            envelope_digest=command["envelope_digest"],
            reason_code=command["reason_code"],
            change_ticket=command["change_ticket"],
            action_digest=supplied_digest,
        )
        record("account.event_replay_started", account.id)
    return JsonResponse({
        "replay_id": str(replay.id),
        "account_id": str(account.id),
        "purpose": purpose,
        "resource_id": event_id,
        "action_digest": supplied_digest,
    }, status=201)


@require_POST
def complete(request):
    """Finalize the immutable Identity replay audit after the owning producer responds."""
    if getattr(request, "service_caller", None) != "gateway":
        return _error("Forbidden", 403)
    try:
        data = _body(request, {"replay_id", "result", "event_type"})
        if set(data) != {"replay_id", "result", "event_type"}:
            raise ValueError
        replay_id = uuid.UUID(data["replay_id"])
        result = data["result"]
        event_type = data["event_type"]
        if (
            result not in {EventReplayRecord.Result.QUEUED, EventReplayRecord.Result.REFUSED,
                           EventReplayRecord.Result.UNAVAILABLE}
            or not isinstance(event_type, str)
            or (event_type and not 1 <= len(event_type) <= 100)
        ):
            raise ValueError
    except (KeyError, ValueError, TypeError, AttributeError, UnicodeError):
        return _error("Invalid replay result", 400)

    with transaction.atomic():
        replay = EventReplayRecord.objects.select_for_update().select_related("actor").filter(
            pk=replay_id,
        ).first()
        if replay is None:
            return _error("Replay record unavailable", 409)
        if result == EventReplayRecord.Result.QUEUED and event_type != replay.event_type:
            return _error("Replay result mismatch", 409)
        if result != EventReplayRecord.Result.QUEUED and event_type:
            return _error("Replay result mismatch", 400)
        if replay.result != EventReplayRecord.Result.PENDING:
            if replay.result == result:
                return JsonResponse({"status": "recorded"})
            return _error("Replay result mismatch", 409)
        replay.result = result
        replay.completed_at = timezone.now()
        replay.save(update_fields=["result", "completed_at"])
        record(
            "account.event_replay_completed" if result == EventReplayRecord.Result.QUEUED
            else "account.event_replay_refused",
            replay.actor_id,
        )
    return JsonResponse({"status": "recorded"})
