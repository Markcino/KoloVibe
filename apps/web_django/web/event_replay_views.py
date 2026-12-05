"""MFA administrator console form for version-2 producer-owned event replay."""

import hashlib
import json
import re
import uuid
from datetime import datetime

from django.shortcuts import render
from django.views.decorators.debug import sensitive_post_parameters

from . import views

HEX = re.compile(r"[0-9a-f]{64}")
REASON = re.compile(r"[a-z][a-z0-9_.-]{1,63}")
TICKET = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,127}")
ERROR_TYPE = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")
DEAD_LETTER_FIELDS = {
    "record_version", "service", "route", "event_id", "event_type", "producer", "event_version",
    "envelope_digest", "attempts", "failure_class", "error_type", "dead_lettered_at",
}
PRODUCERS = {
    "engagement": {
        "consumer": "identity", "route": "kolovibe.identity.domain_event.v1",
        "types": {
            "kolovibe.engagement.comment.created.v1",
            "kolovibe.engagement.comment.removed.v1",
            "kolovibe.engagement.follow.created.v1",
        },
    },
    "finance": {
        "consumer": "events", "route": "kolovibe.events.domain_event.v1",
        "types": {
            "kolovibe.finance.payment.succeeded.v1",
            "kolovibe.finance.payment.failed.v1",
        },
    },
}


def _dead_letter_record(raw):
    if not isinstance(raw, str) or not 1 <= len(raw) <= 2048:
        raise ValueError
    record = json.loads(raw)
    if not isinstance(record, dict) or set(record) != DEAD_LETTER_FIELDS:
        raise ValueError
    config = PRODUCERS.get(record["producer"])
    event_id = str(uuid.UUID(record["event_id"]))
    timestamp = record["dead_lettered_at"]
    try:
        parsed_timestamp = datetime.fromisoformat(
            timestamp[:-1] + "+00:00" if isinstance(timestamp, str) and timestamp.endswith("Z") else timestamp
        )
    except (TypeError, ValueError):
        raise ValueError from None
    if (
        config is None or record["record_version"] != 2 or type(record["record_version"]) is not int
        or record["service"] != config["consumer"] or record["route"] != config["route"]
        or event_id != record["event_id"] or record["event_type"] not in config["types"]
        or type(record["event_version"]) is not int or record["event_version"] != 1
        or not isinstance(record["envelope_digest"], str) or not HEX.fullmatch(record["envelope_digest"])
        or type(record["attempts"]) is not int or not 1 <= record["attempts"] <= 10
        or record["failure_class"] not in {"terminal", "transient-exhausted"}
        or (record["failure_class"] == "transient-exhausted" and record["attempts"] != 10)
        or not isinstance(record["error_type"], str) or not ERROR_TYPE.fullmatch(record["error_type"])
        or parsed_timestamp.tzinfo is None or parsed_timestamp.utcoffset() is None
    ):
        raise ValueError
    return record, config, event_id


def _action_digest(command):
    canonical = json.dumps(
        {"operation": "event_replay", "command": command},
        sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False,
    )
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def _context(request, **extra):
    return {
        "account": request.admin_account,
        "role": "administrator",
        "session_ends": request.session.get("session_ends_at"),
        "producers": tuple(PRODUCERS),
        **extra,
    }


def _render(request, *, status=200, **extra):
    return render(request, "event_replay.html", _context(request, **extra), status=status)


@views.privileged
@sensitive_post_parameters("current_password")
def event_replay(request):
    if request.admin_account["roles"] != ["administrator"]:
        return views.error_page(request, status=403)
    if request.method == "GET":
        return _render(request)
    if request.method != "POST":
        from django.http import HttpResponseNotAllowed
        return HttpResponseNotAllowed(["GET", "POST"])
    try:
        fields = {"dead_letter_record", "reason_code", "change_ticket", "current_password"}
        if not fields <= set(request.POST) <= fields | {"csrfmiddlewaretoken"}:
            raise ValueError
        record, config, event_id = _dead_letter_record(request.POST["dead_letter_record"])
        producer = record["producer"]
        event_type = record["event_type"]
        event_version = record["event_version"]
        envelope_digest = record["envelope_digest"]
        reason = request.POST["reason_code"]
        ticket = request.POST["change_ticket"]
        password = request.POST["current_password"]
        if (
            not REASON.fullmatch(reason) or not TICKET.fullmatch(ticket)
            or not 1 <= len(password) <= 128
        ):
            raise ValueError
    except (KeyError, ValueError, TypeError, AttributeError, UnicodeError):
        return _render(
            request, status=400,
            error="Enter complete version-2 dead-letter metadata, a reason code, and a change ticket.",
        )

    command = {
        "record_version": record["record_version"],
        "producer": producer,
        "consumer": config["consumer"],
        "route": record["route"],
        "event_id": event_id,
        "event_type": event_type,
        "event_version": event_version,
        "envelope_digest": envelope_digest,
        "dead_letter_record": record,
        "reason_code": reason,
        "change_ticket": ticket,
    }
    digest = _action_digest(command)
    status, proof = views._api(
        "/me/step-up", method="POST", token=request.gateway_token,
        data={
            "current_password": password,
            "purpose": f"{producer}.event_replay",
            "resource_id": event_id,
            "action_digest": digest,
        },
    )
    if (
        status != 200 or not isinstance(proof, dict)
        or not isinstance(proof.get("step_up_token"), str)
        or not 32 <= len(proof["step_up_token"]) <= 128
    ):
        return _render(request, status=status if status in (400, 403, 429) else 503,
                       error="Fresh password confirmation could not be verified.")

    status, answer = views._api(
        "/admin/event-replay", method="POST", token=request.gateway_token, data=command,
        step_up_token=proof["step_up_token"],
    )
    if status != 202:
        return views._gateway_error(request, status)
    if not isinstance(answer, dict):
        return _render(request, status=503, error="Replay result could not be verified.")
    if answer != {
        "status": "queued", "replay_id": answer.get("replay_id"), "producer": producer,
        "consumer": config["consumer"], "route": config["route"], "event_id": event_id,
        "event_type": event_type, "event_version": event_version, "envelope_digest": envelope_digest,
    }:
        return _render(request, status=503, error="Replay result could not be verified.")
    try:
        answer["replay_id"] = str(uuid.UUID(answer["replay_id"]))
    except (ValueError, TypeError, AttributeError):
        return _render(request, status=503, error="Replay result could not be verified.")
    return _render(request, success={
        "producer": producer, "event_id": event_id, "event_type": event_type,
        "envelope_digest": envelope_digest,
    })
