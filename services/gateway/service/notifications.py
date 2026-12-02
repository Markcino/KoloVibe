"""FP-NT public routes: the account's own inbox, preferences and push devices, and the administrator's notification
controls. Identity owns all of it and decides who may do what; the Gateway checks the caller's shape, forwards the
Idempotency-Key and step-up proof, and checks every answer against DOC-205 before it leaves (private, no-store).
"""
import json
import re
from uuid import UUID

from django.utils.dateparse import parse_datetime
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .accounts import MAX_BODY, _bearer, _invoke, _json

INBOX = "/internal/auth/notifications"
PREFERENCES = "/internal/auth/notification-preferences"
DEVICES = "/internal/auth/devices"
ADMIN = "/internal/auth/notification-admin"
PATHS = {INBOX, PREFERENCES, DEVICES, ADMIN}
CODES = {"invalid_request", "invalid_preferences", "invalid_device", "mandatory_channel", "marketing_unavailable",
         "invalid_quiet_hours", "version_conflict", "idempotency_conflict", "idempotency_key_required",
         "not_found", "unauthorized", "forbidden", "step_up_required", "mandatory_template"}
KEYS = {"NT-MOD-OUTCOME", "NT-CR-MEASURE", "NT-PV-REQUEST", "NT-SEC", "NT-CR-UPLOAD", "NT-EN-FOLLOW", "NT-CM",
        "NT-BZ", "NT-EV", "NT-FN", "NT-AD", "NT-MKT"}
CATEGORIES = ("security", "account_safety", "activity", "transactional", "marketing")
TARGETS = {"video", "creator", "creator_measure", "comment", "report", "appeal", "business_inquiry",
           "business_review", "business_verification", "event", "order", "ticket", "payment", "refund", "payout",
           "statement", "campaign", "account_security", "privacy_request"}
CONTEXT = {"video_id", "business_id", "advertiser_id", "organizer_id", "event_id", "creative_id"}
CONTROL_KEY = re.compile(r"[a-z][a-z0-9_]{0,79}")
IDEMPOTENCY = "Idempotency-Key"
STEP_UP = "X-Step-Up-Token"
MAX_RESPONSE = 64 * 1024


class Invalid(ValueError):
    pass


def _uuid(value):
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise Invalid
    return value


def _time(value, nullable=False):
    if value is None and nullable:
        return value
    if not isinstance(value, str) or len(value) > 64:
        raise Invalid
    parsed = parse_datetime(value)
    if parsed is None or parsed.tzinfo is None:
        raise Invalid
    return value


def _exact(data, keys):
    if not isinstance(data, dict) or set(data) != set(keys):
        raise Invalid


def _target(value):
    if value is None:
        return None
    _exact(value, {"type", "id", "context"})
    if value["type"] not in TARGETS or not isinstance(value["context"], dict) or set(value["context"]) - CONTEXT:
        raise Invalid
    _uuid(value["id"])
    for item in value["context"].values():
        _uuid(item)
    return value


def _item(value):
    _exact(value, {"id", "key", "created_at", "read_at", "title", "target"})
    _uuid(value["id"])
    if value["key"] not in KEYS or not isinstance(value["title"], str) or len(value["title"]) > 160:
        raise Invalid
    _time(value["created_at"])
    _time(value["read_at"], nullable=True)
    _target(value["target"])


def _preferences(value):
    _exact(value, {"categories", "quiet_hours", "version"})
    if not isinstance(value["categories"], list) or len(value["categories"]) > 20:
        raise Invalid
    for row in value["categories"]:
        _exact(row, {"category", "push", "email", "inbox"})
        if row["category"] not in CATEGORIES or any(type(row[c]) is not bool for c in ("push", "email", "inbox")):
            raise Invalid
    quiet = value["quiet_hours"]
    if not isinstance(quiet, dict) or type(quiet.get("enabled")) is not bool or set(quiet) - {
            "enabled", "timezone", "start", "end"}:
        raise Invalid
    if type(value["version"]) is not int or value["version"] < 1:
        raise Invalid


def _count(value):
    if type(value) is not int or value < 0:
        raise Invalid


