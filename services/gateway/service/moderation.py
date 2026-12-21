"""Authenticated gateway operations for the DEC-005 pilot."""

import json
import re
from urllib.error import HTTPError
from uuid import UUID

from django.http import HttpResponseNotAllowed, JsonResponse, HttpResponse
from django.views.decorators.cache import never_cache

from .responses import error_response as _error
from .creator_onboarding import authenticated_actor, creator_ownership
from .capabilities import enabled
from .internal_client import signed_internal_request


DETAILS = {"video_detail", "report_detail", "appeal_detail", "edit_detail"}

QUEUES = {"review_queue", "reports", "appeals", "edit_queue"}
OWN_LISTS = {"own_reports", "own_appeals"}
OWN_DETAILS = {"own_report", "own_appeal"}
DECISIONS = {"video_decision", "report_decision", "appeal_decision", "edit_decision"}


COMMENT_QUEUE_FIELDS = {"comment_reports": {"id", "target", "status", "created_at", "video_id", "reason", "details"},
                        "comment_appeals": {"id", "target", "decision_id", "status", "created_at", "video_id",
                                            "reason"}}


# P2CommentModerationContext as Moderation sends it: the Gateway adds author_standing.
CONTEXT_FIELDS = {"report_id", "comment", "video", "retained_text", "retention_authorized", "evidence_reference"}
# Most severe first: an erased or suspended account outranks any creator measure.
STANDINGS = ("erased", "suspended", "restricted", "warned", "active")


def _valid_comment_queue(operation, result):
    """FP-CM: the report and appeal queues filtered to comments (target_type=comment)."""
    try:
        if set(result) != {"items", "next_cursor"} or not isinstance(result["items"], list) or len(result["items"]) > 20:
            return False
        for item in result["items"]:
            if (set(item) != COMMENT_QUEUE_FIELDS[operation] or set(item["target"]) != {"type", "id"}
                    or item["target"]["type"] != "comment" or str(UUID(item["target"]["id"])) != item["target"]["id"]
                    or not all(isinstance(value, str) for key, value in item.items() if key != "target")):
                return False
            UUID(item["id"]), UUID(item["video_id"])
        return result["next_cursor"] is None or bool(result["items"]) and result["items"][-1]["id"] == result["next_cursor"]
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def _valid_comment_context(result):
    """Moderation's P2CommentModerationContext, plus the author's account for this module only."""
    from .comments import Invalid, _comment

    try:
        if set(result) != CONTEXT_FIELDS | {"author_account_id"}:
            return False
        UUID(result["report_id"])
        _comment(result["comment"])
        video = result["video"]
        if (set(video) != {"id", "title", "state"} or str(UUID(video["id"])) != video["id"]
                or video["id"] != result["comment"]["video_id"] or not isinstance(video["title"], str)
                or len(video["title"]) > 200 or not isinstance(video["state"], str) or not 1 <= len(video["state"]) <= 80):
            return False
        author = result["author_account_id"]
        if author is not None and str(UUID(author)) != author:
            return False
        # Retained text stays withheld until the owner's retention policy authorizes it (fail closed).
        return (result["retained_text"] is None and result["retention_authorized"] is False
                and result["evidence_reference"] is None)
    except (Invalid, KeyError, TypeError, ValueError, AttributeError):
        return False


