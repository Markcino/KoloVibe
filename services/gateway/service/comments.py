"""FP-CM comment routes. The Gateway authenticates the person, builds the actor from Identity and Creators (never from
the request), checks that the video is published and public through Content, and forwards one operation to
Engagement, which owns comments and decides visibility, ownership and state. Every answer is checked before it leaves.

Anonymous reads are off (CM-D2 (a)): every route needs a signed-in account. A comment report goes to Moderation, which
owns reports, after the Gateway checks the reporter can see the comment and its video is public.
"""
import json

from urllib.error import HTTPError
from uuid import UUID

from django.http import HttpResponse, JsonResponse
from django.utils.dateparse import parse_datetime
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from .accounts import _bearer, _invoke
from .internal_client import signed_internal_request
from .standing import _creator_standing, identity_context
from .videos import read_public_video

MAX_BODY = 8192
MAX_RESPONSE = 256 * 1024
CODES = {"invalid_request", "invalid_text", "invalid_cursor", "invalid_word_list", "idempotency_key_required",
         "idempotency_conflict", "verified_email_required", "posting_restricted", "comments_off",
         "comments_not_configured", "rate_limited", "video_flood_limited", "not_found", "version_conflict",
         "comment_not_editable", "edit_window_closed", "comment_not_pinnable", "comment_not_held",
         "video_owner_changed", "creator_required", "cannot_block_self", "approved_value_fixed", "forbidden"}
STATES = {"published", "held", "removed", "deleted"}
SOURCES = {None, "author", "creator", "platform"}


class Invalid(ValueError):
    pass


def _error(code, status=400, detail="Invalid comment request"):
    return JsonResponse({"detail": detail, "code": code}, status=status)


def _id(value, nullable=False):
    if value is None and nullable:
        return
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise Invalid


def _time(value):
    if not isinstance(value, str) or len(value) > 64 or (parse_datetime(value) or None) is None:
        raise Invalid


# DOC-205 P2Comment, exactly (also the `comment` of P2CommentModerationContext, which the console reads).
COMMENT_FIELDS = frozenset({"id", "video_id", "parent_id", "text", "state", "version", "created_at", "author",
                            "removal_source", "decision_id", "appeal_allowed", "pinned", "visible_reply_count", "own"})


def _comment(item):
    if not isinstance(item, dict) or set(item) != COMMENT_FIELDS:
        raise Invalid
    _id(item["id"])
    _id(item["video_id"])
    _id(item["parent_id"], nullable=True)
    _id(item["decision_id"], nullable=True)
    _time(item["created_at"])
    gone = item["state"] in ("removed", "deleted")
    if (item["state"] not in STATES or item["removal_source"] not in SOURCES
            or type(item["version"]) is not int or item["version"] < 1
            or type(item["appeal_allowed"]) is not bool or type(item["pinned"]) is not bool
            or type(item["own"]) is not bool
            or type(item["visible_reply_count"]) is not int or item["visible_reply_count"] < 0):
        raise Invalid
    if gone:
        if item["text"] is not None or item["author"] is not None or item["pinned"]:
            raise Invalid
    else:
        author = item["author"]
        if (not isinstance(item["text"], str) or not 1 <= len(item["text"]) <= 500 or not isinstance(author, dict)
                or set(author) != {"public_account_id", "display_name", "avatar_asset_id"}
                or not isinstance(author["display_name"], str) or not 1 <= len(author["display_name"]) <= 120):
            raise Invalid
        _id(author["public_account_id"])
        _id(author["avatar_asset_id"], nullable=True)
    if item["appeal_allowed"] and (item["removal_source"] != "platform" or item["decision_id"] is None
                                   or not item["own"]):
        raise Invalid


def _list(value):
    if not isinstance(value, dict) or set(value) != {"items", "next_cursor"} or not isinstance(value["items"], list) \
            or len(value["items"]) > 50:
        raise Invalid
    for item in value["items"]:
        _comment(item)
    if value["next_cursor"] is not None and (not isinstance(value["next_cursor"], str)
                                             or len(value["next_cursor"]) > 512):
        raise Invalid


def _video_list(value):
    """The top-level list also says whether the creator turned comments off (CM-R-009), so the app can say why."""
    if not isinstance(value, dict) or set(value) != {"items", "next_cursor", "comments_off"} \
            or type(value["comments_off"]) is not bool or (value["comments_off"] and value["items"]):
        raise Invalid
    _list({"items": value["items"], "next_cursor": value["next_cursor"]})


