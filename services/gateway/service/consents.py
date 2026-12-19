"""DOC-205 `/me/consents` at the edge (DEC-P2-24; DEC-P2-27 O5): the signed-in person's own purpose consents.

Identity owns the record, the published wording and every evidence field. The Gateway forwards only the bearer
session and `{granted, version}` for the purpose in the path, never an account id or any evidence, and checks the
shape of every answer so a fault in Identity cannot hand the app an unexpected field. Only
`consent_version_outdated` passes through as a code. Answers are never cached.
"""
import json
import re

from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .accounts import _bearer, _body, _invoke, _json

PURPOSES = ("personalized_ads", "marketing_push", "marketing_email", "ads_delivery", "ads_measurement")
STATUSES = ("pending_legal_review", "approved")
TEXT_LIMIT = 8192
_SHA = re.compile(r"[0-9a-f]{64}")
_VIEW = {"purpose", "granted", "policy_version", "version", "recorded_at", "title", "status", "wording_sha256",
         "text"}


def _view(item, purpose=None):
    if (not isinstance(item, dict) or set(item) != _VIEW or item["purpose"] not in PURPOSES
            or (purpose and item["purpose"] != purpose) or type(item["granted"]) is not bool
            or not isinstance(item["policy_version"], str) or not 1 <= len(item["policy_version"]) <= 40
            or type(item["version"]) is not int or item["version"] < 1
            or (item["recorded_at"] is not None and (not isinstance(item["recorded_at"], str)
                                                     or len(item["recorded_at"]) > 64))
            or not isinstance(item["title"], str) or not 1 <= len(item["title"]) <= 80
            or item["status"] not in STATUSES
            or not isinstance(item["wording_sha256"], str) or not _SHA.fullmatch(item["wording_sha256"])
            or not isinstance(item["text"], str) or not 1 <= len(item["text"]) <= TEXT_LIMIT):
        raise ValueError


def _list(data):
    if set(data) != {"items", "next_cursor"} or data["next_cursor"] is not None or not isinstance(data["items"], list):
        raise ValueError
    purposes = [item.get("purpose") if isinstance(item, dict) else None for item in data["items"]]
    if len(set(purposes)) != len(purposes) or len(purposes) > len(PURPOSES):
        raise ValueError
    for item in data["items"]:
        _view(item)


def _checked(result, check):
    if result.status_code != 200:
        return result
    try:
        data = json.loads(result.content)
        check(data)
    except (ValueError, TypeError, KeyError, AttributeError):
        return _json({"detail": "Identity unavailable"}, 503)
    return _json(data, 200)


@never_cache
@require_http_methods(["GET"])
def collection(request):
    """GET the person's consent per published purpose (off unless granted), with the wording to show."""
    token = _bearer(request)
    if token is None:
        return _json({"detail": "Unauthorized"}, 401)
    if set(request.GET) - {"limit"} or any(len(request.GET.getlist(name)) > 1 for name in request.GET):
        return _json({"detail": "Invalid query"}, 400)
    if "limit" in request.GET:
        limit = request.GET["limit"]
        if not limit.isdigit() or not 1 <= int(limit) <= 100:
            return _json({"detail": "Invalid query"}, 400)
    return _checked(_invoke("/internal/auth/consents", {"access_token": token, "operation": "get"}, {200},
                            max_response=4 * TEXT_LIMIT * len(PURPOSES)), _list)


@never_cache
@require_http_methods(["PUT"])
def item(request, purpose):
    """PUT `{granted, version}`: grant or withdraw one purpose for the wording version that was shown."""
    token = _bearer(request)
    if token is None:
        return _json({"detail": "Unauthorized"}, 401)
    if purpose not in PURPOSES:
        return _json({"detail": "Unknown consent purpose"}, 400)
    try:
        fields = _body(request, {"granted", "version"})
        if (set(fields) != {"granted", "version"} or type(fields["granted"]) is not bool
                or not isinstance(fields["version"], str) or not 1 <= len(fields["version"]) <= 40):
            raise ValueError
    except (ValueError, KeyError, TypeError, UnicodeError):
        return _json({"detail": "Invalid consent"}, 400)
    data = {"access_token": token, "operation": "set", "purpose": purpose, **fields}
    return _checked(_invoke("/internal/auth/consents", data, {200}, max_response=4 * TEXT_LIMIT),
                    lambda answer: _view(answer, purpose))
