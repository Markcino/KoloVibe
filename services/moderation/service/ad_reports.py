"""FP-GA "Report this ad" (GA-R-011, Apple 2.5.18; audit BE-14) in the existing report pipeline.

A Google network ad has no KoloVibe owner: Advertising's direct-sponsorship decisions do not apply to it (DOC-205
`google_network_boundary`). The report is a Moderation `Report` with `target_type="google_ad"` (DOC-205
P2ReportTarget), holding the SDK response id (null when the SDK genuinely gave none, never user-entered), the
placement id, the platform and the format: nothing else about the ad, the device or the person's ad data. The report
is unverified evidence for triage. It removes nothing, sanctions nobody and moves no money or points; the app hides
the ad for the reporter on its own.

The reporter's own account is the only actor. One open report per reporter per SDK response id; the same idempotency
key returns the same report. Each account may file at most `MODERATION_AD_REPORTS_PER_DAY` ad reports in any rolling
24 hours. That number is an owner value with no default: until it is configured, intake answers 503
`policy_unavailable` (fails closed). Reports, appeals and decisions of other targets never see these rows, because
every existing query filters on its own target type.
"""
import re
from datetime import timedelta
from uuid import uuid5

from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.http import JsonResponse
from django.utils import timezone

from .models import Report
from .security_audit import record as audit_record

TARGET = "google_ad"
TARGET_FIELDS = {"type", "response_id", "placement_id", "platform", "format"}
REASONS = {"spam", "harassment", "copyright", "harmful", "other"}
PLATFORMS, FORMATS = {"android", "ios"}, {"banner", "native"}
PLACEMENT = re.compile(r"[a-z][a-z0-9_]{0,79}")
KEY = re.compile(r"[A-Za-z0-9_-]{16,128}")
WINDOW = timedelta(hours=24)


def _error(status, code, detail="Ad report refused"):
    return JsonResponse({"detail": detail, "code": code}, status=status)


def daily_limit():
    """The owner's per-account cap, or None when it is not configured (intake then fails closed)."""
    value = getattr(settings, "MODERATION_AD_REPORTS_PER_DAY", None)
    return value if type(value) is int and value >= 1 else None


def _target(value):
    if not isinstance(value, dict) or set(value) != TARGET_FIELDS or value["type"] != TARGET:
        raise ValueError("Invalid ad target")
    response_id = value["response_id"]
    if response_id is not None and (not isinstance(response_id, str) or not 1 <= len(response_id) <= 256
                                    or not response_id.isprintable() or response_id != response_id.strip()):
        raise ValueError("Invalid response id")
    placement = value["placement_id"]
    if not isinstance(placement, str) or not PLACEMENT.fullmatch(placement):
        raise ValueError("Invalid placement id")
    if value["platform"] not in PLATFORMS or value["format"] not in FORMATS:
        raise ValueError("Invalid platform or format")
    return {"ad_response_id": response_id, "ad_placement_id": placement, "ad_platform": value["platform"],
            "ad_format": value["format"]}


def report_view(report):
    """P2ReportViewVNext. A Google ad has no KoloVibe id, so the target id is the report's own id; the response id is
    private report evidence and never leaves Moderation in an answer."""
    return {"id": str(report.id), "target": {"type": TARGET, "id": str(report.id)}, "status": report.status,
            "created_at": report.created_at.isoformat()}


def _same(report, fields, reason, details):
    return (report.target_type == TARGET and report.reason == reason and report.details == details
            and all(getattr(report, name) == value for name, value in fields.items()))


def _lock(actor):
    """Serialize one account's ad reports so the rolling cap holds under concurrency (PostgreSQL)."""
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", [f"moderation-ad-report:{actor}"])


def report(actor, data):
    if not (settings.ENVIRONMENT == "local" or "ad_reports" in getattr(settings, "STAGING_CAPABILITIES", ())):
        return _error(404, "not_found", "Not found")
    fields = _target(data["target"])
    reason, details = data["reason"], data.get("details", "")
    if reason not in REASONS:
        raise ValueError("Invalid report reason")
    if not isinstance(details, str) or len(details) > 2000:
        raise ValueError("Invalid text")
    details = details.strip()
    if not isinstance(data["key"], str) or not KEY.fullmatch(data["key"]):
        raise ValueError("Invalid idempotency key")
    report_id = uuid5(actor, "google-ad-report:" + data["key"])
    existing = Report.objects.filter(pk=report_id).first()
    if existing is not None:
        if not _same(existing, fields, reason, details):
            return _error(409, "idempotency_conflict")
        return JsonResponse(report_view(existing), status=202)
    limit = daily_limit()
    if limit is None:
        return _error(503, "policy_unavailable", "Ad reports are not configured")
    try:
        with transaction.atomic():
            _lock(actor)
            if fields["ad_response_id"] is not None and Report.objects.filter(
                    reporter_id=actor, target_type=TARGET, status="open",
                    ad_response_id=fields["ad_response_id"]).exists():
                return _error(409, "already_reported")
            recent = Report.objects.filter(reporter_id=actor, target_type=TARGET,
                                           created_at__gte=timezone.now() - WINDOW).count()
            if recent >= limit:
                return _error(429, "rate_limited", "Too many ad reports")
            created = Report.objects.create(id=report_id, reporter_id=actor, target_type=TARGET, reason=reason,
                                            details=details, **fields)
            audit_record("moderation.report_created", actor, "report", created.id)
    except IntegrityError:
        existing = Report.objects.filter(pk=report_id).first()
        if existing is not None and _same(existing, fields, reason, details):
            return JsonResponse(report_view(existing), status=202)
        return _error(409, "already_reported")
    return JsonResponse(report_view(created), status=202)