def _valid_result(operation, result):
    if operation == "comment_context":
        return isinstance(result, dict) and _valid_comment_context(result)
    if operation in COMMENT_QUEUE_FIELDS:
        return isinstance(result, dict) and _valid_comment_queue(operation, result)
    if operation == "copyright_status":
        return isinstance(result, dict) and set(result) == {"strike_count"} and type(result["strike_count"]) is int and result["strike_count"] >= 0
    if operation == "totals":
        from .admin_contracts import valid_totals
        return valid_totals(result)
    if operation == "fraud_scope":
        try:
            values = result["video_ids"]
            return set(result) == {"video_ids"} and (values is None or isinstance(values, list) and len(values) <= 1000
                    and all(str(UUID(item)) == item for item in values))
        except (KeyError, TypeError, ValueError, AttributeError):
            return False
    if operation == "edit_detail":
        from .reviewer_contracts import valid_edit_detail
        return valid_edit_detail(result)
    if operation in DETAILS:
        from .reviewer_contracts import valid_detail
        return valid_detail(result)
    if operation in {"notice", "standing"}:
        from .standing import valid_notice
        if operation == "notice":
            return valid_notice(result)
        return (isinstance(result, dict) and set(result) == {"notices"} and isinstance(result["notices"], list)
                and len(result["notices"]) <= 20 and all(valid_notice(item) for item in result["notices"])
                and len({item["video_id"] for item in result["notices"]}) == len(result["notices"]))
    if not isinstance(result, dict):
        return False
    if operation in QUEUES | OWN_LISTS:
        if set(result) != {"items", "next_cursor"} or not isinstance(result["items"], list) or len(result["items"]) > 20:
            return False
        fields = {
            "review_queue": {"id", "title"},
            "edit_queue": {"id", "video_id", "title", "submitted_at"},
            "reports": {"id", "video_id", "status", "created_at", "reason", "details"},
            "appeals": {"id", "video_id", "status", "created_at", "reason"},
            "own_reports": {"id", "video_id", "status", "created_at", "reason", "details"},
            "own_appeals": {"id", "video_id", "status", "created_at", "reason"},
        }[operation]
        return (all(isinstance(item, dict) and set(item) == fields
                    and all(isinstance(value, str) for value in item.values()) for item in result["items"])
                and (result["next_cursor"] is None or
                     bool(result["items"]) and result["items"][-1]["id"] == result["next_cursor"]))
    fields = ({"id", "video_id", "action", "status"} if operation in DECISIONS | {"comment_decision"} else
              {"id", "video_id", "status", "created_at", "reason", "details"} if operation == "own_report" else
              {"id", "video_id", "status", "created_at", "reason"} if operation == "own_appeal" else
              {"id", "video_id", "status", "created_at"})
    return set(result) == fields and all(isinstance(value, str) for value in result.values())


def _forward(operation, actor, role, data, *, mfa_verified=False):
    try:
        with signed_internal_request(
            "moderation", f"/internal/moderation/{operation}", method="POST", timeout=12,
            payload=json.dumps({"actor_id": actor, "role": role, "data": data}
                               | ({"mfa_verified": True} if mfa_verified else {}), ensure_ascii=False).encode(),
        ) as response:
            limit = 50 * 1024 * 1024 if operation == "preview" else 524288
            raw = response.read(limit + 1)
            if len(raw) <= limit and response.status in (200, 201):
                if operation == "preview":
                    if response.status != 200 or response.headers.get("Content-Type") != "video/mp4" or not raw:
                        raise ValueError
                    result = HttpResponse(raw, content_type="video/mp4")
                    result["Cache-Control"] = "private, no-store"
                    return result
                result = json.loads(raw)
                if _valid_result(operation, result):
                    return JsonResponse(result, status=response.status)
    except HTTPError as error:
        with error:
            if error.code in (400, 403, 404, 409):
                try:
                    raw = error.read(513)
                    result = json.loads(raw) if len(raw) <= 512 else None
                    if (error.code == 403 and operation in COMMENT_QUEUE_FIELDS and isinstance(result, dict)
                            and set(result) == {"detail", "code"} and isinstance(result["detail"], str)
                            and result["code"] == "assignment_required"):
                        return _error("Assigned resource required", 403)
                    if (error.code == 409 and operation == "report" and isinstance(result, dict)
                            and set(result) == {"detail", "code"} and isinstance(result["detail"], str)
                            and result["code"] == "already_reported"):
                        return JsonResponse(result, status=409)
                    if isinstance(result, dict) and set(result) == {"detail"} and isinstance(result["detail"], str):
                        return _error(result["detail"], error.code)
                except (OSError, ValueError, TypeError, AttributeError):
                    pass
    except (OSError, ValueError, TypeError, AttributeError, KeyError, RuntimeError):
        pass
    return _error("Moderation temporarily unavailable", 503)


