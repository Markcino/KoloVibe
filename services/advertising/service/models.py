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
    administrator revokes one, and revocation applies to every later check at once.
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


class VerificationCase(models.Model):
    """One advertiser verification submission and its review (AD-R-003; DR-AD-12 values from the policy file).

    Evidence is structured text (kind plus reference); no file is accepted until DR-AD-06 is decided.
    """

    class State(models.TextChoices):
        SUBMITTED = "submitted", "Submitted"
        CLAIMED = "claimed", "Claimed"
        INFORMATION_REQUESTED = "information_requested", "Information requested"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    OPEN = ("submitted", "claimed", "information_requested")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    advertiser = models.ForeignKey(Advertiser, on_delete=models.PROTECT, related_name="verification_cases")
    state = models.CharField(max_length=24, choices=State.choices, default=State.SUBMITTED)
    submitted_by_account_id = models.UUIDField()
    submitted_at = models.DateTimeField(default=timezone.now)
    claimed_by_account_id = models.UUIDField(null=True, blank=True)
    reason_code = models.CharField(max_length=80, blank=True, default="")
    decided_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(state__in=["submitted", "claimed", "information_requested",
                                                          "approved", "rejected"]), name="ad_case_state"),
            models.UniqueConstraint(fields=["advertiser"],
                                    condition=Q(state__in=["submitted", "claimed", "information_requested"]),
                                    name="ad_one_open_case"),
            models.CheckConstraint(condition=Q(version__gte=1), name="ad_case_version"),
        ]
        indexes = [models.Index(fields=["state", "id"], name="ad_case_queue_idx")]


