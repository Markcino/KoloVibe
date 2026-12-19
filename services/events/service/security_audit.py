"""Transactional audit evidence, delivered separately (pattern: Business, Moderation). Identifiers and decisions only."""
from django.db import connection

from .models import AuditDelivery, AuditEvent

KINDS = {"events.organizer_registered", "events.organizer_updated", "events.organizer_closed",
         "events.membership_granted", "events.membership_role_changed", "events.membership_removed",
         "events.invitation_created", "events.invitation_revoked", "events.invitation_redeemed",
         "events.grant_created", "events.grant_revoked", "events.grant_list_read",
         "events.verification_submitted", "events.verification_responded", "events.verification_queue_read",
         "events.verification_case_read", "events.verification_claimed", "events.verification_decided",
         "events.organizer_restricted", "events.organizer_suspended", "events.organizer_restored",
         "events.venue_created", "events.venue_updated", "events.event_created", "events.event_updated",
         "events.event_submitted", "events.event_withdrawn", "events.event_published",
         "events.event_unpublished", "events.event_review_queue_read", "events.event_review_case_read",
         "events.event_review_claimed", "events.event_review_decided",
         "events.event_cancelled", "events.event_cancelled_by_staff", "events.event_suspended", "events.event_restored",
         "events.ticket_type_created", "events.ticket_type_updated", "events.ticket_type_paused",
         "events.reservation_created", "events.reservation_released", "events.order_created",
         "events.order_cancelled", "events.checkin_staff_assigned", "events.checkin_staff_removed",
         "events.checkin_admitted", "events.checkin_refused",
         "events.ticket_credential_reissued", "events.ticket_revoked", "events.ticket_case_read",
         "events.refund_case_read", "events.refund_claimed", "events.refund_decided",
         "events.refund_queue_read", "events.refund_requested", "events.refund_terms_set",
         "events.dispute_opened", "events.dispute_queue_read", "events.dispute_case_read",
         "events.dispute_claimed", "events.dispute_decided",
         "events.refund_delivery_failed", "events.refund_delivery_requeued", "events.grant_bootstrapped"}
SUBJECT_TYPES = {"organizer", "account"}


def record(kind, actor_id, subject_type, subject_id):
    if kind not in KINDS or subject_type not in SUBJECT_TYPES or not connection.in_atomic_block:
        raise RuntimeError("Events evidence requires a known kind and its owning transaction")
    event = AuditEvent.objects.create(kind=kind, actor_id=actor_id, subject_type=subject_type, subject_id=subject_id)
    AuditDelivery.objects.create(event=event)
    return event
