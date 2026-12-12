"""D-10 profile photo review for moderators (owner choice, 12 December 2026).

The Gateway only authenticates the reviewer, shapes the request and checks every answer. Moderation decides who may
review (an administrator, or a moderator with the `photos` queue grant) and records each decision; Identity owns the
photos. Answers never carry the photo owner's account: a reviewer sees a photo id, its state, when it was submitted
and, while it is pending, a preview link that expires within minutes.
"""
import json
import re
from urllib.error import HTTPError
from uuid import UUID

from django.http import HttpResponseNotAllowed, JsonResponse
from django.views.decorators.cache import never_cache

from .creator_onboarding import authenticated_actor
from .internal_client import signed_internal_request
from .responses import error_response as _error

PAGE = 20
ACTIONS = {"approve", "reject"}
REASONS = {"spam", "harassment", "copyright", "harmful", "other"}
CODE = re.compile(r"[a-z][a-z0-9_]{0,79}")
KEY = re.compile(r"[A-Za-z0-9_-]{16,128}")
# Refusals Moderation explains with a code; any other refusal body is reduced to its detail or made unavailable.
CODES = {403: {"assignment_required"}, 409: {"idempotency_conflict", "decision_in_progress", "photo_changed"}}
MAX_PREVIEW_SECONDS = 300


def _uuid(value):
    return isinstance(value, str) and str(UUID(value)) == value


def _summary(item):
    from datetime import datetime

    return (isinstance(item, dict) and _uuid(item.get("id")) and isinstance(item.get("submitted_at"), str)
            and datetime.fromisoformat(item["submitted_at"]).tzinfo is not None)


def valid_queue(result):
    try:
        items = result["items"]
        if set(result) != {"items", "next_cursor"} or not isinstance(items, list) or len(items) > PAGE:
            return False
        if not all(_summary(item) and set(item) == {"id", "state", "submitted_at"} and item["state"] == "pending"
                   for item in items):
            return False
        return result["next_cursor"] is None or bool(items) and items[-1]["id"] == result["next_cursor"]
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def valid_context(result, target):
    try:
        if (set(result) != {"id", "state", "submitted_at", "preview_url", "expires_in"} or not _summary(result)
                or result["id"] != target or not isinstance(result["state"], str)):
            return False
        url, seconds = result["preview_url"], result["expires_in"]
        if url is None:
            return seconds is None
        return (result["state"] == "pending" and isinstance(url, str) and url.startswith("https://")
                and len(url) <= 4096 and type(seconds) is int and 1 <= seconds <= MAX_PREVIEW_SECONDS)
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def valid_decision(result, target, action):
    try:
        return (set(result) == {"id", "photo_id", "action", "status"} and _uuid(result["id"])
                and result["photo_id"] == target and result["action"] == action and result["status"] == "applied")
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def _refusal(error):
    try:
        raw = error.read(513)
        body = json.loads(raw) if len(raw) <= 512 else None
    except (OSError, ValueError, TypeError):
        return None
    if not isinstance(body, dict) or not isinstance(body.get("detail"), str):
        return None
    if set(body) == {"detail", "code"} and body["code"] in CODES.get(error.code, set()):
        return JsonResponse(body, status=error.code)
    if set(body) == {"detail"} and error.code in (400, 403, 404):
        return _error(body["detail"], error.code)
    return None


def _forward(operation, actor, role, data, valid):
    try:
        with signed_internal_request(
            "moderation", f"/internal/moderation/{operation}", method="POST", timeout=12,
            payload=json.dumps({"actor_id": actor, "role": role, "data": data, "mfa_verified": True},
                               ensure_ascii=False).encode(),
        ) as response:
            raw = response.read(65537)
            if response.status == 200 and len(raw) <= 65536:
                result = json.loads(raw)
                if isinstance(result, dict) and valid(result):
                    return JsonResponse(result)
    except HTTPError as error:
        with error:
            refused = _refusal(error)
            if refused is not None:
                return refused
    except (OSError, ValueError, TypeError, AttributeError, KeyError, RuntimeError):
        pass
    return _error("Moderation temporarily unavailable", 503)


def _reviewer(request):
    principal = authenticated_actor(request, require_verified_email=False)
    if isinstance(principal, JsonResponse):
        return principal
    actor, role = principal
    if role not in {"moderator", "administrator"}:
        return _error("Reviewer role required", 403)
    from .standing import identity_context

    context = identity_context(request)
    if isinstance(context, JsonResponse):
        return context
    if context["account_id"] != actor or context["mfa_verified"] is not True or context["email_verified"] is not True:
        return _error("MFA-verified reviewer session required", 403)
    return actor, role


@never_cache
def photo_queue(request):
    """GET /api/v1/moderation/photos?cursor=: pending profile photos, oldest id order, 20 a page."""
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
    reviewer = _reviewer(request)
    if isinstance(reviewer, JsonResponse):
        return reviewer
    try:
        if request.body or set(request.GET) - {"cursor"} or len(request.GET.getlist("cursor")) > 1:
            raise ValueError
        cursor = request.GET.get("cursor")
        data = {"cursor": str(UUID(cursor)) if cursor is not None else None}
    except ValueError:
        return _error("Invalid moderation request", 400)
    return _forward("photo_queue", *reviewer, data, valid_queue)


@never_cache
def photo_context(request, photo_id):
    """GET /api/v1/moderation/photos/{photo_id}: one photo with a short-lived preview while it is pending."""
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
    reviewer = _reviewer(request)
    if isinstance(reviewer, JsonResponse):
        return reviewer
    if request.body or request.GET:
        return _error("Invalid moderation request", 400)
    target = str(photo_id)
    return _forward("photo_context", *reviewer, {"target_id": target}, lambda result: valid_context(result, target))


@never_cache
def photo_decision(request, photo_id):
    """POST /api/v1/moderation/photos/{photo_id}/decisions with an Idempotency-Key: approve, or reject with a reason."""
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    reviewer = _reviewer(request)
    if isinstance(reviewer, JsonResponse):
        return reviewer
    try:
        if request.GET or len(request.body) > 4096:
            raise ValueError
        data = json.loads(request.body)
        key = request.headers.get("Idempotency-Key", "")
        if (not isinstance(data, dict) or set(data) != {"action", "reason_code", "policy_version"}
                or data["action"] not in ACTIONS or not isinstance(data["policy_version"], str)
                or not CODE.fullmatch(data["policy_version"])
                or (data["action"] == "approve") != (data["reason_code"] is None)
                or data["reason_code"] is not None and data["reason_code"] not in REASONS
                or not KEY.fullmatch(key)):
            raise ValueError
    except (ValueError, TypeError):
        return _error("Invalid moderation request", 400)
    target = str(photo_id)
    data.update(target_id=target, key=key)
    return _forward("photo_decision", *reviewer, data, lambda result: valid_decision(result, target, data["action"]))