SHAPES = {
    "list": lambda v: (_exact(v, {"items", "next_cursor"}), isinstance(v["items"], list) and len(v["items"]) <= 100
                       or _fail(), [_item(i) for i in v["items"]],
                       v["next_cursor"] is None or isinstance(v["next_cursor"], str) and len(v["next_cursor"]) <= 512
                       or _fail()),
    "unread_count": lambda v: (_exact(v, {"unread_count"}), _count(v["unread_count"])),
    "get": _item,
    "read": lambda v: (_exact(v, {"notification_id", "read_at"}), _uuid(v["notification_id"]), _time(v["read_at"])),
    "read_all": lambda v: (_exact(v, {"through_created_at", "read_at", "updated_count"}),
                           _time(v["through_created_at"]), _time(v["read_at"]), _count(v["updated_count"])),
    "preferences": _preferences,
    "device": lambda v: (_exact(v, {"id", "platform", "state", "registered_at"}), _uuid(v["id"]),
                         v["platform"] in ("android", "ios") or _fail(), v["state"] in ("active", "disabled")
                         or _fail(), _time(v["registered_at"])),
    "metrics": lambda v: (_exact(v, {"window_start", "window_end", "queued", "delivered", "failed", "suppressed",
                                     "oldest_pending_at"}), _time(v["window_start"]), _time(v["window_end"]),
                          [_count(v[k]) for k in ("queued", "delivered", "failed", "suppressed")],
                          _time(v["oldest_pending_at"], nullable=True)),
    "control": lambda v: (_exact(v, {"key", "enabled", "version", "changed_at"}),
                          isinstance(v["key"], str) and CONTROL_KEY.fullmatch(v["key"]) or _fail(),
                          type(v["enabled"]) is bool or _fail(), _count(v["version"]), _time(v["changed_at"])),
}


def _fail():
    raise Invalid


def _error(code, status=400, detail="Invalid request"):
    return _json({"detail": detail, "code": code}, status)


def _forward(path, data, success, shape):
    result = _invoke(path, data, success, max_response=MAX_RESPONSE)
    if result.status_code == 204 or result.status_code not in success:
        return result
    try:
        SHAPES[shape](json.loads(result.content))
    except (Invalid, ValueError, TypeError, KeyError, AttributeError):
        return _json({"detail": "Identity unavailable", "code": "identity_unavailable"}, 503)
    return result


def _idempotency(request):
    key = request.headers.get(IDEMPOTENCY, "")
    if not 1 <= len(key) <= 200:
        raise Invalid
    return key


def _json_body(request, allowed, required=None):
    if len(request.body) > MAX_BODY:
        raise Invalid
    data = json.loads(request.body or b"{}")
    if not isinstance(data, dict) or set(data) - allowed or (required is not None and not required <= set(data)):
        raise Invalid
    return data


@never_cache
@require_GET
def inbox(request):
    token = _bearer(request)
    if token is None:
        return _error("unauthorized", 401, "Unauthorized")
    data = {"access_token": token, "operation": "list"}
    try:
        query = request.GET
        if set(query) - {"cursor", "limit", "unread_only", "category"} or any(
                len(query.getlist(name)) > 1 for name in query):
            raise Invalid
        if "cursor" in query:
            if len(query["cursor"]) > 512:
                raise Invalid
            data["cursor"] = query["cursor"]
        if "limit" in query:
            if not query["limit"].isdigit() or not 1 <= int(query["limit"]) <= 100:
                raise Invalid
            data["limit"] = int(query["limit"])
        if "unread_only" in query:
            if query["unread_only"] not in ("true", "false"):
                raise Invalid
            data["unread_only"] = query["unread_only"] == "true"
        if "category" in query:
            if query["category"] not in CATEGORIES:
                raise Invalid
            data["category"] = query["category"]
    except Invalid:
        return _error("invalid_request")
    return _forward(INBOX, data, {200}, "list")


@never_cache
@require_GET
def unread_count(request):
    token = _bearer(request)
    if token is None:
        return _error("unauthorized", 401, "Unauthorized")
    return _forward(INBOX, {"access_token": token, "operation": "unread_count"}, {200}, "unread_count")


@never_cache
@require_http_methods(["GET", "DELETE"])
def item(request, notification_id):
    token = _bearer(request)
    if token is None:
        return _error("unauthorized", 401, "Unauthorized")
    data = {"access_token": token, "id": str(notification_id)}
    if request.method == "GET":
        return _forward(INBOX, {**data, "operation": "get"}, {200}, "get")
    try:
        data.update(operation="delete", idempotency_key=_idempotency(request))
    except Invalid:
        return _error("idempotency_key_required")
    return _forward(INBOX, data, {204}, "get")