class VerificationEvidence(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case = models.ForeignKey(VerificationCase, on_delete=models.PROTECT, related_name="evidence")
    kind = models.CharField(max_length=80)
    reference = models.CharField(max_length=1000)
    created_at = models.DateTimeField(default=timezone.now)


class VerificationDecision(models.Model):
    """Append-only reviewer decisions: who decided what, under which reason code and policy version."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case = models.ForeignKey(VerificationCase, on_delete=models.PROTECT, related_name="decisions")
    decided_by_account_id = models.UUIDField()
    outcome = models.CharField(max_length=24)
    reason_code = models.CharField(max_length=80)
    policy_version = models.CharField(max_length=80)
    decided_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(outcome__in=["approve", "reject", "changes_requested"]),
                                              name="ad_decision_outcome")]


class AdvertiserEnforcement(models.Model):
    """Append-only suspension and restoration actions (DR-AD-14 reason codes from policy). `restrict` is reserved:
    DOC-205 has no advertiser restrict operation yet."""

    class Action(models.TextChoices):
        RESTRICT = "restrict", "Restrict"
        SUSPEND = "suspend", "Suspend"
        RESTORE = "restore", "Restore"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    advertiser = models.ForeignKey(Advertiser, on_delete=models.PROTECT, related_name="enforcement")
    action = models.CharField(max_length=8, choices=Action.choices)
    actor_account_id = models.UUIDField()
    reason_code = models.CharField(max_length=80)
    from_state = models.CharField(max_length=24)
    to_state = models.CharField(max_length=24)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(action__in=["restrict", "suspend", "restore"]),
                                              name="ad_enforcement_action")]
        indexes = [models.Index(fields=["advertiser", "created_at"], name="ad_enforcement_idx")]


CAMPAIGN_STATES = ("draft", "in_review", "approved", "scheduled", "active", "paused", "completed", "cancelled",
                   "suspended", "rejected")
REVIEW_STATES = ("not_submitted", "submitted", "claimed", "approved", "changes_requested", "rejected")
CREATIVE_STATES = ("draft", "submitted", "approved", "changes_requested", "rejected", "appealed", "suspended",
                   "superseded")
REVIEW_OUTCOMES = ("approve", "reject", "changes_requested")


class Campaign(models.Model):
    """A direct-sold campaign (AD-R-010 to 016; DOC-205 campaign lifecycle). Only the server changes `state`.

    `review_state` carries the review outcome the lifecycle has no state for: a request for changes returns the
    campaign to `draft` with `review_state` `changes_requested` (contract gap AD-G-5). The budget is the advertiser's
    total limit in integer minor units; nothing is spent or reserved while delivery is closed (flags.py).
    """

    class State(models.TextChoices):
        DRAFT = "draft", "Draft"
        IN_REVIEW = "in_review", "In review"
        APPROVED = "approved", "Approved"
        SCHEDULED = "scheduled", "Scheduled"
        ACTIVE = "active", "Active"
        PAUSED = "paused", "Paused"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"
        SUSPENDED = "suspended", "Suspended"
        REJECTED = "rejected", "Rejected"

    class Review(models.TextChoices):
        NOT_SUBMITTED = "not_submitted", "Not submitted"
        SUBMITTED = "submitted", "Submitted"
        CLAIMED = "claimed", "Claimed"
        APPROVED = "approved", "Approved"
        CHANGES_REQUESTED = "changes_requested", "Changes requested"
        REJECTED = "rejected", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    advertiser = models.ForeignKey(Advertiser, on_delete=models.PROTECT, related_name="campaigns")
    name = models.CharField(max_length=160)
    state = models.CharField(max_length=16, choices=State.choices, default=State.DRAFT)
    review_state = models.CharField(max_length=24, choices=Review.choices, default=Review.NOT_SUBMITTED)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    placement_id = models.UUIDField()
    budget_currency = models.CharField(max_length=3)
    budget_total_minor = models.BigIntegerField()
    created_by_account_id = models.UUIDField()
    created_at = models.DateTimeField(default=timezone.now)
    submitted_by_account_id = models.UUIDField(null=True, blank=True)
    claimed_by_account_id = models.UUIDField(null=True, blank=True)
    reason_code = models.CharField(max_length=80, blank=True, default="")
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(state__in=CAMPAIGN_STATES), name="ad_campaign_state"),
            models.CheckConstraint(condition=Q(review_state__in=REVIEW_STATES), name="ad_campaign_review_state"),
            models.CheckConstraint(condition=Q(ends_at__gt=models.F("starts_at")), name="ad_campaign_schedule"),
            models.CheckConstraint(condition=Q(budget_total_minor__gt=0), name="ad_campaign_budget"),
            models.CheckConstraint(condition=Q(version__gte=1), name="ad_campaign_version"),
        ]
        indexes = [models.Index(fields=["advertiser", "state"], name="ad_campaign_by_adv_idx"),
                   models.Index(fields=["review_state", "id"], name="ad_campaign_queue_idx")]


class CampaignStateEvent(models.Model):
    """Append-only campaign history: every state change, who made it and why (AD-R-071)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(Campaign, on_delete=models.PROTECT, related_name="history")
    from_state = models.CharField(max_length=16)
    to_state = models.CharField(max_length=16)
    actor_account_id = models.UUIDField()
    reason_code = models.CharField(max_length=80, blank=True, default="")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        indexes = [models.Index(fields=["campaign", "created_at"], name="ad_campaign_history_idx")]


class CampaignReviewDecision(models.Model):
    """Append-only reviewer decisions on a campaign, with reason code and cited policy version."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(Campaign, on_delete=models.PROTECT, related_name="decisions")
    decided_by_account_id = models.UUIDField()
    outcome = models.CharField(max_length=24)
    reason_code = models.CharField(max_length=80)
    policy_version = models.CharField(max_length=80)
    decided_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(outcome__in=REVIEW_OUTCOMES),
                                              name="ad_campaign_decision_outcome")]


class CampaignBudgetChange(models.Model):
    """Append-only owner command history for the configured campaign limit (no spend or reservation facts)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(Campaign, on_delete=models.PROTECT, related_name="budget_changes")
    changed_by_account_id = models.UUIDField()
    from_currency = models.CharField(max_length=3)
    from_minor = models.BigIntegerField()
    to_currency = models.CharField(max_length=3)
    to_minor = models.BigIntegerField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(from_minor__gt=0) & Q(to_minor__gt=0),
                                              name="ad_campaign_budget_change_positive")]
        indexes = [models.Index(fields=["campaign", "created_at"], name="ad_budget_change_idx")]


