"""D-10 profile photo review: Moderation's one door into Identity's photo state (owner choice, 12 December 2026).

Moderation owns the queue, the reviewer's authority, the decision record and its audit, as it does for comments.
Identity owns the photo and is the only place its state changes. Moderation reaches this view over the signed client
(`CALLER_PATHS["moderation"]`); reviewers never see whose photo it is, only the photo itself through a short signed
read that Content issues to Identity. Every decision is recorded in Moderation first and applied here once: a replay
with the same decision id answers the same, and a photo that changed meanwhile (withdrawn, removed, decided) is 409.
"""
import json
import logging
import re
import uuid
from urllib.error import HTTPError, URLError

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .accounts import _body, _error
from .internal_client import signed_internal_request
from .models import ProfilePhoto
from .security_audit import record

logger = logging.getLogger(__name__)
PAGE = 20
ACTIONS = {"approve": ProfilePhoto.State.APPROVED, "reject": ProfilePhoto.State.REJECTED}
REASON = re.compile(r"[a-z][a-z0-9_]{0,15}")
FIELDS = {"list": {"operation", "cursor"}, "read": {"operation", "photo_id"},
          "apply": {"operation", "photo_id", "decision_id", "action", "reason_code"}}


class ContentUnavailable(Exception):
    pass


def _summary(photo):
    return {"id": str(photo.id), "state": photo.state, "submitted_at": photo.submitted_at.isoformat()}


def queue(cursor):
    rows = ProfilePhoto.objects.filter(state=ProfilePhoto.State.PENDING)
    if cursor is not None:
        rows = rows.filter(id__gt=uuid.UUID(cursor))
    page = list(rows.order_by("id")[:PAGE + 1])
    items = [_summary(photo) for photo in page[:PAGE]]
    return {"items": items, "next_cursor": items[-1]["id"] if len(page) > PAGE else None}


def preview(photo, variant="medium"):
    """A short signed read of one rendition, issued by Content to Identity: the medium one for a reviewer's view, and
    the one the app asks for when it shows an approved photo (profile_photos.link)."""
    payload = json.dumps({"purpose": "avatar_profile", "asset_id": str(photo.asset_id),
                          "derivative_id": str(photo.derivative_id), "variant": variant},
                         separators=(",", ":")).encode()
    try:
        with signed_internal_request("content", "/internal/image-reads", method="POST", payload=payload,
                                     timeout=5) as peer:
            raw, status = peer.read(4097), peer.status
        data = json.loads(raw)
        if (status != 200 or len(raw) > 4096 or not isinstance(data, dict) or set(data) != {"url", "expires_in"}
                or not isinstance(data["url"], str) or not data["url"].startswith("https://")
                or type(data["expires_in"]) is not int):
            raise ValueError
        return data
    except HTTPError as error:
        if error.code == 404:
            return None
        raise ContentUnavailable from None
    except (URLError, TimeoutError, OSError, ValueError, TypeError, KeyError, RuntimeError):
        raise ContentUnavailable from None


def read(photo_id):
    photo = ProfilePhoto.objects.filter(pk=photo_id).first()
    if photo is None:
        return None
    body = _summary(photo)
    image = preview(photo) if photo.state == ProfilePhoto.State.PENDING else None
    body.update(preview_url=image["url"] if image else None, expires_in=image["expires_in"] if image else None)
    return body


def apply(photo_id, decision_id, action, reason_code):
    with transaction.atomic():
        photo = ProfilePhoto.objects.select_for_update().filter(pk=photo_id).first()
        if photo is None:
            return 404, {"detail": "Photo not found", "code": "not_found"}
        if photo.decision_id == decision_id:
            if photo.state != ACTIONS[action]:
                return 409, {"detail": "Decision replayed with another action", "code": "idempotency_conflict"}
            return 200, {"applied": True, **_summary(photo)}
        if photo.state != ProfilePhoto.State.PENDING:
            return 409, {"detail": "Photo changed before the decision", "code": "photo_changed"}
        now = timezone.now()
        if action == "approve":
            ProfilePhoto.objects.filter(account_id=photo.account_id, state=ProfilePhoto.State.APPROVED).update(
                state=ProfilePhoto.State.REPLACED, decided_at=now)
            photo.reason_code = None
        else:
            photo.reason_code = reason_code
        photo.state, photo.decision_id, photo.decided_at = ACTIONS[action], decision_id, now
        photo.save(update_fields=["state", "decision_id", "decided_at", "reason_code"])
        record("account.profile_photo_approved" if action == "approve" else "account.profile_photo_rejected",
               photo.account_id)
    return 200, {"applied": True, **_summary(photo)}


@never_cache
@require_POST
def review(request):
    if getattr(request, "service_caller", None) != "moderation":
        return _error("Forbidden", 403)
    try:
        data = _body(request, set().union(*FIELDS.values()))
        operation = data.get("operation")
        if operation not in FIELDS or set(data) != FIELDS[operation]:
            raise ValueError("Invalid request")
        if operation == "list":
            if data["cursor"] is not None:
                uuid.UUID(data["cursor"])
            return JsonResponse(queue(data["cursor"]))
        photo_id = uuid.UUID(data["photo_id"])
        if operation == "apply":
            decision_id, action, reason = uuid.UUID(data["decision_id"]), data["action"], data["reason_code"]
            if action not in ACTIONS or (action == "approve") != (reason is None) or (
                    reason is not None and (not isinstance(reason, str) or not REASON.fullmatch(reason))):
                raise ValueError("Invalid decision")
    except (KeyError, TypeError, ValueError, AttributeError):
        return _error("Invalid request", 400)
    if operation == "read":
        try:
            body = read(photo_id)
        except ContentUnavailable:
            logger.warning("Profile photo preview unavailable")
            return JsonResponse({"detail": "Preview temporarily unavailable", "code": "unavailable"}, status=503)
        return JsonResponse(body) if body else _error("Photo not found", 404)
    status, body = apply(photo_id, decision_id, action, reason)
    return JsonResponse(body, status=status)