@never_cache
@require_POST
def read(request, notification_id):
    token = _bearer(request)
    if token is None:
        return _error("unauthorized", 401, "Unauthorized")
    try:
        _json_body(request, set())
        key = _idempotency(request)
    except (Invalid, ValueError, UnicodeError):
        return _error("invalid_request")
    return _forward(INBOX, {"access_token": token, "operation": "read", "id": str(notification_id),
                            "idempotency_key": key}, {202}, "read")


@never_cache
@require_POST
def read_all(request):
    token = _bearer(request)
    if token is None:
        return _error("unauthorized", 401, "Unauthorized")
    try:
        body = _json_body(request, {"through_created_at"}, {"through_created_at"})
        _time(body["through_created_at"])
        key = _idempotency(request)
    except (Invalid, ValueError, UnicodeError):
        return _error("invalid_request")
    return _forward(INBOX, {"access_token": token, "operation": "read_all", "idempotency_key": key, **body},
                    {202}, "read_all")


@never_cache
@require_http_methods(["GET", "PUT"])
def preferences(request):
    token = _bearer(request)
    if token is None:
        return _error("unauthorized", 401, "Unauthorized")
    if request.method == "GET":
        return _forward(PREFERENCES, {"access_token": token, "operation": "get"}, {200}, "preferences")
    try:
        body = _json_body(request, {"categories", "quiet_hours", "version"}, {"categories", "version"})
        key = _idempotency(request)
    except (Invalid, ValueError, UnicodeError):
        return _error("invalid_preferences")
    return _forward(PREFERENCES, {"access_token": token, "operation": "put", "idempotency_key": key, **body},
                    {200}, "preferences")


@never_cache
@require_POST
def register_device(request):
    token = _bearer(request)
    if token is None:
        return _error("unauthorized", 401, "Unauthorized")
    try:
        body = _json_body(request, {"token", "platform", "app_version", "locale"},
                          {"token", "platform", "app_version", "locale"})
        if (not isinstance(body["token"], str) or not 1 <= len(body["token"]) <= 4096
                or body["platform"] not in ("android", "ios")
                or not isinstance(body["app_version"], str) or len(body["app_version"]) > 40
                or not isinstance(body["locale"], str) or len(body["locale"]) > 30):
            raise Invalid
        key = _idempotency(request)
    except (Invalid, ValueError, UnicodeError):
        return _error("invalid_device")
    return _forward(DEVICES, {"access_token": token, "operation": "register", "idempotency_key": key, **body},
                    {202}, "device")


@never_cache
@require_http_methods(["DELETE"])
def remove_device(request, device_id):
    token = _bearer(request)
    if token is None:
        return _error("unauthorized", 401, "Unauthorized")
    try:
        key = _idempotency(request)
    except Invalid:
        return _error("idempotency_key_required")
    return _forward(DEVICES, {"access_token": token, "operation": "remove", "device_id": str(device_id),
                              "idempotency_key": key}, {204}, "device")


@never_cache
@require_GET
def admin_metrics(request):
    token = _bearer(request)
    if token is None:
        return _error("unauthorized", 401, "Unauthorized")
    return _forward(ADMIN, {"access_token": token, "operation": "metrics"}, {200}, "metrics")


@never_cache
@require_http_methods(["PUT"])
def admin_control(request, key, kind):
    token = _bearer(request)
    if token is None:
        return _error("unauthorized", 401, "Unauthorized")
    try:
        if not CONTROL_KEY.fullmatch(key):
            raise Invalid
        body = _json_body(request, {"enabled", "version", "reason_code"}, {"enabled", "version", "reason_code"})
        data = {"access_token": token, "operation": kind, "key": key, "idempotency_key": _idempotency(request),
                **body}
        proof = request.headers.get(STEP_UP)
        if proof is not None:
            if not 32 <= len(proof) <= 128:
                raise Invalid
            data["step_up_token"] = proof
    except (Invalid, ValueError, UnicodeError):
        return _error("invalid_request")
    return _forward(ADMIN, data, {200}, "control")