class Creative(models.Model):
    """A creative of a campaign. Its reviewable content lives only in immutable versions (AD-R-020)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(Campaign, on_delete=models.PROTECT, related_name="creatives")
    created_by_account_id = models.UUIDField()
    created_at = models.DateTimeField(default=timezone.now)


class CreativeVersion(models.Model):
    """One immutable text version (DR-AD-26 text-only until the Content image pipeline serves `ad_creative`).

    Content fields are written once, at creation; a change is a new version. Only `state`, the review fields and
    `version` ever change. `destination_host` is the normalised host of an outward destination, kept for review.
    """

    class State(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Submitted"
        APPROVED = "approved", "Approved"
        CHANGES_REQUESTED = "changes_requested", "Changes requested"
        REJECTED = "rejected", "Rejected"
        APPEALED = "appealed", "Appealed"
        SUSPENDED = "suspended", "Suspended"
        SUPERSEDED = "superseded", "Superseded"

    class Destination(models.TextChoices):
        BUSINESS_LISTING = "business_listing", "Business listing"
        EVENT = "event", "Event"
        EXTERNAL_HTTPS = "external_https", "External https"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    creative = models.ForeignKey(Creative, on_delete=models.PROTECT, related_name="versions")
    number = models.PositiveIntegerField()
    state = models.CharField(max_length=24, choices=State.choices, default=State.DRAFT)
    headline = models.CharField(max_length=120)
    body = models.CharField(max_length=500, blank=True, default="")
    destination_kind = models.CharField(max_length=24, choices=Destination.choices)
    destination_ref = models.CharField(max_length=2048)
    destination_host = models.CharField(max_length=253, blank=True, default="")
    created_by_account_id = models.UUIDField()
    created_at = models.DateTimeField(default=timezone.now)
    submitted_by_account_id = models.UUIDField(null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    claimed_by_account_id = models.UUIDField(null=True, blank=True)
    reason_code = models.CharField(max_length=80, blank=True, default="")
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["creative", "number"], name="ad_creative_version_number"),
            models.CheckConstraint(condition=Q(state__in=CREATIVE_STATES), name="ad_creative_version_state"),
            models.CheckConstraint(condition=Q(destination_kind__in=["business_listing", "event", "external_https"]),
                                   name="ad_creative_destination_kind"),
            models.CheckConstraint(condition=Q(number__gte=1) & Q(version__gte=1), name="ad_creative_version_counts"),
        ]
        indexes = [models.Index(fields=["state", "id"], name="ad_creative_queue_idx")]


class CreativeReviewDecision(models.Model):
    """Append-only reviewer decisions on a creative version (AD-R-023)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    creative_version = models.ForeignKey(CreativeVersion, on_delete=models.PROTECT, related_name="decisions")
    decided_by_account_id = models.UUIDField()
    outcome = models.CharField(max_length=24)
    reason_code = models.CharField(max_length=80)
    policy_version = models.CharField(max_length=80)
    decided_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(outcome__in=REVIEW_OUTCOMES),
                                              name="ad_creative_decision_outcome")]


class CreativeAppeal(models.Model):
    """The single permitted appeal of one rejected creative version."""

    class State(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    creative_version = models.OneToOneField(CreativeVersion, on_delete=models.PROTECT, related_name="appeal")
    requested_by_account_id = models.UUIDField()
    reason_code = models.CharField(max_length=80)
    state = models.CharField(max_length=8, choices=State.choices, default=State.PENDING)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(state__in=["pending", "approved", "rejected"]),
                                              name="ad_creative_appeal_state")]


