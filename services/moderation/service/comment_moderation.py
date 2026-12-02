"""FP-CM comment moderation (CM-R-012 to CM-R-014) in the existing report, decision and appeal workflow.

Engagement owns comments and is the only place their state changes; Moderation owns reports, decisions and appeals
and reaches Engagement through one signed door (`/internal/moderation/comments/<id>`). Every decision is recorded
before Engagement applies it, so a lost answer is replayed with the same decision id and applied once.

Legacy video flows never see comment reports: the video report queue, "my reports", report detail and the video
report decision all filter on `target_type="video"`.
"""
import json
import re
from urllib.error import HTTPError
from uuid import UUID, uuid5

from django.conf import settings
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone

from .internal_client import signed_internal_request
from .models import CommentAppeal, CommentDecision, ModeratorAssignment, Report
from .security_audit import record as audit_record

REASONS = {"spam", "harassment", "copyright", "harmful", "other"}
REVIEW_ACTIONS = {"dismiss", "hide", "remove", "restore"}
APPEAL_ACTIONS = {"deny", "restore"}
CODE = re.compile(r"[a-z][a-z0-9_]{0,79}")
UUIDS = re.compile(r"[A-Za-z0-9_-]{16,128}")


class EngagementUnavailable(Exception):
    pass


class Refused(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status, self.code = status, code


def _error(status, code, detail="Comment moderation request refused"):
    return JsonResponse({"detail": detail, "code": code}, status=status)


def auto_hide_threshold():
    """CM-R-013 (CM-D1 approved value 3): distinct reporters before a comment is hidden pending review."""
    value = getattr(settings, "COMMENTS_AUTO_HIDE_REPORTS", 3)
    if type(value) is not int or value < 1:
        raise EngagementUnavailable  # misconfiguration fails closed
    return value


def engagement(comment_id, operation, data):
    """One call to Engagement. A 404 or 409 refusal is returned as Refused; anything else is unavailable."""
    try:
        with signed_internal_request("engagement", f"/internal/moderation/comments/{comment_id}", method="POST",
                                     timeout=3, payload=json.dumps({"operation": operation, "data": data},
                                                                   separators=(",", ":")).encode()) as response:
            raw = response.read(65537)
            if response.status != 200 or len(raw) > 65536:
                raise ValueError
            body = json.loads(raw)
            if not isinstance(body, dict):
                raise ValueError
            return body
    except HTTPError as error:
        with error:
            if error.code in (404, 409):
                try:
                    code = json.loads(error.read(1025)).get("code")
                except (OSError, ValueError, AttributeError):
                    code = None
                raise Refused(error.code, code if isinstance(code, str) and CODE.fullmatch(code) else "refused")
    except (OSError, ValueError, TypeError, AttributeError, RuntimeError):
        pass
    raise EngagementUnavailable


def _key(value):
    if not isinstance(value, str) or not UUIDS.fullmatch(value):
        raise ValueError("Invalid idempotency key")
    return value


def _text(value, minimum=0):
    if not isinstance(value, str) or len(value) > 2000 or not minimum <= len(value.strip()):
        raise ValueError("Invalid text")
    return value.strip()


def report_view(report, *, reviewer=False):
    """P2ReportViewVNext for the reporter; a reviewer also sees the comment's video and the reporter's text."""
    data = {"id": str(report.id), "target": {"type": "comment", "id": str(report.comment_id)},
            "status": report.status, "created_at": report.created_at.isoformat()}
    if reviewer:
        data.update(video_id=str(report.video_id), reason=report.reason, details=report.details)
    return data


def appeal_view(appeal, *, reviewer=False):
    data = {"id": str(appeal.id), "target": {"type": "comment", "id": str(appeal.removal.comment_id)},
            "decision_id": str(appeal.removal_id), "status": appeal.status,
            "created_at": appeal.created_at.isoformat()}
    if reviewer:
        data.update(video_id=str(appeal.removal.video_id), reason=appeal.reason)
    return data


# ---------------------------------------------------------------- reporting and the threshold


def report(actor, data, email_verified):
    """CM-R-012: one open report per reporter per comment, only on a comment the reporter can see now; distinct
    verified reporters reaching the threshold hide the comment pending review (CM-R-013), never delete it."""
    if not email_verified:
        return _error(403, "verified_email_required")
    comment_id = UUID(data["comment_id"])
    reason, details = data["reason"], _text(data.get("details", ""))
    if reason not in REASONS:
        raise ValueError("Invalid report reason")
    report_id = uuid5(actor, "comment-report:" + _key(data["key"]))
    existing = Report.objects.filter(pk=report_id).first()
    if existing is not None:
        if (existing.target_type, existing.comment_id, existing.reason, existing.details) != (
                "comment", comment_id, reason, details):
            return _error(409, "idempotency_conflict")
        return JsonResponse(report_view(existing), status=202)
    if Report.objects.filter(comment_id=comment_id, reporter_id=actor, status="open", target_type="comment").exists():
        return _error(409, "already_reported")
    target = engagement(comment_id, "reportable", {"reporter_account_id": str(actor)})
    video_id = UUID(target["video_id"])
    try:
        with transaction.atomic():
            created = Report.objects.create(id=report_id, video_id=video_id, comment_id=comment_id,
                                            target_type="comment", reporter_id=actor, reason=reason, details=details)
            audit_record("moderation.report_created", actor, "report", created.id)
    except IntegrityError:
        return _error(409, "already_reported")
    _threshold(created, actor)
    return JsonResponse(report_view(created), status=202)


def _threshold(report_row, actor):
    reporters = (Report.objects.filter(comment_id=report_row.comment_id, target_type="comment", status="open")
                 .values("reporter_id").distinct().count())
    if reporters < auto_hide_threshold():
        return
    # One auto-hide per comment and open-report episode: the id is derived from the comment and the oldest open report.
    first = Report.objects.filter(comment_id=report_row.comment_id, target_type="comment",
                                  status="open").order_by("created_at", "id").first()
    decision_id = uuid5(report_row.comment_id, f"auto-hide:{first.id}")
    with transaction.atomic():
        decision, created = CommentDecision.objects.get_or_create(pk=decision_id, defaults={
            "comment_id": report_row.comment_id, "video_id": report_row.video_id, "report": first,
            "reviewer_id": actor, "action": "auto_hide", "reason_code": "report_threshold",
            "policy_version": f"auto_hide_{auto_hide_threshold()}"})
        if created:
            audit_record("moderation.decision_recorded", actor, "moderation_action", decision.id)
    _apply(decision, actor, {"action": "hide"})


def _apply(decision, actor, command):
    """Apply a recorded decision through Engagement once; a refusal marks it conflicted."""
    if decision.status != "pending":
        return decision
    try:
        answer = engagement(decision.comment_id, "apply", {"decision_id": str(decision.id), **command})
        applied = answer.get("applied") is True and type(answer.get("version")) is int
        if not applied:
            raise EngagementUnavailable
    except Refused:
        applied = False
    with transaction.atomic():
        decision = CommentDecision.objects.select_for_update().get(pk=decision.pk)
        if decision.status == "pending":
            decision.status, decision.finished_at = ("applied" if applied else "conflict"), timezone.now()
            decision.save(update_fields=["status", "finished_at"])
            audit_record("moderation.decision_applied" if applied else "moderation.decision_conflicted", actor,
                         "moderation_action", decision.id)
            if applied and decision.report_id and decision.action != "auto_hide":
                # The decision closes every open report on the comment: one review answers them all.
                Report.objects.filter(comment_id=decision.comment_id, target_type="comment", status="open").update(
                    status="dismissed" if decision.action == "dismiss" else "resolved")
            if decision.appeal_id:
                CommentAppeal.objects.filter(pk=decision.appeal_id).update(
                    status="restored" if applied and decision.action == "restore" else
                    "denied" if applied else "open")
    return decision


# ---------------------------------------------------------------- reviewer reads and decisions


def _assigned(actor, role, scope, target):
    return role == "administrator" or ModeratorAssignment.objects.filter(
        moderator_id=actor, queue_scope=scope, target_id=target, active=True).exists()


def _denied(actor):
    with transaction.atomic():
        audit_record("moderation.assignment_denied", actor, "account", actor)
    return _error(403, "assignment_required", "Assigned resource required")


def queue(operation, actor, role, data):
    """The existing report and appeal queues, filtered to comments (CM-R-020 "filter by target type")."""
    statuses = {"reports": {"open", "resolved", "dismissed"}, "appeals": {"open", "denied", "restored"}}[operation]
    status = data.get("status") or "open"
    if status not in statuses:
        raise ValueError("Unsupported status")
    if operation == "reports":
        rows = Report.objects.filter(target_type="comment", status=status)
        render = report_view
    else:
        rows = CommentAppeal.objects.select_related("removal").filter(status=status)
        render = appeal_view
    if role == "moderator":
        ids = ModeratorAssignment.objects.filter(moderator_id=actor, queue_scope=operation, active=True)
        if not ids.exists():
            return _denied(actor)
        rows = rows.filter(pk__in=ids.values("target_id"))
    if data.get("cursor") is not None:
        rows = rows.filter(id__gt=UUID(data["cursor"]))
    page = list(rows.order_by("id")[:21])
    items = [render(row, reviewer=True) for row in page[:20]]
    return JsonResponse({"items": items, "next_cursor": items[-1]["id"] if len(page) > 20 else None})


def context(actor, role, data):
    """CM-R-020 comment context (P2CommentModerationContext) for a report the reviewer is assigned to. The text is
    shown because a reviewer must judge it. Retained earlier texts need the owner's retention policy, so they stay
    withheld (fail closed). `author_account_id` is for the Gateway only, which turns it into `author_standing` through
    Identity and Creators and drops it; the reviewer never sees the author's account."""
    from .workflow import _content

    report_id = UUID(data["target_id"])
    if not _assigned(actor, role, "reports", report_id):
        return _denied(actor)
    item = Report.objects.filter(pk=report_id, target_type="comment").first()
    if item is None:
        return _error(404, "not_found", "Resource unavailable")
    with transaction.atomic():
        audit_record("moderation.reviewer_read", actor, "report", item.id)
    comment = engagement(item.comment_id, "read", {})
    author = engagement(item.comment_id, "author", {}).get("author_account_id")
    if author is not None:
        author = str(UUID(author))
    detail = _content("detail", {"video_id": str(item.video_id)})
    # A video that is gone keeps the case reviewable; its title is no longer available.
    video = ({"id": str(item.video_id), "title": "", "state": "unavailable"} if detail is None else
             {"id": detail["id"], "title": detail["title"], "state": detail["state"]})
    return JsonResponse({"report_id": str(item.id), "comment": comment, "video": video,
                         "author_account_id": author, "retained_text": None, "retention_authorized": False,
                         "evidence_reference": None})


def decide(actor, role, data):
    """CM-R-014: hide, remove, restore or dismiss, with a reason code and policy version, audited."""
    report_id, action = UUID(data["target_id"]), data["action"]
    reason_code, policy = data["reason_code"], data["policy_version"]
    version = data["version"]
    if (action not in REVIEW_ACTIONS or not isinstance(reason_code, str) or not CODE.fullmatch(reason_code)
            or not isinstance(policy, str) or not CODE.fullmatch(policy) or type(version) is not int or version < 1):
        raise ValueError("Invalid decision")
    decision_id = uuid5(actor, "comment-decision:" + _key(data["key"]))
    with transaction.atomic():
        if not _assigned(actor, role, "reports", report_id):
            return _denied(actor)
        decision = CommentDecision.objects.select_for_update().filter(pk=decision_id).first()
        if decision is not None:
            if (decision.report_id, decision.action, decision.reason_code, decision.policy_version,
                    decision.comment_version) != (report_id, action, reason_code, policy, version):
                return _error(409, "idempotency_conflict")
        else:
            item = Report.objects.select_for_update().filter(pk=report_id, target_type="comment").first()
            if item is None:
                return _error(404, "not_found", "Report not found")
            if item.status != "open":
                return _error(409, "report_closed", "Report is already closed")
            restores = None
            if action == "restore":
                restores = (CommentDecision.objects.filter(comment_id=item.comment_id, action="remove",
                                                           status="applied").order_by("-finished_at").first())
                if restores is None:
                    return _error(409, "decision_not_current", "Nothing to restore")
            decision = CommentDecision.objects.create(
                id=decision_id, comment_id=item.comment_id, video_id=item.video_id, report=item, reviewer_id=actor,
                action=action, reason_code=reason_code, policy_version=policy, comment_version=version)
            audit_record("moderation.decision_recorded", actor, "moderation_action", decision.id)
    command = _command(decision)
    if isinstance(command, JsonResponse):
        return command
    decision = _apply(decision, actor, command)
    if decision.status != "applied":
        return _error(409, "comment_changed", "Comment changed before the decision was applied")
    # The existing decision receipt shape, so reviewer clients read one form for every target.
    return JsonResponse({"id": str(decision.id), "video_id": str(decision.video_id), "action": decision.action,
                         "status": decision.status})


def _command(decision):
    if decision.action == "dismiss":
        return {"action": "unhide", "version": decision.comment_version}
    if decision.action == "restore":
        restores = (CommentDecision.objects.filter(comment_id=decision.comment_id, action="remove", status="applied",
                                                   created_at__lt=decision.created_at)
                    .order_by("-finished_at").first())
        if restores is None:
            return _error(409, "decision_not_current", "Nothing to restore")
        return {"action": "restore", "restores": str(restores.id)}
    return {"action": decision.action, "version": decision.comment_version}


# ---------------------------------------------------------------- appeals


def appeal(actor, data):
    """The author appeals a platform removal once (creator removals are not appealable, CM-D3)."""
    comment_id, decision_id, reason = UUID(data["comment_id"]), UUID(data["decision_id"]), _text(data["reason"], 10)
    removal = CommentDecision.objects.filter(pk=decision_id, comment_id=comment_id, action="remove",
                                             status="applied").first()
    if removal is None:
        return _error(404, "not_found", "Decision not found")
    engagement(comment_id, "appealable", {"account_id": str(actor), "decision_id": str(decision_id)})
    with transaction.atomic():
        item, created = CommentAppeal.objects.get_or_create(removal=removal, defaults={
            "appellant_id": actor, "reason": reason})
        if created:
            audit_record("moderation.appeal_created", actor, "appeal", item.id)
    if item.appellant_id != actor or item.reason != reason:
        return _error(409, "already_appealed", "An appeal already exists for this decision")
    return JsonResponse(appeal_view(item), status=201 if created else 200)


def decide_appeal(actor, role, data):
    """A different reviewer from the one who removed the comment decides the appeal (existing rule)."""
    appeal_id, action = UUID(data["target_id"]), data["action"]
    reason = _text(data["reason"], 10)
    if action not in APPEAL_ACTIONS:
        raise ValueError("Invalid appeal decision")
    decision_id = uuid5(actor, "comment-appeal-decision:" + _key(data["key"]))
    with transaction.atomic():
        if not _assigned(actor, role, "appeals", appeal_id):
            return _denied(actor)
        item = CommentAppeal.objects.select_for_update().select_related("removal").filter(pk=appeal_id).first()
        if item is None:
            return _error(404, "not_found", "Appeal not found")
        if actor in (item.removal.reviewer_id, item.appellant_id):
            return _error(403, "independent_reviewer_required", "Independent appeal reviewer required")
        decision = CommentDecision.objects.filter(pk=decision_id).first()
        if decision is None:
            if item.status != "open":
                return _error(409, "appeal_closed", "Appeal is already closed")
            decision = CommentDecision.objects.create(
                id=decision_id, comment_id=item.removal.comment_id, video_id=item.removal.video_id, appeal=item,
                reviewer_id=actor, action="restore" if action == "restore" else "dismiss",
                reason_code="appeal_upheld" if action == "restore" else "appeal_denied",
                policy_version=item.removal.policy_version)
            audit_record("moderation.decision_recorded", actor, "moderation_action", decision.id)
        elif decision.appeal_id != item.id or decision.action != ("restore" if action == "restore" else "dismiss"):
            return _error(409, "idempotency_conflict")
    if decision.action == "dismiss":
        # A denied appeal changes nothing in Engagement.
        with transaction.atomic():
            decision = CommentDecision.objects.select_for_update().get(pk=decision.pk)
            if decision.status == "pending":
                decision.status, decision.finished_at = "applied", timezone.now()
                decision.save(update_fields=["status", "finished_at"])
                audit_record("moderation.decision_applied", actor, "moderation_action", decision.id)
                CommentAppeal.objects.filter(pk=item.id).update(status="denied")
    else:
        decision = _apply(decision, actor, {"action": "restore", "restores": str(item.removal_id)})
    if decision.status != "applied":
        return _error(409, "comment_changed", "Comment changed before the decision was applied")
    return JsonResponse({"id": str(decision.id), "video_id": str(decision.video_id), "action": action,
                         "status": decision.status})