@never_cache
def moderation_endpoint(request, operation, target_id=None):
    method = "GET" if operation in QUEUES | OWN_LISTS | OWN_DETAILS | DETAILS | {"notice", "preview", "totals", "copyright_status"} else "POST"
    if request.method != method:
        return HttpResponseNotAllowed([method])
    principal = authenticated_actor(request, require_verified_email=False)
    if isinstance(principal, JsonResponse):
        return principal
    actor, role = principal
    reviewer = operation in QUEUES | DECISIONS | DETAILS | {"preview", "totals"}
    if reviewer:
        if role not in {"moderator", "administrator"}:
            return _error("Reviewer role required", 403)
        from .standing import identity_context
        context = identity_context(request)
        if isinstance(context, JsonResponse):
            return context
        if context["account_id"] != actor or context["mfa_verified"] is not True:
            return _error("MFA-verified reviewer session required", 403)
    if operation in {"notice", "copyright_status"}:
        if role != "creator":
            return _error("Creator role required", 403)
        if request.GET or request.body:
            return _error("Invalid notice request", 400)
        ownership = creator_ownership(actor, role)
        if ownership.status_code != 200:
            return ownership
        payload = {"creator_id": json.loads(ownership.content)["creator_id"]}
        if operation == "notice":
            payload["video_id"] = str(target_id)
        result = _forward(operation, actor, role, payload)
        if operation == "notice" and result.status_code == 200 and json.loads(result.content)["video_id"] != str(target_id):
            return _error("Moderation temporarily unavailable", 503)
        return result
    try:
        if operation == "totals":
            if request.body or request.GET:
                raise ValueError
            data = {}
        elif operation in QUEUES | OWN_LISTS:
            comment_queue = operation in {"reports", "appeals"} and "target_type" in request.GET
            if comment_queue:
                # FP-CM (CM-R-020): the same queues filtered by target type; a video client never sends it.
                if request.GET["target_type"] != "comment" or not enabled("comments"):
                    raise ValueError("Unsupported target type")
            allowed = {"cursor", "status"} | ({"target_type"} if comment_queue else set())
            if request.body or set(request.GET) - (allowed if operation in QUEUES - {"edit_queue"} else {"cursor"}) or any(len(request.GET.getlist(key)) > 1 for key in request.GET):
                raise ValueError("Invalid queue request")
            cursor = request.GET.get("cursor")
            data = {"cursor": str(UUID(cursor)) if cursor is not None else None}
            if operation in QUEUES and "status" in request.GET:
                data["status"] = request.GET["status"]
            if comment_queue:
                operation = "comment_" + operation
        elif operation in OWN_DETAILS | DETAILS | {"preview", "totals"}:
            if request.body or request.GET:
                raise ValueError("Invalid record request")
            data = {"preview_id" if operation == "preview" else "target_id": str(target_id)}
        else:
            if request.GET or len(request.body) > 32768:
                raise ValueError("Invalid moderation request")
            data = json.loads(request.body)
            if not isinstance(data, dict):
                raise ValueError("Invalid moderation request")
            if operation == "copyright_report":
                if set(data) != {"video_id", "work_reference", "details", "authority_attested"}:
                    raise ValueError("Invalid copyright report")
            elif operation == "counter_notice":
                if set(data) != {"reason", "accuracy_attested"}:
                    raise ValueError("Invalid counter-notice")
            elif operation == "report" and "target" in data:
                # FP-GA "Report this ad" (DOC-205 P2ReportCreateVNext, google_ad target only; audit BE-14).
                return _ad_report(request, actor, role, data)
            elif operation == "report":
                if not {"video_id", "reason"} <= set(data) or set(data) - {"video_id", "reason", "details"}:
                    raise ValueError("Invalid report")
                data.setdefault("details", "")
            elif operation == "report_decision" and "policy_version" in data:
                # FP-CM: the target-aware comment decision (P2CommentModerationDecision); Moderation checks the
                # report really targets a comment.
                if (set(data) != {"action", "reason_code", "policy_version", "version"} or not enabled("comments")
                        or data["action"] not in {"dismiss", "hide", "remove", "restore"}
                        or type(data["version"]) is not int or data["version"] < 1
                        or not all(isinstance(data[k], str) and re.fullmatch(r"[a-z][a-z0-9_]{0,79}", data[k])
                                   for k in ("reason_code", "policy_version"))):
                    raise ValueError("Invalid comment decision")
                data["target_id"] = str(target_id)
                operation = "comment_decision"
            elif operation in DECISIONS:
                if not {"action", "reason"} <= set(data) or set(data) - {"action", "reason", "reason_code"}:
                    raise ValueError("Invalid decision")
                data["target_id"] = str(target_id)
            elif set(data) != {"reason"}:
                raise ValueError("Invalid appeal")
            if operation in {"report", "copyright_report", "counter_notice", "comment_decision"} or operation in DECISIONS:
                key = request.headers.get("Idempotency-Key", "")
                if not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", key):
                    raise ValueError("Invalid idempotency key")
                data["key"] = key
    except (ValueError, TypeError, AttributeError):
        return _error("Invalid moderation request", 400)

    if operation in {"appeal", "counter_notice"}:
        ownership = creator_ownership(actor, role)
        if ownership.status_code != 200:
            return ownership
        data.update(video_id=str(target_id), creator_id=json.loads(ownership.content)["creator_id"])
    result = _forward(operation, actor, role, data, mfa_verified=reviewer)
    if operation in {"counter_notice", "copyright_report"} and result.status_code in {200, 201}:
        if json.loads(result.content)["video_id"] != data["video_id"]:
            return _error("Moderation temporarily unavailable", 503)
    return result


