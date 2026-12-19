"""D-10 profile photos: submit, read and remove one's own photo (DEC-P2-28; DEC-P2-27 O7 Identity authority).

The Gateway forwards the person's access token; Identity derives the account from the live session and never takes an
account id from the request. A photo is a ready Content image (`avatar_profile`) bound to the account's current
`avatar_revision`. Identity asks Content, over the signed client, whether that exact image may be attached, and bumps
the revision on every submit and removal, so an image made before it can never be attached afterwards.

A submitted photo is pending and private until a moderator approves it (profile_photo_review.py). Removal takes
effect at once, for the pending and the approved photo alike.

Other people see an approved photo by its derivative id (owner choice A, 13 December 2026): comments carry the id, and
the app asks for a short signed link each time it shows the photo (`link`). Identity checks again, on every ask, that
the photo is still the account's approved one and that the account is active and not being deleted; anything else is
the same 404, so the answer never says whether an id once existed.
"""
import json
import logging
import uuid
from urllib.error import HTTPError, URLError

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .accounts import _body, _error, _locked_account, _session_for_access
from .avatar_authority import decision
from .internal_client import signed_internal_request
from .models import ProfilePhoto
from .profile_photo_review import ContentUnavailable as ReadUnavailable, preview
from .security_audit import record

logger = logging.getLogger(__name__)
PURPOSE = "avatar_profile"
OPERATIONS = {"get": {"access_token", "operation"}, "submit": {"access_token", "operation", "asset_id"},
              "remove": {"access_token", "operation"},
              "link": {"access_token", "operation", "derivative_id", "variant"}}
# The renditions an approved photo is shown at: small for a comment row, medium for a profile header.
LINK_VARIANTS = {"small", "medium"}


class ContentUnavailable(Exception):
    pass


def _view(photo):
    if photo is None:
        return None
    body = {"id": str(photo.id), "state": photo.state, "derivative_id": str(photo.derivative_id),
            "submitted_at": photo.submitted_at.isoformat()}
    if photo.reason_code:
        body["reason_code"] = photo.reason_code
    return body


def state(account):
    """The person's own view: the approved photo, and the newest one waiting for review or last rejected."""
    approved = ProfilePhoto.objects.filter(account=account, state=ProfilePhoto.State.APPROVED).first()
    review = ProfilePhoto.objects.filter(account=account, state__in=(
        ProfilePhoto.State.PENDING, ProfilePhoto.State.REJECTED)).order_by("-submitted_at").first()
    if review is not None and approved is not None and review.submitted_at < approved.submitted_at:
        review = None
    return {"photo": _view(approved), "review": _view(review)}


def attachable(asset_id, account):
    """Content's binding for this image at the account's current revision, None when not attachable."""
    payload = json.dumps({"purpose": PURPOSE, "asset_id": str(asset_id), "subject_id": str(account.id),
                          "subject_revision": account.avatar_revision}, separators=(",", ":")).encode()
    try:
        with signed_internal_request("content", "/internal/image-attachments", method="POST", payload=payload,
                                     timeout=5) as peer:
            raw = peer.read(1025)
            status = peer.status
    except HTTPError as error:
        if error.code == 404:
            return None
        raise ContentUnavailable from None
    except (URLError, TimeoutError, OSError, ValueError, KeyError, RuntimeError):
        raise ContentUnavailable from None
    try:
        if status != 200 or len(raw) > 1024:
            raise ValueError
        data = json.loads(raw)
        if (not isinstance(data, dict) or set(data) != {"asset_id", "derivative_id", "author_id", "subject_revision"}
                or uuid.UUID(data["asset_id"]) != asset_id or uuid.UUID(data["author_id"]) != account.id
                or data["subject_revision"] != account.avatar_revision):
            raise ValueError
        return uuid.UUID(data["derivative_id"])
    except (ValueError, TypeError, KeyError, AttributeError):
        raise ContentUnavailable from None