def _settings(value):
    if not isinstance(value, dict) or set(value) != {"enabled", "pinned_comment_id", "word_list", "version"} \
            or type(value["enabled"]) is not bool or not isinstance(value["word_list"], list) \
            or len(value["word_list"]) > 100 or not all(isinstance(word, str) and 1 <= len(word) <= 80
                                                       for word in value["word_list"]) \
            or type(value["version"]) is not int or value["version"] < 1:
        raise Invalid
    _id(value["pinned_comment_id"], nullable=True)


def _defaults(value):
    if not isinstance(value, dict) or set(value) != {"default_mode", "word_list", "version"} \
            or value["default_mode"] not in ("open", "disabled") or type(value["version"]) is not int \
            or value["version"] < 1 or not isinstance(value["word_list"], list) or len(value["word_list"]) > 100 \
            or not all(isinstance(word, str) and 1 <= len(word) <= 80 for word in value["word_list"]):
        raise Invalid


def _pin(value):
    if not isinstance(value, dict) or set(value) != {"comment_id", "version"} or type(value["version"]) is not int:
        raise Invalid
    _id(value["comment_id"], nullable=True)


def _block(value):
    if not isinstance(value, dict) or set(value) != {"account_id", "display_name", "created_at"} \
            or not isinstance(value["display_name"], str) or not 1 <= len(value["display_name"]) <= 120:
        raise Invalid
    _id(value["account_id"])
    _time(value["created_at"])


def _blocks(value):
    if not isinstance(value, dict) or set(value) != {"items", "next_cursor"} or not isinstance(value["items"], list) \
            or len(value["items"]) > 100:
        raise Invalid
    for item in value["items"]:
        _block(item)
    if value["next_cursor"] is not None and (not isinstance(value["next_cursor"], str)
                                             or len(value["next_cursor"]) > 512):
        raise Invalid


def _configuration(value):
    keys = {"max_length", "edit_window_minutes", "anonymous_read", "auto_hide_reports", "rate_per_minute",
            "rate_per_day", "per_video_flood_limit", "retention_policy_id", "version"}
    if not isinstance(value, dict) or set(value) != keys or type(value["version"]) is not int or value["version"] < 1 \
            or (value["per_video_flood_limit"] is not None
                and (type(value["per_video_flood_limit"]) is not int or value["per_video_flood_limit"] < 1)):
        raise Invalid
    _id(value["retention_policy_id"], nullable=True)


def _context(value):
    if not isinstance(value, dict) or set(value) != {"comment_id", "video_id", "parent_id"}:
        raise Invalid
    _id(value["video_id"])


SHAPES = {"list": _video_list, "post": _comment, "replies": _list, "reply": _comment, "edit": _comment, "context": _context,
          "settings": _settings, "settings_read": _settings, "defaults_read": _defaults, "pin": _pin, "held": _list, "release": _comment, "defaults": _defaults,
          "blocks": _blocks, "block": _block, "configuration": _configuration, "configure": _configuration}


def _engagement(envelope):
    """Forward one operation; pass through an allowlisted refusal code, check every success."""
    try:
        with signed_internal_request("engagement", "/internal/engagement/comments", method="POST", timeout=5,
                                     payload=json.dumps(envelope, separators=(",", ":")).encode()) as response:
            status, raw = response.status, response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise Invalid
        if status == 204:
            if raw:
                raise Invalid
            return HttpResponse(status=204)
        body = json.loads(raw)
        SHAPES[envelope["operation"]](body)
        return JsonResponse(body, status=status if status in (200, 202) else 503)
    except HTTPError as error:
        with error:
            try:
                raw = error.read(1025)
                body = json.loads(raw)
                if error.code in (400, 403, 404, 409, 429, 503) and isinstance(body, dict) \
                        and body.get("code") in CODES:
                    response = _error(body["code"], error.code, "Comment request refused")
                    retry = error.headers.get("Retry-After") if error.headers else None
                    if error.code == 429 and retry and retry.isdigit():
                        response["Retry-After"] = retry
                    return response
            except (OSError, ValueError, TypeError, AttributeError):
                pass
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, Invalid):
        pass
    return _error("unavailable", 503, "Engagement service unavailable")


