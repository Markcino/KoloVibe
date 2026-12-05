"""MFA administrator route coordinating an audited replay through the owning producer."""

import json
import re
import uuid
from datetime import datetime
from urllib.error import HTTPError, URLError

from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from . import accounts
from .admin_reads import principal
from .capabilities import enabled
from .internal_client import signed_internal_request

MAX_BODY = 4096
MAX_RESPONSE = 4096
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
        "consumer": "identity", "route": "kolovibe.identity.domain_event.v1",
        "types": frozenset({
            "kolovibe.engagement.comment.created.v1",
            "kolovibe.engagement.comment.removed.v1",
            "kolovibe.engagement.follow.created.v1",
        }),
    },
    "finance": {
        "consumer": "events", "route": "kolovibe.events.domain_event.v1",
        "evidence_path": "/internal/events/event-replay/evidence",
        "types": frozenset({
            "kolovibe.finance.payment.succeeded.v1",
            "kolovibe.finance.payment.failed.v1",
        }),
    },
}


def action_digest(command):
    canonical = json.dumps(
        {"operation": "event_replay", "command": command},
        sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False,
    )
    import hashlib
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def _validate_command(command):
    if not isinstance(command, dict) or set(command) != FIELDS:
        raise ValueError
    config = PRODUCERS.get(command["producer"])
    event_id = str(uuid.UUID(command["event_id"]))
    if (
        config is None or event_id != command["event_id"]
        or command["record_version"] != 2 or type(command["record_version"]) is not int
        or command["consumer"] != config["consumer"] or command["route"] != config["route"]
        or command["event_type"] not in config["types"]
        or type(command["event_version"]) is not int or command["event_version"] != 1
        or not isinstance(command["envelope_digest"], str) or not HEX.fullmatch(command["envelope_digest"])
        or not isinstance(command["reason_code"], str) or not REASON.fullmatch(command["reason_code"])
        or not isinstance(command["change_ticket"], str) or not TICKET.fullmatch(command["change_ticket"])
    ):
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


def _identity_complete(replay_id, result, event_type=""):
    answer = accounts._invoke(
        "/internal/auth/event-replay/complete",
        {"replay_id": replay_id, "result": result, "event_type": event_type},
        {200},
    )
    return answer.status_code == 200


def _identity_recover(attempt_id, token, step_up_token, action_digest):
    answer = accounts._invoke(
        "/internal/auth/event-replay/recover",
        {
            "attempt_id": attempt_id,
            "access_token": token,
            "step_up_token": step_up_token,
            "action_digest": action_digest,
        },
        {200},
    )
    if answer.status_code != 200:
        return False
    try:
        result = json.loads(answer.content)
        if result == {"status": "not_started"}:
            return True
        replay_id = str(uuid.UUID(result["replay_id"]))
        return result == {"status": "recovered", "replay_id": replay_id}
    except (ValueError, TypeError, KeyError, AttributeError, UnicodeError):
        return False


def _dead_letter_digest(record):
    canonical = json.dumps(
        record, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False,
    )
    import hashlib
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def _consumer_evidence(command):
    """Require the owning consumer to confirm its post-broker durable evidence before step-up is consumed."""
    if command["consumer"] == "identity":
        # Identity owns both replay authorization and the Engagement dead-letter receipt. Its start endpoint
        # verifies that receipt before consuming the one-use step-up, keeping the shared URL surface unchanged.
        return None
    config = PRODUCERS[command["producer"]]
    payload = json.dumps(
        {"dead_letter_record": command["dead_letter_record"]},
        separators=(",", ":"),
    ).encode()
    expected = {
        "status": "confirmed",
        "consumer": command["consumer"],
        "record_digest": _dead_letter_digest(command["dead_letter_record"]),
        "reference": "event_dead_letter_evidence:" + _dead_letter_digest(command["dead_letter_record"]),
        "confirmed_at": None,
    }
    try:
        with signed_internal_request(
            command["consumer"], config["evidence_path"], method="POST", timeout=8,
            payload=payload,
        ) as response:
            raw = response.read(MAX_RESPONSE + 1)
            result = json.loads(raw)
            if (
                response.status != 200 or len(raw) > MAX_RESPONSE
                or not isinstance(result, dict) or set(result) != set(expected)
                or result["status"] != expected["status"]
                or result["consumer"] != expected["consumer"]
                or result["record_digest"] != expected["record_digest"]
                or result["reference"] != expected["reference"]
                or not isinstance(result.get("confirmed_at"), str)
            ):
                raise ValueError
    except HTTPError as failure:
        code = failure.code
        failure.close()
        return _error("Dead-letter evidence missing" if code == 409 else "Replay unavailable",
                      409 if code == 409 else 503)
    except (URLError, OSError, TimeoutError, ValueError, TypeError, KeyError, AttributeError, RuntimeError):
        return _error("Replay unavailable", 503)
    return {
        "consumer": result["consumer"],
        "record_digest": result["record_digest"],
        "reference": result["reference"],
        "confirmed_at": result["confirmed_at"],
    }


