from django.db import connection
from .models import AuditDelivery, SecurityEvent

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
    "account.privacy_export_reapplied",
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


def record(kind, actor_id=None):
    if kind not in KINDS or not connection.in_atomic_block:
        raise RuntimeError("Security events require a known kind and owning transaction")
    event = SecurityEvent.objects.create(kind=kind, actor_id=actor_id)
    AuditDelivery.objects.create(event=event)
    return event

