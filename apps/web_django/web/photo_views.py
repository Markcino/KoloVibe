"""D-10 profile photo review in the console (DEC-P2-28; owner choice of 12 December 2026).

Two pages over the Gateway's photo review routes, in the same shape as comment moderation:

* the queue of new photos (`GET /moderation/photos`), which carries only a photo id and when it was submitted;
* one photo (`GET /moderation/photos/{id}`) with its short-lived preview and the decision form
  (`POST /moderation/photos/{id}/decisions`: approve, or reject with a reason code).

The console never decides who may review: the Gateway checks the role, MFA and verified email, and Moderation
checks the photos queue grant. Every answer is shape-checked here before it is shown, and every decision is a
signed, single-use intent with its own idempotency key. Reviewers never learn whose photo it is.

Two values are configuration with no default, and the pages fail closed until they are set:

* `KOLOVIBE_PHOTO_POLICY_VERSION`, the profile photo policy a decision cites (decisions are refused without it);
* `KOLOVIBE_IMAGE_PREVIEW_ORIGIN`, the one https origin signed previews come from. Only that page's
  Content-Security-Policy allows images from it, and a preview from any other origin is not shown.
"""

import re
import secrets
from datetime import datetime
from urllib.parse import urlencode, urlsplit

from django.conf import settings
from django.core import signing
from django.http import HttpResponseNotAllowed
from django.urls import reverse
from django.utils.crypto import salted_hmac
from django.views.decorators.http import require_GET

from . import policy_versions, views
from .api_contracts import valid_id

STATES = {"pending", "approved", "rejected", "withdrawn", "replaced", "removed"}
ACTIONS = {"approve": "Approve the photo", "reject": "Reject the photo"}
# The reasons a photo may be rejected for (the same reasons people report comments for).
REASON_CODES = ["spam", "harassment", "copyright", "harmful", "other"]
KEY = re.compile(r"[A-Za-z0-9_-]{16,128}")
MAX_PREVIEW_SECONDS = 300


def policy_state():
    """`unset`, `misconfigured` or `configured` (web.policy_versions, the rule the stack validator also applies)."""
    return policy_versions.state(getattr(settings, "PHOTO_POLICY_VERSION", ""))


def policy_version():
    """The configured policy version, or None while it is unset or malformed (decisions then fail closed)."""
    value = getattr(settings, "PHOTO_POLICY_VERSION", "")
    return value if policy_versions.state(value) == policy_versions.CONFIGURED else None


def preview_origin():
    """The one approved https origin for signed previews, or None (previews are then not shown)."""
    value = getattr(settings, "IMAGE_PREVIEW_ORIGIN", "")
    if not isinstance(value, str) or not value:
        return None
    parts = urlsplit(value)
    if (parts.scheme != "https" or not parts.hostname or parts.path not in ("",) or parts.query or parts.fragment
            or parts.username is not None or parts.password is not None or value != f"https://{parts.netloc}"
            or not re.fullmatch(r"[a-z0-9.-]+(:[0-9]{1,5})?", parts.netloc)):
        return None
    return value


def _stamp(value):
    try:
        return isinstance(value, str) and len(value) <= 64 and datetime.fromisoformat(value).tzinfo is not None
    except ValueError:
        return False


def _summary(item):
    return _stamp(item.get("submitted_at")) and isinstance(item.get("id"), str) and valid_id(item["id"])


def valid_queue(page, cursor):
    try:
        items = page["items"]
        if set(page) != {"items", "next_cursor"} or not isinstance(items, list) or len(items) > 20:
            return False
        if not all(isinstance(item, dict) and set(item) == {"id", "state", "submitted_at"} and _summary(item)
                   and item["state"] == "pending" for item in items):
            return False
        following = page["next_cursor"]
        return following is None or bool(items) and items[-1]["id"] == following and following != cursor
    except (KeyError, TypeError, AttributeError):
        return False


def valid_photo(photo, photo_id):
    try:
        if (set(photo) != {"id", "state", "submitted_at", "preview_url", "expires_in"} or not _summary(photo)
                or photo["id"] != str(photo_id) or photo["state"] not in STATES):
            return False
        url, seconds = photo["preview_url"], photo["expires_in"]
        if url is None:
            return seconds is None
        return (photo["state"] == "pending" and isinstance(url, str) and url.startswith("https://")
                and len(url) <= 4096 and type(seconds) is int and 1 <= seconds <= MAX_PREVIEW_SECONDS)
    except (KeyError, TypeError, AttributeError):
        return False