def _actor(request, *, admin=False):
    """The person, from live Identity and Creators answers only. Returns (actor, None) or (None, refusal)."""
    token = _bearer(request)
    if token is None:
        return None, _error("unauthorized", 401, "Unauthorized")
    result = _invoke("/internal/auth/validate", {"access_token": token, "include_email_verification": True,
                                                "include_profile_photo": True}, {200})
    if result.status_code != 200:
        return None, result
    try:
        payload = json.loads(result.content)
        user = payload["user"]
        account_id, roles, name = user["id"], user["roles"], user["display_name"]
        _id(account_id)
        # D-10: the approved photo's id, which Engagement shows with what this person writes; never a link.
        avatar_id = payload["profile_photo_id"]
        _id(avatar_id, nullable=True)
        if not isinstance(roles, list) or len(roles) != 1 or type(payload["email_verified"]) is not bool \
                or not isinstance(name, str):
            raise Invalid
    except (ValueError, KeyError, TypeError, Invalid):
        return None, _error("unavailable", 503, "Identity unavailable")
    role = roles[0]
    mfa_verified = False
    if admin:
        # Defense in depth: Engagement checks again, but nothing reaches it without a live MFA administrator session.
        if role != "administrator":
            return None, _error("forbidden", 403, "Administrator role required")
        context = identity_context(request)
        if isinstance(context, JsonResponse):
            return None, context
        if context["account_id"] != account_id or context["mfa_verified"] is not True:
            return None, _error("forbidden", 403, "MFA-verified administrator session required")
        mfa_verified = True
    creator_id, posting_allowed = None, True
    if role in ("viewer", "creator"):
        standing = _creator_standing(account_id, role)
        if isinstance(standing, JsonResponse):
            return None, standing
        creator_id = standing["creator_id"]
        posting_allowed = standing["creator_status"] != "suspended"
    return {"account_id": account_id, "role": role, "display_name": name[:120], "avatar_id": avatar_id,
            "email_verified": payload["email_verified"], "mfa_verified": mfa_verified, "creator_id": creator_id,
            "posting_allowed": posting_allowed}, None


def _video(video_id):
    video = read_public_video(video_id)
    if video.status_code != 200:
        return None, (_error("not_found", 404, "Not found") if video.status_code == 404 else video)
    try:
        detail = json.loads(video.content)
        _id(detail["creator_id"])
        return {"video_id": str(video_id), "creator_id": detail["creator_id"]}, None
    except (ValueError, KeyError, TypeError, Invalid):
        return None, _error("unavailable", 503, "Content service unavailable")


def _body(request, allowed, required=()):
    if len(request.body) > MAX_BODY:
        raise Invalid
    data = json.loads(request.body or b"{}")
    if not isinstance(data, dict) or set(data) - set(allowed) or set(required) - set(data):
        raise Invalid
    return data


def _query(request, allowed, most=50):
    if set(request.GET) - set(allowed) or any(len(request.GET.getlist(name)) > 1 for name in request.GET):
        raise Invalid
    data = {}
    if "cursor" in request.GET:
        if len(request.GET["cursor"]) > 512:
            raise Invalid
        data["cursor"] = request.GET["cursor"]
    if "limit" in request.GET:
        if not request.GET["limit"].isdigit() or not 1 <= int(request.GET["limit"]) <= most:
            raise Invalid
        data["limit"] = int(request.GET["limit"])
    order = {request.GET[name] for name in ("order", "sort") if name in request.GET}
    if order:
        if len(order) != 1 or not order <= {"newest", "top"}:
            raise Invalid
        data["order"] = order.pop()
    return data


def _raise():
    raise Invalid


def _key(request):
    key = request.headers.get("Idempotency-Key", "")
    if not 1 <= len(key) <= 200:
        raise Invalid
    return key


def _run(request, operation, data, *, video_id=None, comment_video=None, write=False, admin=False):
    """Authenticate first, then read the request (`data` is a callable so nothing is parsed for an anonymous caller)."""
    actor, refusal = _actor(request, admin=admin)
    if refusal is not None:
        return refusal
    envelope = {"operation": operation, "actor": actor, "data": data()}
    if write:
        envelope["idempotency_key"] = _key(request)
    if comment_video is not None:
        # The comment's video comes from Engagement, then must still be public in Content.
        context = _engagement({"operation": "context", "actor": actor, "data": {"comment_id": comment_video}})
        if context.status_code != 200:
            return context
        video_id = json.loads(context.content)["video_id"]
    if video_id is not None:
        video, refusal = _video(video_id)
        if refusal is not None:
            return refusal
        envelope["video"] = video
    return _engagement(envelope)


