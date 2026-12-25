"""FP-CM comment moderation in the console (CM-R-012 to CM-R-014, CM-R-020).

Three pages, each a thin, checked view over Gateway routes that Moderation and Engagement own:

* the comment report queue (`GET /moderation/reports?target_type=comment`) and the comment appeal queue
  (`GET /moderation/appeals?target_type=comment`), each filtered by status;
* one report's comment context (`GET /moderation/reports/{id}/comment-context`: the comment, its video and the
  author's standing as one word, never the author's account) with the decision form
  (`POST /moderation/reports/{id}/decisions` with `action`, `reason_code`, `policy_version` and the comment `version`);
* a comment appeal decision (`POST /moderation/appeals/{id}/decisions`), which Moderation gives to a reviewer other
  than the one who removed the comment.

The console never decides who may see or decide anything: the Gateway checks the reviewer's role, MFA and assignment,
and Moderation checks the rest. Every answer is shape-checked here before it is shown, comment text is shown with
Django's autoescape (text only), and every decision is a signed, single-use intent with its own idempotency key.

The comment policy version a decision cites is configuration (`KOLOVIBE_COMMENT_POLICY_VERSION`). It has no default:
until it is set, the pages show the queue and context but refuse to record decisions.
"""

import re
import secrets
from urllib.parse import urlencode

from django.conf import settings
from django.core import signing
from django.http import HttpResponseNotAllowed
from django.urls import reverse
from django.utils.crypto import salted_hmac
from django.views.decorators.http import require_GET

from . import policy_versions, views
from .api_contracts import valid_id

STATUSES = {"reports": ["open", "resolved", "dismissed"], "appeals": ["open", "denied", "restored"]}
QUEUE_FIELDS = {"reports": {"id", "target", "status", "created_at", "video_id", "reason", "details"},
                "appeals": {"id", "target", "decision_id", "status", "created_at", "video_id", "reason"}}
# DOC-205 P2Comment, as the Gateway sends it in P2CommentModerationContext. `own` is reader-relative (it lets the app
# offer edit, delete and appeal); the console checks its type but never acts on it (E-17).
COMMENT_FIELDS = {"id", "video_id", "parent_id", "text", "state", "version", "created_at", "author", "removal_source",
                  "decision_id", "appeal_allowed", "pinned", "visible_reply_count", "own"}
CONTEXT_FIELDS = {"report_id", "comment", "video", "retained_text", "retention_authorized", "evidence_reference",
                  "author_standing"}
STANDINGS = {"active", "warned", "restricted", "suspended", "erased"}
REPORT_ACTIONS = {"dismiss": "Dismiss the report (no violation)", "hide": "Hide pending further review",
                  "remove": "Remove the comment", "restore": "Restore a hidden comment"}
APPEAL_ACTIONS = {"deny": "Deny the appeal (keep removed)", "restore": "Restore the comment"}
# The report reasons people choose from (FP-CM CM-R-012), plus the outcome for a report that finds nothing wrong.
REASON_CODES = ["spam", "harassment", "copyright", "harmful", "other", "no_violation"]
CONFIRMED = {"remove", "deny"}
KEY = re.compile(r"[A-Za-z0-9_-]{16,128}")


def policy_state():
    """`unset`, `misconfigured` or `configured` (web.policy_versions, the rule the stack validator also applies)."""
    return policy_versions.state(getattr(settings, "COMMENT_POLICY_VERSION", ""))


def policy_version():
    """The configured policy version, or None while it is unset or malformed (decisions then fail closed)."""
    value = getattr(settings, "COMMENT_POLICY_VERSION", "")
    return value if policy_versions.state(value) == policy_versions.CONFIGURED else None


def _uuid(value):
    return isinstance(value, str) and valid_id(value)


def _text(value, most):
    return isinstance(value, str) and len(value) <= most


