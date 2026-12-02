"""Transactional audit evidence, delivered separately (pattern: Business, Moderation). Identifiers and decisions only."""
from django.db import connection

from .models import AuditDelivery, AuditEvent

KINDS = {"advertising.advertiser_registered", "advertising.advertiser_updated", "advertising.advertiser_closed",
         "advertising.membership_granted", "advertising.membership_role_changed", "advertising.membership_removed",
         "advertising.invitation_created", "advertising.invitation_revoked", "advertising.invitation_redeemed",
         "advertising.grant_created", "advertising.grant_list_read",
         "advertising.grant_revoked"}
SUBJECT_TYPES = {"advertiser", "account"}


def record(kind, actor_id, subject_type, subject_id):
    if kind not in KINDS or subject_type not in SUBJECT_TYPES or not connection.in_atomic_block:
        raise RuntimeError("Advertising evidence requires a known kind and its owning transaction")
    event = AuditEvent.objects.create(kind=kind, actor_id=actor_id, subject_type=subject_type, subject_id=subject_id)
    AuditDelivery.objects.create(event=event)
    return event