def _error(detail, status):
    return JsonResponse({"detail": detail}, status=status)


@never_cache
@require_POST
def replay(request):
    actor = principal(request)
    if isinstance(actor, JsonResponse):
        return actor
    actor_id, role = actor
    if role != "administrator":
        return _error("Administrator required", 403)
    if not enabled("event_replay"):
        return _error("Replay unavailable", 404)
    token = accounts._bearer(request)
    step_up_token = request.headers.get("X-Step-Up-Token", "")
    if token is None or not isinstance(step_up_token, str) or not 32 <= len(step_up_token) <= 128:
        return _error("Step-up required", 403)
    try:
        if len(request.body) > MAX_BODY:
            raise ValueError
        command = json.loads(request.body)
        event_id = _validate_command(command)
        digest = action_digest(command)
    except (ValueError, TypeError, KeyError, AttributeError, UnicodeError):
        return _error("Invalid replay request", 400)

    consumer_evidence = _consumer_evidence(command)
    if isinstance(consumer_evidence, JsonResponse):
        return consumer_evidence

    attempt_id = str(uuid.uuid4())
    purpose = f"{command['producer']}.event_replay"
    started = accounts._invoke(
        "/internal/auth/event-replay/start",
        {
            "access_token": token,
            "step_up_token": step_up_token,
            "command": command,
            "action_digest": digest,
            "attempt_id": attempt_id,
            "consumer_evidence": consumer_evidence,
        },
        {201},
        max_response=MAX_RESPONSE,
    )
    if started.status_code != 201:
        if started.status_code == 503 and not _identity_recover(
            attempt_id, token, step_up_token, digest,
        ):
            return _error("Replay audit unavailable", 503)
        return started
    try:
        attestation = json.loads(started.content)
        if not isinstance(attestation, dict) or set(attestation) != {
            "replay_id", "attempt_id", "account_id", "purpose", "resource_id", "action_digest",
            "evidence_digest", "evidence_reference", "evidence_confirmed_at",
        }:
            raise ValueError
        replay_id = str(uuid.UUID(attestation["replay_id"]))
        evidence_digest = _dead_letter_digest(command["dead_letter_record"])
        evidence_reference = "event_dead_letter_evidence:" + evidence_digest
        confirmed_at = datetime.fromisoformat(attestation["evidence_confirmed_at"].replace("Z", "+00:00"))
        if attestation != {
            "replay_id": replay_id, "attempt_id": attempt_id, "account_id": actor_id, "purpose": purpose,
            "resource_id": event_id, "action_digest": digest, "evidence_digest": evidence_digest,
            "evidence_reference": evidence_reference,
            "evidence_confirmed_at": attestation["evidence_confirmed_at"],
        } or confirmed_at.tzinfo is None:
            raise ValueError
        if consumer_evidence is not None and (
            attestation["evidence_confirmed_at"].replace("Z", "+00:00")
            != consumer_evidence["confirmed_at"].replace("Z", "+00:00")
        ):
            raise ValueError
    except (ValueError, TypeError, KeyError, AttributeError, UnicodeError):
        if not _identity_recover(attempt_id, token, step_up_token, digest):
            return _error("Replay audit unavailable", 503)
        return _error("Identity unavailable", 503)

    producer_request = {
        "replay_id": replay_id,
        "actor_id": actor_id,
        "role": "administrator",
        "mfa_verified": True,
        "step_up": {
            "account_id": actor_id, "purpose": purpose, "resource_id": event_id,
            "action_digest": digest,
        },
        "command": command,
        "action_digest": digest,
    }
    try:
        with signed_internal_request(
            command["producer"], "/internal/event-replay", method="POST", timeout=12,
            payload=json.dumps(producer_request, separators=(",", ":")).encode(),
        ) as response:
            raw = response.read(MAX_RESPONSE + 1)
            result = json.loads(raw)
            expected = {
                "status": "queued", "replay_id": replay_id, "producer": command["producer"],
                "consumer": command["consumer"], "route": command["route"], "event_id": event_id,
                "event_type": command["event_type"], "event_version": 1,
                "envelope_digest": command["envelope_digest"],
            }
            if response.status != 202 or len(raw) > MAX_RESPONSE or result != expected:
                raise ValueError
    except HTTPError as failure:
        code = failure.code
        failure.close()
        outcome = "refused" if code in (400, 403, 404, 409) else "unavailable"
        if not _identity_complete(replay_id, outcome):
            return _error("Replay audit unavailable", 503)
        return _error("Replay refused" if outcome == "refused" else "Replay unavailable",
                      code if outcome == "refused" else 503)
    except (URLError, OSError, TimeoutError, ValueError, TypeError, KeyError, AttributeError, RuntimeError):
        if not _identity_complete(replay_id, "unavailable"):
            return _error("Replay audit unavailable", 503)
        return _error("Replay unavailable", 503)
    if not _identity_complete(replay_id, "queued", command["event_type"]):
        return _error("Replay queued; audit confirmation unavailable", 503)
    return JsonResponse(result, status=202)
