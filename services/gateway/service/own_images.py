"""The person's own images and profile photo (P2-E17 shared image pipeline; D-10, DEC-P2-28).

Two thin, checked surfaces:

* `/me/image-assets` (Content): an upload intent with a scoped, create-only upload URL and the exact headers it is
  signed for, the asset's state, Content's check of the stored object after the upload, and deletion;
* `/me/profile-photo` (Identity): read, submit a ready `avatar_profile` image for review, or remove the photo.
* `/profile-photos/{id}` (Identity): a short signed link to someone's approved photo, by the id comments carry
  (D-10 owner choice A). Identity checks on every ask that the photo is still approved and its account active.

The Gateway forwards only the person's access token: Content and Identity derive the account from the live session
and decide everything else (purpose flags, owning-domain authority, ownership, revision binding). Every answer is
shape-checked here, and only coded refusals pass through. Responses are never cached.
"""
import json
import re
from datetime import datetime
from urllib.error import HTTPError
from uuid import UUID

from django.http import HttpResponse, HttpResponseNotAllowed, JsonResponse
from django.views.decorators.cache import never_cache

from .accounts import _bearer
from .creator_onboarding import authenticated_actor
from .internal_client import signed_internal_request
from .responses import error_response as _error

ROLES = {"viewer", "creator"}
PURPOSES = {"event_image", "ad_creative", "avatar_profile", "business_image"}
TYPES = {"image/jpeg", "image/png", "image/webp"}
ASSET_STATES = {"quarantined", "processing", "ready", "rejected", "deleted"}
PHOTO_STATES = {"pending", "approved", "rejected"}
SHA256 = re.compile(r"[0-9a-f]{64}")
KEY = re.compile(r"[A-Za-z0-9_-]{16,128}")
CODE = re.compile(r"[a-z][a-z0-9_]{0,63}")
REFUSALS = {400, 401, 404, 409}
MAX_BODY = 4096
MAX_ANSWER = 16384


def _uuid(value):
    try:
        return isinstance(value, str) and str(UUID(value)) == value
    except ValueError:
        return False


def _stamp(value):
    try:
        return isinstance(value, str) and len(value) <= 64 and datetime.fromisoformat(value).tzinfo is not None
    except ValueError:
        return False


def valid_handoff(body, size, content_type):
    headers = body.get("upload_headers")
    return (set(body) == {"asset_id", "upload_url", "expires_at", "upload_headers"} and _uuid(body["asset_id"])
            and isinstance(body["upload_url"], str) and body["upload_url"].startswith("https://")
            and len(body["upload_url"]) <= 4096 and _stamp(body["expires_at"])
            and headers == {"Content-Type": content_type, "Content-Length": str(size), "If-None-Match": "*"})


def valid_asset(body, asset_id=None):
    state = body.get("state")
    expected = {"id", "state", "purpose", "subject_id"} | (
        {"derivative_id"} if state == "ready" else {"reason_code"} if state == "rejected" else set())
    return (set(body) == expected and _uuid(body["id"]) and (asset_id is None or body["id"] == asset_id)
            and state in ASSET_STATES and body["purpose"] in PURPOSES and _uuid(body["subject_id"])
            and (state != "ready" or _uuid(body["derivative_id"]))
            and (state != "rejected" or isinstance(body["reason_code"], str) and CODE.fullmatch(body["reason_code"])))


def _photo_view(view, states):
    if view is None:
        return True
    expected = {"id", "state", "derivative_id", "submitted_at"} | ({"reason_code"} if "reason_code" in view else set())
    return (isinstance(view, dict) and set(view) == expected and _uuid(view["id"]) and view["state"] in states
            and _uuid(view["derivative_id"]) and _stamp(view["submitted_at"])
            and ("reason_code" not in view or view["state"] == "rejected" and isinstance(view["reason_code"], str)
                 and CODE.fullmatch(view["reason_code"])))


def valid_photo_state(body):
    return (set(body) == {"photo", "review"} and _photo_view(body["photo"], {"approved"})
            and _photo_view(body["review"], {"pending", "rejected"}))


def _call(service, path, payload, success, valid):
    """One signed call. `success` statuses carry a body checked by `valid` (204 carries none)."""
    try:
        with signed_internal_request(service, path, method="POST", timeout=10,
                                     payload=json.dumps(payload, separators=(",", ":")).encode()) as response:
            status, raw = response.status, response.read(MAX_ANSWER + 1)
        if status in success and len(raw) <= MAX_ANSWER:
            if status == 204:
                if not raw:
                    result = HttpResponse(status=204)
                    result["Cache-Control"] = "no-store"
                    return result
            else:
                body = json.loads(raw)
                if isinstance(body, dict) and valid(body):
                    return JsonResponse(body, status=status)
    except HTTPError as error:
        with error:
            try:
                raw = error.read(513)
                body = json.loads(raw) if len(raw) <= 512 else None
            except (OSError, ValueError):
                body = None
            if (error.code in REFUSALS and isinstance(body, dict) and set(body) == {"detail", "code"}
                    and isinstance(body["code"], str) and CODE.fullmatch(body["code"])
                    and isinstance(body["detail"], str) and len(body["detail"]) <= 200):
                return JsonResponse(body, status=error.code)
            if error.code in REFUSALS and isinstance(body, dict) and set(body) == {"detail"}:
                return _error({400: "Invalid request", 401: "Invalid session", 404: "Not found",
                               409: "Conflict"}[error.code], error.code)
    except (OSError, ValueError, TypeError, AttributeError, KeyError, RuntimeError):
        pass
    return _error("Images temporarily unavailable", 503)