def _guard(view):
    def wrapped(request, *args, **kwargs):
        try:
            return view(request, *args, **kwargs)
        except (Invalid, ValueError, UnicodeError):
            return _error("invalid_request")
    wrapped.__name__ = view.__name__
    return wrapped


@never_cache
@require_http_methods(["GET", "POST"])
@_guard
def video_comments(request, video_id):
    if request.method == "GET":
        return _run(request, "list", lambda: _query(request, {"cursor", "limit", "order", "sort"}), video_id=video_id)
    return _run(request, "post", lambda: _body(request, {"text"}, {"text"}), video_id=video_id, write=True)


@never_cache
@require_http_methods(["GET", "POST"])
@_guard
def replies(request, comment_id):
    if request.method == "GET":
        def data():
            query = {**_query(request, {"cursor", "limit", "sort"}), "comment_id": str(comment_id)}
            query.pop("order", None)
            return query
        return _run(request, "replies", data, comment_video=str(comment_id))
    return _run(request, "reply", lambda: {**_body(request, {"text"}, {"text"}), "comment_id": str(comment_id)},
                comment_video=str(comment_id), write=True)


@never_cache
@require_http_methods(["PATCH", "DELETE"])
@_guard
def comment(request, comment_id):
    if request.method == "PATCH":
        return _run(request, "edit", lambda: {**_body(request, {"text", "version"}, {"text", "version"}),
                                              "comment_id": str(comment_id)}, write=True)
    return _run(request, "delete", lambda: {"comment_id": str(comment_id)}, write=True)


@never_cache
@require_http_methods(["GET", "PUT"])
@_guard
def video_settings(request, video_id):
    if request.method == "GET":
        return _run(request, "settings_read", lambda: {} if not request.GET else _raise(), video_id=video_id)
    return _run(request, "settings",
                lambda: _body(request, {"enabled", "pinned_comment_id", "word_list", "version"}, {"enabled"}),
                video_id=video_id, write=True)


@never_cache
@require_GET
@_guard
def held_comments(request, video_id):
    return _run(request, "held", lambda: _query(request, {"cursor", "limit"}), video_id=video_id)


@never_cache
@require_http_methods(["POST"])
@_guard
def release(request, video_id, comment_id):
    def data():
        body = {**_body(request, {"version", "reason_code"}, {"version"}), "comment_id": str(comment_id)}
        body.pop("reason_code", None)
        return body
    return _run(request, "release", data, video_id=video_id, write=True)


@never_cache
@require_http_methods(["DELETE"])
@_guard
def creator_remove(request, video_id, comment_id):
    return _run(request, "creator_remove", lambda: {"comment_id": str(comment_id)}, video_id=video_id, write=True)


@never_cache
@require_http_methods(["PUT"])
@_guard
def pinned(request, video_id):
    return _run(request, "pin", lambda: _body(request, {"comment_id", "version"}, {"comment_id", "version"}),
                video_id=video_id, write=True)


@never_cache
@require_http_methods(["GET", "PUT"])
@_guard
def defaults(request):
    if request.method == "GET":
        return _run(request, "defaults_read", lambda: {} if not request.GET else _raise())
    return _run(request, "defaults",
                lambda: _body(request, {"default_mode", "word_list", "version"}, {"default_mode", "word_list", "version"}),
                write=True)


@never_cache
@require_http_methods(["GET", "POST"])
@_guard
def blocks(request):
    if request.method == "GET":
        return _run(request, "blocks", lambda: _query(request, {"cursor", "limit"}, most=100))
    return _run(request, "block", lambda: _body(request, {"account_id"}, {"account_id"}), write=True)


@never_cache
@require_http_methods(["DELETE"])
@_guard
def unblock(request, account_id):
    return _run(request, "unblock", lambda: {"account_id": str(account_id)}, write=True)