def valid_queue(page, kind, cursor):
    try:
        if set(page) != {"items", "next_cursor"} or not isinstance(page["items"], list) or len(page["items"]) > 20:
            return False
        for item in page["items"]:
            target = item["target"]
            if (set(item) != QUEUE_FIELDS[kind] or set(target) != {"type", "id"} or target["type"] != "comment"
                    or not _uuid(target["id"]) or not _uuid(item["id"]) or not _uuid(item["video_id"])
                    or item["status"] not in STATUSES[kind] or not _text(item["created_at"], 64)
                    or not _text(item["reason"], 2000)
                    or kind == "reports" and not _text(item["details"], 2000)
                    or kind == "appeals" and not _uuid(item["decision_id"])):
                return False
        following = page["next_cursor"]
        return (following is None or bool(page["items"]) and page["items"][-1]["id"] == following
                and following != cursor)
    except (KeyError, TypeError, AttributeError):
        return False


def valid_context(context, report_id):
    try:
        comment, video, author = context["comment"], context["video"], context["comment"]["author"]
        gone = comment["state"] in ("removed", "deleted")
        return (set(context) == CONTEXT_FIELDS and context["report_id"] == str(report_id)
                and set(comment) == COMMENT_FIELDS and _uuid(comment["id"]) and _uuid(comment["video_id"])
                and (comment["parent_id"] is None or _uuid(comment["parent_id"]))
                and comment["state"] in ("published", "held", "removed", "deleted")
                and type(comment["version"]) is int and comment["version"] >= 1
                and type(comment["own"]) is bool
                and (comment["text"] is None if gone else _text(comment["text"], 500) and comment["text"] != "")
                and (author is None if gone else isinstance(author, dict)
                     and set(author) == {"public_account_id", "display_name", "avatar_asset_id"}
                     and _text(author["display_name"], 120))
                and set(video) == {"id", "title", "state"} and video["id"] == comment["video_id"]
                and _text(video["title"], 200) and _text(video["state"], 80)
                and context["author_standing"] in STANDINGS
                # Retained text stays withheld until the owner's retention policy authorizes it.
                and context["retained_text"] is None and context["retention_authorized"] is False
                and context["evidence_reference"] is None)
    except (KeyError, TypeError, AttributeError):
        return False


def valid_decision(result, video_id, action):
    return (isinstance(result, dict) and set(result) == {"id", "video_id", "action", "status"}
            and _uuid(result["id"]) and result["video_id"] == video_id and result["action"] == action
            and result["status"] == "applied")


def _intent(request, kind, target):
    return {"kind": "comment_" + kind, "target": str(target), "actor": request.admin_account["id"],
            "session": salted_hmac("admin-decision-session", request.session.session_key).hexdigest()}


def _sign(request, kind, target, **extra):
    return signing.dumps({**_intent(request, kind, target), "key": secrets.token_urlsafe(32), **extra},
                         salt="admin-comment-decision")


def _verify(request, kind, target):
    """The posted intent, checked against this reviewer, session, page and item; None when it does not match."""
    try:
        intent = signing.loads(request.POST.get("intent", ""), salt="admin-comment-decision", max_age=900)
        key = intent.pop("key")
        extra = {name: intent.pop(name) for name in ("video", "version") if name in intent}
        if intent != _intent(request, kind, target) or not isinstance(key, str) or not KEY.fullmatch(key) \
                or not _uuid(extra.get("video")):
            return None
        return key, extra
    except (signing.BadSignature, TypeError, AttributeError, KeyError):
        return None


def _query(request):
    if set(request.GET) - {"cursor", "status"} or any(len(request.GET.getlist(key)) != 1 for key in request.GET):
        return None
    cursor = request.GET.get("cursor")
    return cursor, request.GET.get("status", "open")


@views.privileged
@require_GET
def queue(request, kind):
    query = _query(request)
    if query is None:
        return views.error_page(request, status=400)
    cursor, status = query
    if cursor is not None and not valid_id(cursor) or status not in STATUSES[kind]:
        return views.error_page(request, status=400)
    values = {"target_type": "comment", **({"status": status} if status != "open" else {}),
              **({"cursor": cursor} if cursor else {})}
    answer, page = views._api(f"/moderation/{kind}?" + urlencode(values), token=request.gateway_token,
                              response_limit=262144)
    if answer != 200:
        return views._gateway_error(request, answer)
    if not valid_queue(page, kind, cursor):
        return views.error_page(request)
    items = page["items"]
    if kind == "appeals":
        # Each appeal row carries its own signed decision form: there is no separate appeal read.
        items = [{**item, "intent": _sign(request, "appeals", item["id"], video=item["video_id"])}
                 for item in items]
    return views._render(request, "comment_queue.html", {
        "title": "Comment " + kind, "kind": kind, "items": items, "statuses": STATUSES[kind],
        "selected_status": status, "appeal_actions": APPEAL_ACTIONS, "policy_ready": policy_version() is not None,
        "policy_state": policy_state(),
        "next_query": urlencode({"cursor": page["next_cursor"], "status": status}) if page["next_cursor"] else None})


