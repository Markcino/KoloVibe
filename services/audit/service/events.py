import hashlib
import json
import logging
import uuid
from datetime import datetime

from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from .models import SecurityEvent

logger = logging.getLogger(__name__)
KINDS = {
    "moderator.invitation_created", "moderator.invitation_listed", "moderator.invitation_revoked",
    "moderator.invitation_setup_started", "moderator.invitation_accepted",
    "moderator.invitation_denied", "moderator.invitation_failed", "moderator.invitation_throttled",
    "account.administrator_role_granted", "account.creator_candidate_looked_up",
    "account.creator_role_granted",
    "account.registered", "account.registration_attempt_existing", "account.verified", "account.verification_resent",
    "account.password_reset_code_failed", "account.password_reset_throttled", "account.verification_code_failed", "account.verification_throttled",
    "account.password_reset_requested", "account.password_reset", "account.password_changed",
    "account.profile_updated", "account.preferences_updated", "account.privacy_request_received",
    "account.privacy_lifecycle_started", "account.privacy_recovery_succeeded",
    "account.privacy_recovery_denied", "account.privacy_lifecycle_cancelled",
    "account.reauthenticated", "account.reauthentication_failed", "account.reauthentication_throttled",
    "account.step_up_issued", "account.step_up_consumed", "account.step_up_rejected",
    "account.event_replay_started", "account.event_replay_completed", "account.event_replay_refused",
    "account.legal_accepted", "account.marketing_consent_changed", "account.consent_changed",
    "account.privacy_requests_listed", "account.privacy_review_started", "account.privacy_request_declined",
    "account.privacy_deletion_approved", "account.privacy_hold_placed", "account.privacy_hold_released",
    "account.privacy_review_denied", "account.deactivated", "account.privacy_erasure_confirmed",
    "account.privacy_erasure_completed", "account.privacy_erasure_reapplied",
    "account.privacy_completion_notice_failed", "account.privacy_completion_notice_queued", "account.privacy_completion_notice_sent", "account.privacy_completion_notice_withheld",
    "account.privacy_access_approved", "account.privacy_export_part_received", "account.privacy_export_ready",
    "account.privacy_export_retrieved", "account.privacy_export_denied", "account.privacy_export_purged",
    "account.privacy_erasure_recovered",
    "account.notification_admin_denied", "account.notification_metrics_read", "account.notification_control_changed",
    "account.standing_read", "account.standing_read_denied",
    "account.profile_photo_submitted", "account.profile_photo_removed", "account.profile_photo_approved",
    "account.profile_photo_rejected",
    "login.failed", "login.throttled",
    "login.succeeded", "mfa.challenge", "mfa.failed", "mfa.enrolled",
    "mfa.succeeded", "mfa.recovery_used", "session.rotated", "session.replay",
    "session.revoked", "session.listed",
}