@never_cache
@require_http_methods(["GET", "PUT"])
@_guard
def configuration(request):
    if request.method == "GET":
        return _run(request, "configuration", lambda: {} if not request.GET else _raise(), admin=True)
    keys = {"max_length", "edit_window_minutes", "anonymous_read", "auto_hide_reports", "rate_per_minute",
            "rate_per_day", "per_video_flood_limit", "retention_policy_id", "version", "reason_code"}
    return _run(request, "configure", lambda: _body(request, keys, keys), admin=True, write=True)




REPORT_CODES = {"already_reported", "cannot_report_own", "verified_email_required", "idempotency_conflict",
                "not_found", "already_appealed"}
REPORT_REASONS = {"spam", "harassment", "copyright", "harmful", "other"}


def _report_receipt(value, comment_id):
    if (not isinstance(value, dict) or set(value) != {"id", "target", "status", "created_at"}
            or value["target"] != {"type": "comment", "id": comment_id}
            or value["status"] not in ("open", "triaged", "resolved", "dismissed")):
        raise Invalid
    _id(value["id"])
    _time(value["created_at"])


def _appeal_receipt(value, comment_id):
    if (not isinstance(value, dict) or set(value) != {"id", "target", "decision_id", "status", "created_at"}
            or value["target"] != {"type": "comment", "id": comment_id}
            or value["status"] not in ("open", "denied", "restored")):
        raise Invalid
    _id(value["id"])
    _id(value["decision_id"])
    _time(value["created_at"])


def _moderation(actor, data, operation="comment_report"):
    envelope = {"actor_id": actor["account_id"], "role": actor["role"], "data": data,
                "email_verified": actor["email_verified"]}
    statuses, check = ({202}, _report_receipt) if operation == "comment_report" else ({200, 201}, _appeal_receipt)
    try:
        with signed_internal_request("moderation", f"/internal/moderation/{operation}", method="POST", timeout=8,
                                     payload=json.dumps(envelope, separators=(",", ":")).encode()) as response:
            status, raw = response.status, response.read(4097)
        if status not in statuses or len(raw) > 4096:
            raise Invalid
        body = json.loads(raw)
        check(body, data["comment_id"])
        return JsonResponse(body, status=status)
    except HTTPError as error:
        with error:
            try:
                body = json.loads(error.read(1025))
                if error.code in (403, 404, 409) and isinstance(body, dict) and body.get("code") in REPORT_CODES:
                    return _error(body["code"], error.code, "Report refused")
            except (OSError, ValueError, TypeError, AttributeError):
                pass
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, Invalid):
        pass
    return _error("unavailable", 503, "Moderation service unavailable")


@never_cache
@require_http_methods(["POST"])
@_guard
def report(request, comment_id):
    """CM-R-012: report a comment the person can see, on a video that is still public."""
    actor, refusal = _actor(request)
    if refusal is not None:
        return refusal
    data = _body(request, {"reason", "details"}, {"reason"})
    if data["reason"] not in REPORT_REASONS or not isinstance(data.get("details", ""), str) \
            or len(data.get("details", "")) > 2000:
        raise Invalid
    key = request.headers.get("Idempotency-Key", "")
    if not 16 <= len(key) <= 128 or not key.replace("-", "").replace("_", "").isalnum() or not key.isascii():
        raise Invalid
    context = _engagement({"operation": "context", "actor": actor, "data": {"comment_id": str(comment_id)}})
    if context.status_code != 200:
        return context
    _, refusal = _video(json.loads(context.content)["video_id"])
    if refusal is not None:
        return refusal
    return _moderation(actor, {"comment_id": str(comment_id), "reason": data["reason"],
                               "details": data.get("details", ""), "key": key})


@never_cache
@require_http_methods(["POST"])
@_guard
def appeal(request, comment_id):
    """CM-R-014: the author appeals a platform removal once; Moderation and Engagement decide who may."""
    actor, refusal = _actor(request)
    if refusal is not None:
        return refusal
    if actor["role"] not in ("viewer", "creator"):
        return _error("forbidden", 403, "Forbidden")
    data = _body(request, {"decision_id", "reason"}, {"decision_id", "reason"})
    _id(data["decision_id"])
    if not isinstance(data["reason"], str) or not 10 <= len(data["reason"].strip()) <= 2000 \
            or len(data["reason"]) > 2000:
        raise Invalid
    return _moderation(actor, {"comment_id": str(comment_id), "decision_id": data["decision_id"],
                               "reason": data["reason"]}, "comment_appeal")