def valid_decision(result, photo_id, action):
    return (isinstance(result, dict) and set(result) == {"id", "photo_id", "action", "status"}
            and isinstance(result["id"], str) and valid_id(result["id"]) and result["photo_id"] == str(photo_id)
            and result["action"] == action and result["status"] == "applied")


def _intent(request, target):
    return {"kind": "profile_photo", "target": str(target), "actor": request.admin_account["id"],
            "session": salted_hmac("admin-decision-session", request.session.session_key).hexdigest()}


def _sign(request, target):
    return signing.dumps({**_intent(request, target), "key": secrets.token_urlsafe(32)}, salt="admin-photo-decision")


def _verify(request, target):
    """The posted intent's key, checked against this reviewer, session and photo; None when it does not match."""
    try:
        intent = signing.loads(request.POST.get("intent", ""), salt="admin-photo-decision", max_age=900)
        key = intent.pop("key")
        if intent != _intent(request, target) or not isinstance(key, str) or not KEY.fullmatch(key):
            return None
        return key
    except (signing.BadSignature, TypeError, AttributeError, KeyError):
        return None


@views.privileged
@require_GET
def queue(request):
    if set(request.GET) - {"cursor"} or any(len(request.GET.getlist(key)) != 1 for key in request.GET):
        return views.error_page(request, status=400)
    cursor = request.GET.get("cursor")
    if cursor is not None and not valid_id(cursor):
        return views.error_page(request, status=400)
    answer, page = views._api("/moderation/photos" + ("?" + urlencode({"cursor": cursor}) if cursor else ""),
                              token=request.gateway_token)
    if answer != 200:
        return views._gateway_error(request, answer, page)
    if not valid_queue(page, cursor):
        return views.error_page(request)
    return views._render(request, "photo_queue.html", {
        "title": "Profile photos", "items": page["items"], "policy_ready": policy_version() is not None,
        "policy_state": policy_state(),
        "next_query": urlencode({"cursor": page["next_cursor"]}) if page["next_cursor"] else None})


@views.privileged
def photo(request, target_id):
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    if request.GET:
        return views.error_page(request, status=400)
    policy = policy_version()
    if request.method == "POST":
        key = _verify(request, target_id)
        action, reason_code = request.POST.get("action", ""), request.POST.get("reason_code", "")
        if (key is None or policy is None or action not in ACTIONS
                or (action == "reject") != (reason_code in REASON_CODES)
                or action == "approve" and reason_code != ""):
            return views.error_page(request, status=400)
        answer, result = views._api(f"/moderation/photos/{target_id}/decisions", method="POST",
                                    token=request.gateway_token, idempotency_key=key,
                                    data={"action": action, "reason_code": reason_code or None,
                                          "policy_version": policy})
        if answer != 200:
            return views._gateway_error(request, answer, result)
        if not valid_decision(result, target_id, action):
            return views.error_page(request)
        return views._render(request, "comment_result.html", {
            "title": "Decision recorded", "message": ACTIONS[action] + ": recorded and audited.",
            "back": reverse("photo-queue")})
    answer, item = views._api(f"/moderation/photos/{target_id}", token=request.gateway_token)
    if answer != 200:
        return views._gateway_error(request, answer, item)
    if not valid_photo(item, target_id):
        return views.error_page(request)
    origin = preview_origin()
    url = item["preview_url"]
    shown = url if origin is not None and url is not None and url.startswith(origin + "/") else None
    response = views._render(request, "photo_review.html", {
        "title": "Profile photo", "photo": item, "preview": shown, "preview_withheld": url is not None and not shown,
        "actions": ACTIONS, "reason_codes": REASON_CODES, "policy": policy, "policy_state": policy_state(),
        "intent": _sign(request, target_id) if item["state"] == "pending" else None})
    if shown:
        # Read by AdminSecurityMiddleware: this one page may load images from the approved preview origin.
        response.csp_img_origin = origin
    return response