PRODUCER_KINDS = {
    "identity": KINDS,
    "moderation": {"moderation.report_created", "moderation.appeal_created", "moderation.decision_recorded",
                   "moderation.decision_applied", "moderation.decision_conflicted", "moderation.assignment_denied", "moderation.assignment_changed", "moderation.reviewer_read", "moderation.preview_read", "moderation.totals_read", "moderation.fraud_scope_read", "moderation.counter_notice_created", "moderation.copyright_status_read",
                   "moderation.rights_holder_verified", "moderation.rights_holder_revoked"},
    "creators": {"creator.invited", "creator.invitation_revoked", "creator.application_submitted", "creator.approved", "creator.rejected",
                 "creator.profile_updated", "creator.restricted", "creator.suspended", "creator.restored",
                 "creator.warned", "creator.restriction_appealed", "creator.restriction_appeal_decided"},
    "content": {"video.created", "video.updated", "video.upload_intent_created", "video.upload_completed",
                "video.processing_succeeded", "video.processing_failed", "video.deleted", "video.published",
                "video.unpublished", "video.moderated", "video.edit_submitted", "video.edit_withdrawn",
                "video.edit_approved", "video.edit_rejected"},
    "business": {"business.registered", "business.membership_granted", "business.membership_revoked",
                 "business.invitation_created", "business.invitation_redeemed", "business.invitation_revoked",
                 "business.registration_grant_changed", "business.reviewer_grant_changed",
                 "business.verification_submitted", "business.verification_responded",
                 "business.verification_claimed", "business.verification_decided",
                 "business.verification_queue_read", "business.verification_case_read",
                 "business.profile_edited", "business.profile_submitted", "business.profile_applied",
                 "business.profile_decided", "business.profile_queue_read", "business.profile_revision_read",
                 "business.hours_replaced", "business.category_changed",
                 "business.listing_published", "business.listing_unpublished", "business.inquiry_created",
                 "business.inquiry_closed", "business.inquiry_blocked", "business.inquiry_confirmed",
                 "business.review_created", "business.review_held", "business.review_edited",
                 "business.review_withdrawn", "business.review_invitation_created",
                 "business.review_invitation_revoked", "business.review_responded", "business.report_created",
                 "business.report_decided", "business.report_queue_read", "business.report_case_read",
                 "business.transfer_offered", "business.transfer_accepted", "business.transfer_cancelled", "business.transfer_completed", "business.transfer_lapsed", "business.closed", "business.reopened", "business.inquiries_purged"},
    "points": {"points.awarded", "points.withheld", "points.reversed", "points.adjusted", "points.review_read", "points.review_denied"},
    "events": {"events.grant_created", "events.grant_list_read", "events.grant_revoked",
               "events.invitation_created", "events.invitation_redeemed", "events.invitation_revoked",
               "events.membership_granted", "events.membership_removed", "events.membership_role_changed",
               "events.organizer_closed", "events.organizer_registered", "events.organizer_updated",
               "events.organizer_restored", "events.organizer_restricted", "events.organizer_suspended",
               "events.verification_case_read", "events.verification_claimed", "events.verification_decided",
               "events.verification_queue_read", "events.verification_responded", "events.verification_submitted",
               "events.venue_created", "events.venue_updated", "events.event_created", "events.event_updated",
               "events.event_submitted", "events.event_withdrawn", "events.event_published",
               "events.event_unpublished", "events.event_review_queue_read", "events.event_review_case_read",
               "events.event_review_claimed", "events.event_review_decided",
               "events.event_cancelled", "events.event_cancelled_by_staff", "events.event_suspended",
               "events.event_restored",
               "events.ticket_type_created", "events.ticket_type_updated", "events.ticket_type_paused",
               "events.reservation_created", "events.reservation_released", "events.order_created",
               "events.order_cancelled", "events.checkin_staff_assigned", "events.checkin_staff_removed",
               "events.checkin_admitted", "events.checkin_refused",
               "events.ticket_credential_reissued", "events.ticket_revoked", "events.ticket_case_read",
               "events.refund_case_read", "events.refund_claimed", "events.refund_decided",
               "events.refund_queue_read", "events.refund_requested", "events.refund_terms_set",
               "events.dispute_opened", "events.dispute_queue_read", "events.dispute_case_read",
               "events.dispute_claimed", "events.dispute_decided",
               "events.refund_delivery_failed", "events.refund_delivery_requeued", "events.grant_bootstrapped"},
    "advertising": {"advertising.advertiser_closed", "advertising.advertiser_registered",
                    "advertising.campaign_cancelled", "advertising.campaign_created",
                    "advertising.campaign_review_case_read", "advertising.campaign_review_claimed",
                    "advertising.campaign_review_decided", "advertising.campaign_review_queue_read",
                    "advertising.campaign_rate_set", "advertising.campaign_restored",
                    "advertising.campaign_submitted",
                    "advertising.campaign_suspended", "advertising.campaign_updated",
                    "advertising.creative_appeal_decided", "advertising.creative_appeal_filed",
                    "advertising.creative_created", "advertising.creative_review_case_read",
                    "advertising.creative_review_claimed", "advertising.creative_review_decided",
                    "advertising.creative_review_queue_read", "advertising.creative_submitted",
                    "advertising.creative_version_created",
                    "advertising.fraud_case_read", "advertising.fraud_queue_read",
                    "advertising.advertiser_restored", "advertising.advertiser_suspended",
                    "advertising.advertiser_updated", "advertising.grant_created",
                    "advertising.grant_list_read", "advertising.grant_revoked",
                    "advertising.invitation_created", "advertising.invitation_redeemed",
                    "advertising.invitation_revoked", "advertising.membership_granted",
                    "advertising.membership_removed", "advertising.membership_role_changed",
                    "advertising.verification_case_read", "advertising.verification_claimed",
                    "advertising.verification_decided", "advertising.verification_queue_read",
                    "advertising.verification_responded", "advertising.verification_submitted"},
}
SUBJECT_TYPES = {"account", "creator", "video", "report", "appeal", "moderation_action", "points_entry", "business",
                 "organizer", "advertiser", "profile_photo"}



@require_POST
def ingest(request):
    producer = getattr(request, "service_caller", None)
    if producer not in PRODUCER_KINDS:
        logger.warning("Rejected unauthorized security event publisher")
        return JsonResponse({"detail": "Forbidden"}, status=403)
    try:
        if len(request.body) > 2048:
            raise ValueError("Oversized event")
        data = json.loads(request.body)
        required = {"id", "actor_id", "kind", "occurred_at"}
        if not isinstance(data, dict) or not required <= set(data) or set(data) - required - {"subject_type", "subject_id"}:
            raise ValueError("Invalid event")
        if (not all(isinstance(data[key], str) for key in ("id", "kind", "occurred_at"))
                or (data["actor_id"] is not None and not isinstance(data["actor_id"], str))):
            raise ValueError("Invalid event types")
        event_id = uuid.UUID(data["id"])
        actor = uuid.UUID(data["actor_id"]) if data["actor_id"] is not None else None
        stamp = datetime.fromisoformat(data["occurred_at"])
        if stamp.tzinfo is None or data["kind"] not in PRODUCER_KINDS[producer]:
            raise ValueError("Invalid event")
        subject_type, raw_subject = data.get("subject_type"), data.get("subject_id")
        if (subject_type is None) != (raw_subject is None):
            raise ValueError("Subject fields must be paired")
        if subject_type is not None and (not isinstance(subject_type, str) or subject_type not in SUBJECT_TYPES
                                         or not isinstance(raw_subject, str)):
            raise ValueError("Invalid subject")
        subject_id = uuid.UUID(raw_subject) if raw_subject is not None else None
        digest = hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    except (ValueError, TypeError, KeyError, UnicodeError):
        logger.warning("Rejected malformed security event")
        return JsonResponse({"detail": "Invalid event"}, status=400)
    with transaction.atomic():
        event, created = SecurityEvent.objects.get_or_create(
            id=event_id, defaults={"actor_id": actor, "kind": data["kind"],
                                  "occurred_at": stamp, "payload_digest": digest, "producer": producer,
                                  "subject_type": subject_type, "subject_id": subject_id})
        if event.payload_digest != digest or event.producer != producer:
            logger.error("Security event identifier collision")
            return JsonResponse({"detail": "Event conflict"}, status=409)
    return JsonResponse({"status": "ok"}, status=201 if created else 200)

