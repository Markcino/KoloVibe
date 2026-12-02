"""Transactional audit evidence, delivered separately (pattern: Business, Moderation). Identifiers and decisions only."""
from django.db import connection

from .models import AuditDelivery, AuditEvent

KINDS = {"events.organizer_registered", "events.organizer_updated", "events.organizer_closed",
         "events.membership_granted", "events.membership_role_changed", "events.membership_removed",
         "events.invitation_created", "events.invitation_revoked", "events.invitation_redeemed",
         "events.grant_created", "events.grant_revoked", "events.grant_list_read"}
SUBJECT_TYPES = {"organizer", "account"}


def record(kind, actor_id, subject_type, subject_id):
    if kind not in KINDS or subject_type not in SUBJECT_TYPES or not connection.in_atomic_block:
        raise RuntimeError("Events evidence requires a known kind and its owning transaction")
    event = AuditEvent.objects.create(kind=kind, actor_id=actor_id, subject_type=subject_type, subject_id=subject_id)
    AuditDelivery.objects.create(event=event)
    return event
