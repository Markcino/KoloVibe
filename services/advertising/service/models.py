"""Advertising-owned data (ADR-AD-001). Cross-service identifiers are plain UUID columns with no foreign keys (DOC-204)."""
import uuid

from django.db import models
from django.db.models import Q
from django.utils import timezone


class Advertiser(models.Model):
    """An advertiser account. Only the server changes `state` and `verification_state` (AD-R-002)."""

    class State(models.TextChoices):
        PENDING_VERIFICATION = "pending_verification", "Pending verification"
        VERIFIED = "verified", "Verified"
        RESTRICTED = "restricted", "Restricted"
        SUSPENDED = "suspended", "Suspended"
        CLOSED = "closed", "Closed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    state = models.CharField(max_length=24, choices=State.choices, default=State.PENDING_VERIFICATION)
    verification_state = models.CharField(max_length=24, default="not_submitted")
    display_name = models.CharField(max_length=160)
    description = models.TextField(max_length=3000, blank=True, default="")
    created_by_account_id = models.UUIDField()
    created_at = models.DateTimeField(default=timezone.now)
    closed_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(state__in=["pending_verification", "verified", "restricted",
                                                          "suspended", "closed"]), name="ad_advertiser_state"),
            models.CheckConstraint(condition=Q(version__gte=1), name="ad_advertiser_version"),
        ]
        indexes = [models.Index(fields=["created_by_account_id", "state"], name="ad_org_by_creator_idx")]


class AdvertiserMembership(models.Model):
    """Authority is a per-advertiser relationship, never an Identity role (AD-R-005; roles per DEC-P2-23)."""

    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        MANAGER = "manager", "Manager"
        ANALYST = "analyst", "Analyst"

    class State(models.TextChoices):
        ACTIVE = "active", "Active"
        REMOVED = "removed", "Removed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    advertiser = models.ForeignKey(Advertiser, on_delete=models.PROTECT, related_name="memberships")
    account_id = models.UUIDField()
    role = models.CharField(max_length=8, choices=Role.choices)
    state = models.CharField(max_length=8, choices=State.choices, default=State.ACTIVE)
    granted_by_account_id = models.UUIDField()
    joined_at = models.DateTimeField(default=timezone.now)
    removed_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["advertiser", "account_id"], condition=Q(state="active"),
                                    name="ad_one_active_membership"),
            models.CheckConstraint(condition=Q(role__in=["owner", "manager", "analyst"]), name="ad_membership_role"),
            models.CheckConstraint(condition=Q(state__in=["active", "removed"]), name="ad_membership_state"),
        ]
        indexes = [models.Index(fields=["account_id", "state"], name="ad_member_by_account_idx")]


class AdvertiserInvitation(models.Model):
    """Single-use, expiring code shared out of band (AD-R-005). Only a keyed digest of the code is stored."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    advertiser = models.ForeignKey(Advertiser, on_delete=models.PROTECT, related_name="invitations")
    role = models.CharField(max_length=8, choices=[("manager", "Manager"), ("analyst", "Analyst")])
    code_digest = models.CharField(max_length=64, unique=True)
    created_by_account_id = models.UUIDField()
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    redeemed_by_account_id = models.UUIDField(null=True, blank=True)
    redeemed_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(role__in=["manager", "analyst"]),
                                              name="ad_invitation_role")]


class AdvertisingGrant(models.Model):
    """Explicit administrator-issued authority: reviewer scopes and the advertiser registration entitlement.

    A null `scope_id` means every advertiser. Grants are created active by an MFA, step-up administrator; only an
    administrator manages them. DOC-205 defines no advertising grant revocation route yet (a recorded contract gap).
    """

    class Kind(models.TextChoices):
        ADVERTISER_REVIEW = "advertiser_review", "Advertiser review"
        AD_REVIEW = "ad_review", "Ad review"
        AD_FRAUD = "ad_fraud", "Ad fraud"
        AD_BILLING = "ad_billing", "Ad billing"
        ADVERTISER_REGISTRATION = "advertiser_registration", "Advertiser registration"

    class State(models.TextChoices):
        ACTIVE = "active", "Active"
        REVOKED = "revoked", "Revoked"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account_id = models.UUIDField()
    grant = models.CharField(max_length=24, choices=Kind.choices)
    scope_id = models.UUIDField(null=True, blank=True)
    state = models.CharField(max_length=8, choices=State.choices, default=State.ACTIVE)
    reason_code = models.CharField(max_length=80)
    requested_by_account_id = models.UUIDField()
    approved_by_account_id = models.UUIDField()
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by_account_id = models.UUIDField(null=True, blank=True)
    revoked_reason_code = models.CharField(max_length=80, blank=True, default="")
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["account_id", "grant", "scope_id"],
                                    condition=Q(state="active", scope_id__isnull=False), name="ad_grant_one_scoped"),
            models.UniqueConstraint(fields=["account_id", "grant"],
                                    condition=Q(state="active", scope_id__isnull=True), name="ad_grant_one_global"),
            models.CheckConstraint(condition=Q(grant__in=["advertiser_review", "ad_review", "ad_fraud", "ad_billing",
                                                          "advertiser_registration"]),
                                   name="ad_grant_kind"),
            models.CheckConstraint(condition=Q(state__in=["active", "revoked"]), name="ad_grant_state"),
            models.CheckConstraint(condition=~Q(account_id=models.F("approved_by_account_id")), name="ad_grant_not_self"),
        ]
        indexes = [models.Index(fields=["account_id", "grant", "state"], name="ad_grant_lookup_idx")]

    @property
    def is_expired(self):
        return self.expires_at is not None and self.expires_at <= timezone.now()


class IdempotencyRecord(models.Model):
    """Replays the recorded result for a repeated key and payload; a different payload conflicts."""
    id = models.BigAutoField(primary_key=True)
    actor_id = models.UUIDField()
    operation = models.CharField(max_length=48)
    key_digest = models.CharField(max_length=64)
    payload_digest = models.CharField(max_length=64)
    status = models.PositiveSmallIntegerField()
    body = models.JSONField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["actor_id", "operation", "key_digest"],
                                               name="ad_idempotency_unique")]


class ThrottleCounter(models.Model):
    """Hashed key and a window; raw account or address values are never stored."""
    key = models.CharField(max_length=64, primary_key=True)
    count = models.PositiveIntegerField(default=0)
    window_started_at = models.DateTimeField()


class AuditEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor_id = models.UUIDField()
    kind = models.CharField(max_length=64)
    occurred_at = models.DateTimeField(default=timezone.now)
    subject_type = models.CharField(max_length=32)
    subject_id = models.UUIDField()

    class Meta:
        db_table = "advertising_audit_event"


class AuditDelivery(models.Model):
    event = models.OneToOneField(AuditEvent, primary_key=True, on_delete=models.PROTECT)
    attempts = models.PositiveIntegerField(default=0)
    delivered_at = models.DateTimeField(null=True)
    next_attempt_at = models.DateTimeField(default=timezone.now)