class CreativeAppealDecision(models.Model):
    """Append-only administrator outcome for a creative appeal."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    appeal = models.OneToOneField(CreativeAppeal, on_delete=models.PROTECT, related_name="decision")
    decided_by_account_id = models.UUIDField()
    outcome = models.CharField(max_length=8)
    reason_code = models.CharField(max_length=80)
    policy_version = models.CharField(max_length=80)
    decided_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(outcome__in=["approve", "reject"]),
                                              name="ad_creative_appeal_outcome")]


PLACEMENT_KEYS = ("feed_native", "explore_native")  # DEC-P2-27 O4 (DR-AD-30)


class AdDecision(models.Model):
    """One server-issued sponsored item for one account and one slot (A4; AD-Policies 3.1). Server-created only.

    The id is random and the client must also present the MAC the server returned, so a client cannot invent or
    guess a decision. `account_id` is the only per-person value Advertising keeps (contextual targeting, DR-AD-32);
    an erasure unlinks it (null). Decisions are also the frequency-cap record: caps count them, per campaign and
    account, so a decision that is never shown still counts (fail safe).
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account_id = models.UUIDField(null=True, blank=True)
    campaign = models.ForeignKey(Campaign, on_delete=models.PROTECT, related_name="decisions_issued")
    creative_version = models.ForeignKey(CreativeVersion, on_delete=models.PROTECT, related_name="decisions_issued")
    placement_id = models.UUIDField()
    placement_key = models.CharField(max_length=16)
    issued_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(placement_key__in=PLACEMENT_KEYS), name="ad_decision_placement_key"),
            models.CheckConstraint(condition=Q(expires_at__gt=models.F("issued_at")), name="ad_decision_expiry"),
        ]
        indexes = [models.Index(fields=["account_id", "campaign", "issued_at"], name="ad_decision_cap_idx"),
                   models.Index(fields=["campaign", "issued_at"], name="ad_decision_pacing_idx")]


EVENT_KINDS = ("impression", "click")
EVENT_OUTCOMES = ("valid", "invalid", "held")  # DEC-P2-27 O4 invalid_traffic_outcomes


class AdEvent(models.Model):
    """One measured impression or click of one decision (A5; AD-Policies 3.2, 3.3). At most one of each kind.

    A client report is a claim: the server times it, checks it and records the outcome. Only `valid` events can
    become billable, and only after the hold window (A7). `held` waits for review; `invalid` never counts. A repeat
    report is not stored (it is counted in AdEventRejection), so the unique constraint is the replay guard.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    decision = models.ForeignKey(AdDecision, on_delete=models.PROTECT, related_name="events")
    kind = models.CharField(max_length=12)
    received_at = models.DateTimeField(default=timezone.now)
    visible_ms = models.PositiveIntegerField(null=True, blank=True)
    outcome = models.CharField(max_length=8)
    reason_code = models.CharField(max_length=40)
    # DEC-P2-27 O4 billable_hold_hours: a `valid` event cannot become billable before this time (A7). Null otherwise.
    hold_until = models.DateTimeField(null=True, blank=True)
    # DEC-P2-30 P3: the sandbox invoice line that counted this valid impression, so it is counted at most once.
    invoice_line = models.ForeignKey("AdInvoiceLine", on_delete=models.PROTECT, null=True, blank=True,
                                     related_name="events")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["decision", "kind"], name="ad_event_once_per_kind"),
            models.CheckConstraint(condition=Q(outcome="valid", hold_until__isnull=False)
                                   | (~Q(outcome="valid") & Q(hold_until__isnull=True)), name="ad_event_hold"),
            models.CheckConstraint(condition=Q(kind__in=EVENT_KINDS), name="ad_event_kind"),
            models.CheckConstraint(condition=Q(outcome__in=EVENT_OUTCOMES), name="ad_event_outcome"),
            models.CheckConstraint(condition=Q(invoice_line__isnull=True) | Q(outcome="valid", kind="impression"),
                                   name="ad_event_invoiced_valid_impression"),
        ]
        indexes = [models.Index(fields=["outcome", "received_at"], name="ad_event_outcome_idx"),
                   models.Index(fields=["kind", "received_at"], name="ad_event_kind_time_idx")]


class AdEventRejection(models.Model):
    """Counts of reports that changed nothing (duplicate, late, unknown, no consent), by day and reason, so they can
    be monitored without storing the rejected payloads (AD-ERD ad_event_rejection_counter)."""
    id = models.BigAutoField(primary_key=True)
    day = models.DateField()
    kind = models.CharField(max_length=12)
    reason = models.CharField(max_length=40)
    count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["day", "kind", "reason"], name="ad_event_rejection_unique")]


class FraudSignal(models.Model):
    """Invalid-traffic evidence for review (AD-Policies 4). An alert and, at most, a hold or exclusion of the event:
    never a penalty on the account (DEC-P2-27 O4 automatic_account_penalty false). Ids and codes only."""

    class State(models.TextChoices):
        OPEN = "open", "Open"
        RELEASED = "released", "Released"
        DISMISSED = "dismissed", "Dismissed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(Campaign, on_delete=models.PROTECT, related_name="fraud_signals")
    event = models.ForeignKey(AdEvent, on_delete=models.PROTECT, related_name="signals")
    rule = models.CharField(max_length=40)
    state = models.CharField(max_length=12, choices=State.choices, default=State.OPEN)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(state__in=["open", "released", "dismissed"]),
                                              name="ad_fraud_signal_state"),
                       models.UniqueConstraint(fields=["event", "rule"], name="ad_fraud_signal_once")]
        indexes = [models.Index(fields=["state", "created_at"], name="ad_fraud_queue_idx")]


# Engineering bounds, not prices: a rate up to 10^9 micro-minor (1,000 minor units) per impression, and at most 10^9
# impressions on one line, so the exact product always fits a 64-bit integer.
MAX_RATE_MICRO_MINOR = 10 ** 9
MAX_LINE_IMPRESSIONS = 10 ** 9


class CampaignRate(models.Model):
    """Append-only staff-set price of one campaign (DEC-P2-30 P3): CPM on valid impressions, held as an integer number
    of micro-minor units (10^-6 of the campaign currency's minor unit) per impression. The rate in effect for an
    impression is the latest one set at or before the impression was received; an impression with none is never
    counted. Setting a rate charges nothing and moves no money."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(Campaign, on_delete=models.PROTECT, related_name="rates")
    currency = models.CharField(max_length=3)
    micro_minor_per_impression = models.BigIntegerField()
    set_by_account_id = models.UUIDField()
    set_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.CheckConstraint(
            condition=Q(micro_minor_per_impression__gte=1) & Q(micro_minor_per_impression__lte=MAX_RATE_MICRO_MINOR),
            name="ad_campaign_rate_bounds")]
        indexes = [models.Index(fields=["campaign", "set_at"], name="ad_campaign_rate_idx")]


