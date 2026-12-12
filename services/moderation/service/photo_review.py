"""D-10 profile photo review in the existing moderation workflow (owner choice, 12 December 2026).

Identity owns profile photos and is the only place their state changes; Moderation owns the review queue, the
reviewer's authority, the decision record and its audit, and reaches Identity through one signed door
(`/internal/moderation/profile-photos`). This is the comment-moderation pattern: every decision is recorded before
Identity applies it, so a lost answer is replayed with the same decision id and applied once.

A moderator needs an active `photos` grant to the whole queue (target: the nil UUID); administrators always may.
Reviewers never learn whose photo it is: Identity returns only the photo id, its state and a short signed preview.
"""
import json
import re
from urllib.error import HTTPError
from uuid import UUID, uuid5

from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone

from .internal_client import signed_internal_request
from .models import ModeratorAssignment, ProfilePhotoDecision
from .security_audit import record as audit_record

QUEUE = UUID(int=0)
ACTIONS = {"approve", "reject"}
REASONS = {"spam", "harassment", "copyright", "harmful", "other"}
CODE = re.compile(r"[a-z][a-z0-9_]{0,79}")


class IdentityUnavailable(Exception):
    pass


def _error(status, code, detail="Photo review request refused"):
    return JsonResponse({"detail": detail, "code": code}, status=status)


def identity(body):
    """One call to Identity. Returns (status, data) for 200, 404 and 409; anything else is unavailable."""
    try:
        with signed_internal_request("identity", "/internal/moderation/profile-photos", method="POST", timeout=3,
                                     payload=json.dumps(body, separators=(",", ":")).encode()) as response:
            raw, status = response.read(16385), response.status
    except HTTPError as error:
        if error.code not in (404, 409):
            raise IdentityUnavailable from None
        return error.code, None
    except Exception:  # transport, TLS or configuration failure closes  # noqa: BLE001
        raise IdentityUnavailable from None
    try:
        if status != 200 or len(raw) > 16384:
            raise ValueError
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError
        return status, data
    except ValueError:
        raise IdentityUnavailable from None


def allowed(actor, role):
    return role == "administrator" or ModeratorAssignment.objects.filter(
        moderator_id=actor, queue_scope="photos", target_id=QUEUE, active=True).exists()


def _denied(actor):
    with transaction.atomic():
        audit_record("moderation.assignment_denied", actor, "account", actor)
    return _error(403, "assignment_required", "Assigned queue required")


def queue(actor, role, data):
    if not allowed(actor, role):
        return _denied(actor)
    cursor = data["cursor"]
    if cursor is not None:
        cursor = str(UUID(cursor))
    status, body = identity({"operation": "list", "cursor": cursor})
    if status != 200 or not isinstance(body.get("items"), list):
        raise IdentityUnavailable
    return JsonResponse({"items": body["items"], "next_cursor": body.get("next_cursor")})


def context(actor, role, data):
    photo_id = UUID(data["target_id"])
    if not allowed(actor, role):
        return _denied(actor)
    status, body = identity({"operation": "read", "photo_id": str(photo_id)})
    if status == 404:
        return _error(404, "not_found", "Photo not found")
    if status != 200:
        raise IdentityUnavailable
    with transaction.atomic():
        audit_record("moderation.reviewer_read", actor, "profile_photo", photo_id)
    return JsonResponse(body)


def _apply(decision, actor):
    if decision.status != "pending":
        return decision
    status, body = identity({"operation": "apply", "photo_id": str(decision.photo_id),
                             "decision_id": str(decision.id), "action": decision.action,
                             "reason_code": decision.reason_code})
    applied = status == 200 and body.get("applied") is True
    if status == 200 and not applied:
        raise IdentityUnavailable
    with transaction.atomic():
        decision = ProfilePhotoDecision.objects.select_for_update().get(pk=decision.pk)
        if decision.status == "pending":
            decision.status, decision.finished_at = ("applied" if applied else "conflict"), timezone.now()
            decision.save(update_fields=["status", "finished_at"])
            audit_record("moderation.decision_applied" if applied else "moderation.decision_conflicted", actor,
                         "moderation_action", decision.id)
    return decision


def decide(actor, role, data):
    photo_id, action, policy = UUID(data["target_id"]), data["action"], data["policy_version"]
    reason = data["reason_code"]
    if (action not in ACTIONS or not isinstance(policy, str) or not CODE.fullmatch(policy)
            or (action == "approve") != (reason is None) or (reason is not None and reason not in REASONS)
            or not isinstance(data["key"], str) or not 8 <= len(data["key"]) <= 128):
        raise ValueError("Invalid decision")
    decision_id = uuid5(actor, "photo-decision:" + data["key"])
    with transaction.atomic():
        if not allowed(actor, role):
            return _denied(actor)
        decision = ProfilePhotoDecision.objects.select_for_update().filter(pk=decision_id).first()
        if decision is not None:
            if (decision.photo_id, decision.action, decision.reason_code, decision.policy_version) != (
                    photo_id, action, reason, policy):
                return _error(409, "idempotency_conflict")
        else:
            if ProfilePhotoDecision.objects.filter(photo_id=photo_id, status="pending").exists():
                return _error(409, "decision_in_progress", "Another decision on this photo is in progress")
            try:
                with transaction.atomic():
                    decision = ProfilePhotoDecision.objects.create(
                        id=decision_id, photo_id=photo_id, reviewer_id=actor, action=action, reason_code=reason,
                        policy_version=policy)
            except IntegrityError:  # a concurrent decision on the same photo won the race
                return _error(409, "decision_in_progress", "Another decision on this photo is in progress")
            audit_record("moderation.decision_recorded", actor, "moderation_action", decision.id)
    decision = _apply(decision, actor)
    if decision.status != "applied":
        return _error(409, "photo_changed", "Photo changed before the decision was applied")
    return JsonResponse({"id": str(decision.id), "photo_id": str(decision.photo_id), "action": decision.action,
                         "status": decision.status})