def _person(request):
    """The live session's token, for a viewer or creator; a JsonResponse refusal otherwise."""
    principal = authenticated_actor(request, require_verified_email=False)
    if isinstance(principal, JsonResponse):
        return principal
    if principal[1] not in ROLES:
        return _error("Forbidden", 403)
    token = _bearer(request)
    return token if token is not None else _error("Unauthorized", 401)


def _json_body(request, fields):
    if request.GET or len(request.body) > MAX_BODY:
        raise ValueError
    data = json.loads(request.body)
    if not isinstance(data, dict) or set(data) != fields:
        raise ValueError
    return data


def _key(request):
    key = request.headers.get("Idempotency-Key", "")
    if not KEY.fullmatch(key):
        raise ValueError
    return key


@never_cache
def image_assets(request):
    """POST /api/v1/me/image-assets with an Idempotency-Key: an upload intent (DOC-205 P2AssetIntent)."""
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    token = _person(request)
    if isinstance(token, JsonResponse):
        return token
    try:
        data = _json_body(request, {"purpose", "subject_id", "content_type", "size_bytes", "sha256"})
        if (data["purpose"] not in PURPOSES or not _uuid(data["subject_id"]) or data["content_type"] not in TYPES
                or type(data["size_bytes"]) is not int or data["size_bytes"] < 1
                or not isinstance(data["sha256"], str) or not SHA256.fullmatch(data["sha256"])):
            raise ValueError
        key = _key(request)
    except (ValueError, TypeError):
        return _error("Invalid image request", 400)
    return _call("content", "/internal/images/intent", {**data, "access_token": token, "idempotency_key": key},
                 {202}, lambda body: valid_handoff(body, data["size_bytes"], data["content_type"]))


@never_cache
def image_asset(request, asset_id):
    """GET or DELETE /api/v1/me/image-assets/{id} (DELETE needs an Idempotency-Key)."""
    if request.method not in ("GET", "DELETE"):
        return HttpResponseNotAllowed(["GET", "DELETE"])
    token = _person(request)
    if isinstance(token, JsonResponse):
        return token
    target = str(asset_id)
    try:
        if request.GET or request.body:
            raise ValueError
        key = _key(request) if request.method == "DELETE" else None
    except ValueError:
        return _error("Invalid image request", 400)
    if request.method == "DELETE":
        return _call("content", "/internal/images/delete",
                     {"access_token": token, "asset_id": target, "idempotency_key": key}, {204}, lambda body: False)
    return _call("content", "/internal/images/detail", {"access_token": token, "asset_id": target}, {200},
                 lambda body: valid_asset(body, target))


@never_cache
def image_asset_complete(request, asset_id):
    """POST /api/v1/me/image-assets/{id}/complete: ask Content to check the stored object. A client's own upload
    response is never completion (design step 2); this is idempotent and answers the asset's state."""
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    token = _person(request)
    if isinstance(token, JsonResponse):
        return token
    if request.GET or request.body:
        return _error("Invalid image request", 400)
    target = str(asset_id)
    return _call("content", "/internal/images/complete", {"access_token": token, "asset_id": target}, {200, 202},
                 lambda body: valid_asset(body, target))


@never_cache
def profile_photo(request):
    """GET, PUT {asset_id} or DELETE /api/v1/me/profile-photo: the person's own photo and the one awaiting review."""
    if request.method not in ("GET", "PUT", "DELETE"):
        return HttpResponseNotAllowed(["GET", "PUT", "DELETE"])
    token = _person(request)
    if isinstance(token, JsonResponse):
        return token
    try:
        if request.method == "PUT":
            data = _json_body(request, {"asset_id"})
            if not _uuid(data["asset_id"]):
                raise ValueError
            payload = {"operation": "submit", "asset_id": data["asset_id"]}
        else:
            if request.GET or request.body:
                raise ValueError
            payload = {"operation": "get" if request.method == "GET" else "remove"}
    except (ValueError, TypeError):
        return _error("Invalid profile photo request", 400)
    return _call("identity", "/internal/auth/profile-photo", {**payload, "access_token": token},
                 {201} if request.method == "PUT" else {200}, valid_photo_state)


LINK_SIZES = {"small", "medium"}


def valid_link(body):
    return (set(body) == {"url", "expires_in"} and isinstance(body["url"], str) and body["url"].startswith("https://")
            and len(body["url"]) <= 4096 and type(body["expires_in"]) is int and 0 < body["expires_in"] <= 3600)


@never_cache
def profile_photo_link(request, photo_id):
    """GET /api/v1/profile-photos/{id}?size=small|medium: where to fetch an approved photo, for a short while."""
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
    token = _person(request)
    if isinstance(token, JsonResponse):
        return token
    size = request.GET.get("size", "small")
    if request.body or set(request.GET) - {"size"} or len(request.GET.getlist("size")) > 1 or size not in LINK_SIZES:
        return _error("Invalid profile photo request", 400)
    return _call("identity", "/internal/auth/profile-photo",
                 {"operation": "link", "derivative_id": str(photo_id), "variant": size, "access_token": token},
                 {200}, valid_link)