def _read_context(request, report_id):
    answer, context = views._api(f"/moderation/reports/{report_id}/comment-context", token=request.gateway_token)
    if answer != 200:
        return answer, None
    return (200, context) if valid_context(context, report_id) else (503, None)


@views.privileged
def report(request, target_id):
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    if request.GET:
        return views.error_page(request, status=400)
    policy = policy_version()
    if request.method == "POST":
        verified = _verify(request, "reports", target_id)
        action, reason_code = request.POST.get("action", ""), request.POST.get("reason_code", "")
        if (verified is None or policy is None or action not in REPORT_ACTIONS or reason_code not in REASON_CODES
                or type(verified[1].get("version")) is not int):
            return views.error_page(request, status=400)
        key, extra = verified
        if action in CONFIRMED and request.POST.get("confirmed") != "1":
            return views._render(request, "comment_confirm.html", {
                "title": "Confirm your decision", "action": action, "action_label": REPORT_ACTIONS[action],
                "reason_code": reason_code, "intent": request.POST["intent"], "target_id": target_id,
                "back": reverse("comment-report", args=[target_id])})
        answer, result = views._api(f"/moderation/reports/{target_id}/decisions", method="POST",
                                    token=request.gateway_token, idempotency_key=key,
                                    data={"action": action, "reason_code": reason_code, "policy_version": policy,
                                          "version": extra["version"]})
        if answer not in (200, 201):
            return views._gateway_error(request, answer)
        if not valid_decision(result, extra["video"], action):
            return views.error_page(request)
        return views._render(request, "comment_result.html", {
            "title": "Decision recorded", "message": REPORT_ACTIONS[action] + ": recorded and audited.",
            "back": reverse("comment-reports")})
    answer, context = _read_context(request, target_id)
    if answer != 200:
        return views._gateway_error(request, answer)
    comment = context["comment"]
    return views._render(request, "comment_report.html", {
        "title": "Comment report", "context": context, "comment": comment, "actions": REPORT_ACTIONS,
        "reason_codes": REASON_CODES, "policy": policy, "policy_state": policy_state(),
        "intent": _sign(request, "reports", target_id, video=comment["video_id"], version=comment["version"])})


@views.privileged
def appeal(request, target_id):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    if request.GET:
        return views.error_page(request, status=400)
    verified = _verify(request, "appeals", target_id)
    action, reason = request.POST.get("action", ""), request.POST.get("reason", "")
    if (verified is None or policy_version() is None or action not in APPEAL_ACTIONS
            or not 10 <= len(reason.strip()) <= len(reason) <= 2000):
        return views.error_page(request, status=400)
    key, extra = verified
    if action in CONFIRMED and request.POST.get("confirmed") != "1":
        return views._render(request, "comment_confirm.html", {
            "title": "Confirm your decision", "action": action, "action_label": APPEAL_ACTIONS[action],
            "reason": reason.strip(), "intent": request.POST["intent"], "target_id": target_id,
            "back": reverse("comment-appeals")})
    answer, result = views._api(f"/moderation/appeals/{target_id}/decisions", method="POST",
                                token=request.gateway_token, idempotency_key=key,
                                data={"action": action, "reason": reason.strip()})
    if answer not in (200, 201):
        return views._gateway_error(request, answer)
    if not valid_decision(result, extra["video"], action):
        return views.error_page(request)
    return views._render(request, "comment_result.html", {
        "title": "Decision recorded", "message": APPEAL_ACTIONS[action] + ": recorded and audited.",
        "back": reverse("comment-appeals")})
