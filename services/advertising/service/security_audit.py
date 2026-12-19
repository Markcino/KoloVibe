"""Transactional audit evidence, delivered separately (pattern: Business, Moderation). Identifiers and decisions only."""
from django.db import connection

from .models import AuditDelivery, AuditEvent

KINDS = {"advertising.advertiser_closed", "advertising.advertiser_registered",
         "advertising.campaign_cancelled", "advertising.campaign_created", "advertising.campaign_rate_set",
         "advertising.campaign_review_case_read", "advertising.campaign_review_claimed",
         "advertising.campaign_review_decided", "advertising.campaign_review_queue_read",
         "advertising.campaign_restored", "advertising.campaign_submitted", "advertising.campaign_suspended",
         "advertising.campaign_updated", "advertising.creative_appeal_decided",
         "advertising.creative_appeal_filed", "advertising.creative_created",
         "advertising.creative_review_case_read", "advertising.creative_review_claimed",
         "advertising.creative_review_decided", "advertising.creative_review_queue_read",
         "advertising.creative_submitted", "advertising.creative_version_created",
         "advertising.fraud_case_read", "advertising.fraud_queue_read",
         "advertising.advertiser_restored", "advertising.advertiser_suspended",
         "advertising.advertiser_updated", "advertising.grant_created", "advertising.grant_list_read",
         "advertising.grant_revoked", "advertising.invitation_created", "advertising.invitation_redeemed",
         "advertising.invitation_revoked", "advertising.membership_granted", "advertising.membership_removed",
         "advertising.membership_role_changed", "advertising.verification_case_read",
         "advertising.verification_claimed", "advertising.verification_decided",
         "advertising.verification_queue_read", "advertising.verification_responded",
         "advertising.verification_submitted"}
SUBJECT_TYPES = {"advertiser", "account"}


def record(kind, actor_id, subject_type, subject_id):
    if kind not in KINDS or subject_type not in SUBJECT_TYPES or not connection.in_atomic_block:
        raise RuntimeError("Advertising evidence requires a known kind and its owning transaction")
    event = AuditEvent.objects.create(kind=kind, actor_id=actor_id, subject_type=subject_type, subject_id=subject_id)
    AuditDelivery.objects.create(event=event)
    return event