def approved_id(account):
    """The derivative id other people may ask for, or None: only an active account outside a deletion has one."""
    if not account.is_active or account.privacy_deactivation_request_id is not None:
        return None
    photo = ProfilePhoto.objects.filter(account=account, state=ProfilePhoto.State.APPROVED).first()
    return str(photo.derivative_id) if photo else None


def link(derivative_id, variant):
    photo = ProfilePhoto.objects.select_related("account").filter(
        derivative_id=derivative_id, state=ProfilePhoto.State.APPROVED, account__is_active=True,
        account__privacy_deactivation_request_id__isnull=True).first()
    if photo is None:
        return JsonResponse({"detail": "Photo not found", "code": "not_found"}, status=404)
    image = preview(photo, variant)
    if image is None:
        return JsonResponse({"detail": "Photo not found", "code": "not_found"}, status=404)
    return JsonResponse(image)


def _bump(account):
    account.avatar_revision += 1
    account.save(update_fields=["avatar_revision"])


def submit(account, asset_id):
    allowed, _ = decision(account.id, account.id)
    if not allowed:
        return _error("Profile photos need a verified, active account", 403)
    derivative_id = attachable(asset_id, account)
    if derivative_id is None:
        return JsonResponse({"detail": "That image is not ready to use", "code": "image_not_ready"}, status=409)
    if ProfilePhoto.objects.filter(asset_id=asset_id).exists():
        return JsonResponse({"detail": "That image was already used", "code": "image_used"}, status=409)
    now = timezone.now()
    ProfilePhoto.objects.filter(account=account, state=ProfilePhoto.State.PENDING).update(
        state=ProfilePhoto.State.WITHDRAWN, decided_at=now)
    ProfilePhoto.objects.create(account=account, asset_id=asset_id, derivative_id=derivative_id,
                                subject_revision=account.avatar_revision, submitted_at=now)
    _bump(account)
    record("account.profile_photo_submitted", account.id)
    return JsonResponse(state(account), status=201)


def remove(account):
    changed = ProfilePhoto.objects.filter(account=account, state__in=(
        ProfilePhoto.State.PENDING, ProfilePhoto.State.APPROVED)).update(
        state=ProfilePhoto.State.REMOVED, decided_at=timezone.now())
    if changed:
        _bump(account)
        record("account.profile_photo_removed", account.id)
    return JsonResponse(state(account))


@never_cache
@require_POST
def manage(request):
    if getattr(request, "service_caller", None) != "gateway":
        return _error("Forbidden", 403)
    try:
        data = _body(request, set().union(*OPERATIONS.values()))
        operation = data.get("operation")
        if operation not in OPERATIONS or set(data) != OPERATIONS[operation] or not isinstance(
                data["access_token"], str):
            raise ValueError("Invalid request")
        asset_id = uuid.UUID(data["asset_id"]) if operation == "submit" else None
        derivative_id = uuid.UUID(data["derivative_id"]) if operation == "link" else None
        if operation == "link" and data["variant"] not in LINK_VARIANTS:
            raise ValueError("Invalid request")
    except (KeyError, TypeError, ValueError, AttributeError):
        return _error("Invalid request", 400)
    session = _session_for_access(data["access_token"])
    if session is None:
        return _error("Invalid session", 401)
    if operation == "get":
        return JsonResponse(state(session.account))
    if operation == "link":
        try:
            return link(derivative_id, data["variant"])
        except ReadUnavailable:
            logger.warning("Profile photo read unavailable")
            return JsonResponse({"detail": "Profile photos are temporarily unavailable", "code": "unavailable"},
                                status=503)
    try:
        with transaction.atomic():
            account = _locked_account(session)
            if account is None:
                return _error("Invalid session", 401)
            return submit(account, asset_id) if operation == "submit" else remove(account)
    except ContentUnavailable:
        logger.warning("Profile photo attachment check unavailable")
        return JsonResponse({"detail": "Profile photos are temporarily unavailable", "code": "unavailable"},
                            status=503)