class AdInvoiceLine(models.Model):
    """One sandbox invoice line (DEC-P2-30 P3): valid impressions of one campaign at one rate, past their billable hold.

    `amount_micro_minor` is the exact product; `amount_minor` is that rounded half-up to minor units, once, here. The
    book is always `sandbox`: nothing is charged, collected, published or posted, and Finance stays the only monetary
    ledger. No personal data: ids, counts and amounts only."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(Campaign, on_delete=models.PROTECT, related_name="invoice_lines")
    rate = models.ForeignKey(CampaignRate, on_delete=models.PROTECT, related_name="invoice_lines")
    book = models.CharField(max_length=8, default="sandbox")
    currency = models.CharField(max_length=3)
    micro_minor_per_impression = models.BigIntegerField()
    valid_impressions = models.PositiveIntegerField()
    amount_micro_minor = models.BigIntegerField()
    amount_minor = models.BigIntegerField()
    billable_before = models.DateTimeField()
    computed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(book="sandbox"), name="ad_invoice_line_sandbox_only"),
            models.CheckConstraint(condition=Q(valid_impressions__gte=1, valid_impressions__lte=MAX_LINE_IMPRESSIONS),
                                   name="ad_invoice_line_count"),
            models.CheckConstraint(condition=Q(micro_minor_per_impression__gte=1,
                                               micro_minor_per_impression__lte=MAX_RATE_MICRO_MINOR),
                                   name="ad_invoice_line_rate_bounds"),
            models.CheckConstraint(condition=Q(amount_micro_minor=models.F("valid_impressions")
                                               * models.F("micro_minor_per_impression")),
                                   name="ad_invoice_line_exact_product"),
            models.CheckConstraint(condition=Q(amount_minor=(models.F("amount_micro_minor") + 500_000) / 1_000_000),
                                   name="ad_invoice_line_half_up"),
        ]
        indexes = [models.Index(fields=["campaign", "computed_at"], name="ad_invoice_line_idx")]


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