AD_TARGET_FIELDS = {"type", "response_id", "placement_id", "platform", "format"}
AD_REPORT_CODES = {"already_reported", "idempotency_conflict", "rate_limited", "policy_unavailable", "not_found"}


def _ad_reports_open():
    from django.conf import settings
    return settings.ENVIRONMENT == "local" or "ad_reports" in getattr(settings, "STAGING_CAPABILITIES", ())


def _valid_ad_receipt(body):
    try:
        return (set(body) == {"id", "target", "status", "created_at"} and str(UUID(body["id"])) == body["id"]
                and body["target"] == {"type": "google_ad", "id": body["id"]} and body["status"] == "open"
                and isinstance(body["created_at"], str) and 1 <= len(body["created_at"]) <= 40)
    except (TypeError, ValueError, AttributeError):
        return False


def _ad_report(request, actor, role, data):
    """The shape is checked here and every rule (target values, one open report, the owner's daily cap) in
    Moderation; only the session's own account reports. The SDK response id goes to Moderation and never comes back."""
    if not _ad_reports_open():
        return _error("Invalid moderation request", 400)
    target = data.get("target")
    key = request.headers.get("Idempotency-Key", "")
    if (not {"target", "reason"} <= set(data) or set(data) - {"target", "reason", "details"}
            or not isinstance(target, dict) or set(target) != AD_TARGET_FIELDS or target.get("type") != "google_ad"
            or not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", key)):
        return _error("Invalid moderation request", 400)
    envelope = {"actor_id": actor, "role": role, "data": {**data, "key": key}}
    try:
        with signed_internal_request("moderation", "/internal/moderation/ad_report", method="POST", timeout=8,
                                     payload=json.dumps(envelope, separators=(",", ":")).encode()) as response:
            status, raw = response.status, response.read(4097)
        body = json.loads(raw) if status == 202 and len(raw) <= 4096 else None
        if body is not None and _valid_ad_receipt(body):
            return JsonResponse(body, status=202)
    except HTTPError as error:
        with error:
            try:
                body = json.loads(error.read(1025))
                if error.code in (400, 403, 404, 409, 429, 503) and isinstance(body, dict):
                    if error.code == 400 or error.code == 403:
                        return _error("Invalid moderation request" if error.code == 400 else "Forbidden", error.code)
                    if body.get("code") in AD_REPORT_CODES:
                        return JsonResponse({"detail": "Ad report refused", "code": body["code"]}, status=error.code)
            except (OSError, ValueError, TypeError, AttributeError):
                pass
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError):
        pass
    return _error("Moderation temporarily unavailable", 503)


def _author_standing(request, actor, role, account_id):
    """One word for the comment's author (CM-R-020): Identity says active, suspended or erased; Creators adds a
    creator measure. Each answer is checked strictly, and anything else is unavailable (no guessed standing)."""
    if account_id is None:
        return "erased"
    from .accounts import _bearer, _invoke

    identity = _invoke("/internal/auth/account-standing", {"access_token": _bearer(request), "account_id": account_id},
                       {200})
    if identity.status_code != 200:
        return None
    answer = json.loads(identity.content)
    if set(answer) != {"account_id", "standing"} or answer["account_id"] != account_id \
            or answer["standing"] not in {"active", "suspended", "erased"}:
        return None
    if answer["standing"] != "active":
        return answer["standing"]
    try:
        with signed_internal_request("creators", "/internal/creators/restrictions/standing", method="POST", timeout=3,
                                     payload=json.dumps({"actor_id": actor, "role": role,
                                                         "data": {"account_id": account_id}}).encode()) as response:
            raw = response.read(1025)
            creator = json.loads(raw) if response.status == 200 and len(raw) <= 1024 else None
    except (OSError, ValueError, HTTPError):
        return None
    if not isinstance(creator, dict) or set(creator) != {"standing"} or creator["standing"] not in STANDINGS[1:]:
        return None
    return creator["standing"]


@never_cache
def comment_context(request, report_id):
    """GET /api/v1/moderation/reports/{report_id}/comment-context (CM-R-014, CM-R-020): an assigned reviewer with MFA
    and a verified email. Moderation checks the assignment and resolves the author; the author's account never
    leaves the Gateway, only the standing word does."""
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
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
    if request.GET or request.body:
        return _error("Invalid moderation request", 400)
    result = _forward("comment_context", actor, role, {"target_id": str(report_id)}, mfa_verified=True)
    if result.status_code != 200:
        return result
    body = json.loads(result.content)
    standing = _author_standing(request, actor, role, body.pop("author_account_id"))
    if standing is None:
        return _error("Moderation temporarily unavailable", 503)
    return JsonResponse({**body, "author_standing": standing})
