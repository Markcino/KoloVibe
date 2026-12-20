"""Events-owned data (ADR-EVT-001). Cross-service identifiers are plain UUID columns with no foreign keys (DOC-204)."""
import uuid

from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class Organizer(models.Model):
    """An event organizer. Only the server changes `state` and `verification_state` (EV-R-002)."""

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
                                                          "suspended", "closed"]), name="evt_organizer_state"),
            models.CheckConstraint(condition=Q(version__gte=1), name="evt_organizer_version"),
        ]
        indexes = [models.Index(fields=["created_by_account_id", "state"], name="evt_org_by_creator_idx")]


class OrganizerMembership(models.Model):
    """Authority is a per-organizer relationship, never an Identity role (DR-EV-04; roles per DEC-P2-23)."""

    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        MANAGER = "manager", "Manager"
        CHECKIN = "checkin", "Check-in"

    class State(models.TextChoices):
        ACTIVE = "active", "Active"
        REMOVED = "removed", "Removed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organizer = models.ForeignKey(Organizer, on_delete=models.PROTECT, related_name="memberships")
    account_id = models.UUIDField()
    role = models.CharField(max_length=8, choices=Role.choices)
    state = models.CharField(max_length=8, choices=State.choices, default=State.ACTIVE)
    granted_by_account_id = models.UUIDField()
    joined_at = models.DateTimeField(default=timezone.now)
    removed_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    # The name the member chose for their team to see when they joined (optional; never read from Identity). Cleared
    # by erasure; it is the only personal text the team list shows.
    display_name = models.CharField(max_length=80, null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organizer", "account_id"], condition=Q(state="active"),
                                    name="evt_one_active_membership"),
            models.CheckConstraint(condition=Q(role__in=["owner", "manager", "checkin"]), name="evt_membership_role"),
            models.CheckConstraint(condition=Q(state__in=["active", "removed"]), name="evt_membership_state"),
        ]
        indexes = [models.Index(fields=["account_id", "state"], name="evt_member_by_account_idx")]


class OrganizerInvitation(models.Model):
    """Single-use, expiring code shared out of band (EV-R-005). Only a keyed digest of the code is stored."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organizer = models.ForeignKey(Organizer, on_delete=models.PROTECT, related_name="invitations")
    role = models.CharField(max_length=8, choices=[("manager", "Manager"), ("checkin", "Check-in")])
    code_digest = models.CharField(max_length=64, unique=True)
    created_by_account_id = models.UUIDField()
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    redeemed_by_account_id = models.UUIDField(null=True, blank=True)
    redeemed_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(role__in=["manager", "checkin"]),
                                              name="evt_invitation_role")]


class EventsGrant(models.Model):
    """Explicit administrator-issued authority: reviewer scopes and the organizer registration entitlement.

    A null `scope_id` means every organizer. Grants are created active by an MFA, step-up administrator; only an
    administrator revokes one (DEC-P2-24, O-E02-3), and revocation applies to every later check at once.
    """

    class Kind(models.TextChoices):
        ORGANIZER_REVIEW = "organizer_review", "Organizer review"
        EVENT_REVIEW = "event_review", "Event review"
        REFUND_REVIEW = "refund_review", "Refund review"
        DISPUTE_REVIEW = "dispute_review", "Dispute review"
        FRAUD_REVIEW = "fraud_review", "Fraud review"
        ORGANIZER_REGISTRATION = "organizer_registration", "Organizer registration"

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
                                    condition=Q(state="active", scope_id__isnull=False), name="evt_grant_one_scoped"),
            models.UniqueConstraint(fields=["account_id", "grant"],
                                    condition=Q(state="active", scope_id__isnull=True), name="evt_grant_one_global"),
            models.CheckConstraint(condition=Q(grant__in=["organizer_review", "event_review", "refund_review",
                                                          "dispute_review", "fraud_review", "organizer_registration"]),
                                   name="evt_grant_kind"),
            models.CheckConstraint(condition=Q(state__in=["active", "revoked"]), name="evt_grant_state"),
            models.CheckConstraint(condition=~Q(account_id=models.F("approved_by_account_id")), name="evt_grant_not_self"),
        ]
        indexes = [models.Index(fields=["account_id", "grant", "state"], name="evt_grant_lookup_idx")]

    @property
    def is_expired(self):
        return self.expires_at is not None and self.expires_at <= timezone.now()


class VerificationCase(models.Model):
    """One organizer verification submission and its review (EV-R-003; DR-EV-11 values from the policy file).

    Evidence is structured text (kind plus reference); no file is accepted until DR-EV-17 is decided.
    """

    class State(models.TextChoices):
        SUBMITTED = "submitted", "Submitted"
        CLAIMED = "claimed", "Claimed"
        INFORMATION_REQUESTED = "information_requested", "Information requested"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    OPEN = ("submitted", "claimed", "information_requested")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organizer = models.ForeignKey(Organizer, on_delete=models.PROTECT, related_name="verification_cases")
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
                                                          "approved", "rejected"]), name="evt_case_state"),
            models.UniqueConstraint(fields=["organizer"],
                                    condition=Q(state__in=["submitted", "claimed", "information_requested"]),
                                    name="evt_one_open_case"),
            models.CheckConstraint(condition=Q(version__gte=1), name="evt_case_version"),
        ]
        indexes = [models.Index(fields=["state", "id"], name="evt_case_queue_idx")]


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
                                              name="evt_decision_outcome")]


class OrganizerEnforcement(models.Model):
    """Append-only restriction, suspension and restoration actions (EV-R-007; DR-EV-13 reason codes from policy)."""

    class Action(models.TextChoices):
        RESTRICT = "restrict", "Restrict"
        SUSPEND = "suspend", "Suspend"
        RESTORE = "restore", "Restore"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organizer = models.ForeignKey(Organizer, on_delete=models.PROTECT, related_name="enforcement")
    action = models.CharField(max_length=8, choices=Action.choices)
    actor_account_id = models.UUIDField()
    reason_code = models.CharField(max_length=80)
    from_state = models.CharField(max_length=24)
    to_state = models.CharField(max_length=24)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(action__in=["restrict", "suspend", "restore"]),
                                              name="evt_enforcement_action")]
        indexes = [models.Index(fields=["organizer", "created_at"], name="evt_enforcement_idx")]


class Venue(models.Model):
    """An organizer's venue (E2a). The county comes from the reviewed list in the policy file (DR-EV-15)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organizer = models.ForeignKey(Organizer, on_delete=models.PROTECT, related_name="venues")
    name = models.CharField(max_length=200)
    address = models.CharField(max_length=500)
    county = models.CharField(max_length=80)
    city = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(default=timezone.now)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(version__gte=1), name="evt_venue_version")]


class Event(models.Model):
    """An organizer's event. Only the server changes `state` (DOC-205 event lifecycle); E2a creates drafts only."""

    class State(models.TextChoices):
        DRAFT = "draft", "Draft"
        IN_REVIEW = "in_review", "In review"
        CHANGES_REQUESTED = "changes_requested", "Changes requested"
        APPROVED = "approved", "Approved"
        PUBLISHED = "published", "Published"
        UNPUBLISHED = "unpublished", "Unpublished"
        SUSPENDED = "suspended", "Suspended"
        CANCELLED = "cancelled", "Cancelled"
        COMPLETED = "completed", "Completed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organizer = models.ForeignKey(Organizer, on_delete=models.PROTECT, related_name="events")
    state = models.CharField(max_length=20, choices=State.choices, default=State.DRAFT)
    created_by_account_id = models.UUIDField()
    created_at = models.DateTimeField(default=timezone.now)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(state__in=["draft", "in_review", "changes_requested", "approved",
                                                          "published", "unpublished", "suspended", "cancelled",
                                                          "completed"]), name="evt_event_state"),
            models.CheckConstraint(condition=Q(version__gte=1), name="evt_event_version"),
        ]
        indexes = [models.Index(fields=["organizer", "state"], name="evt_event_by_org_idx")]


class EventRevision(models.Model):
    """One candidate version of an event's reviewable content (DR-EV-14). Earlier revisions are never edited."""

    class State(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Submitted"
        CLAIMED = "claimed", "Claimed"
        CHANGES_REQUESTED = "changes_requested", "Changes requested"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        SUPERSEDED = "superseded", "Superseded"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="revisions")
    number = models.PositiveIntegerField()
    state = models.CharField(max_length=20, choices=State.choices, default=State.DRAFT)
    candidate = models.JSONField()
    submitted_by_account_id = models.UUIDField()
    claimed_by_account_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["event", "number"], name="evt_revision_number"),
            models.CheckConstraint(condition=Q(state__in=["draft", "submitted", "claimed", "changes_requested",
                                                          "approved", "rejected", "superseded"]),
                                   name="evt_revision_state"),
        ]


class EventReviewDecision(models.Model):
    """Append-only publication review decisions on a revision (DR-EV-14): who, what, reason code, policy version."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    revision = models.ForeignKey(EventRevision, on_delete=models.PROTECT, related_name="decisions")
    decided_by_account_id = models.UUIDField()
    outcome = models.CharField(max_length=24)
    reason_code = models.CharField(max_length=80)
    policy_version = models.CharField(max_length=80)
    decided_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(outcome__in=["approve", "reject", "changes_requested"]),
                                              name="evt_event_decision_outcome")]


class EventEnforcement(models.Model):
    """Append-only cancellation, suspension and restoration of an event: who, which side, why, from and to."""

    class Action(models.TextChoices):
        CANCEL = "cancel", "Cancel"
        SUSPEND = "suspend", "Suspend"
        RESTORE = "restore", "Restore"

    class Side(models.TextChoices):
        TEAM = "team", "Organizer team"
        STAFF = "staff", "Staff"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="enforcement")
    action = models.CharField(max_length=8, choices=Action.choices)
    side = models.CharField(max_length=5, choices=Side.choices)
    actor_account_id = models.UUIDField()
    reason_code = models.CharField(max_length=80)
    from_state = models.CharField(max_length=20)
    to_state = models.CharField(max_length=20)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(action__in=["cancel", "suspend", "restore"]),
                                   name="evt_event_enforcement_action"),
            models.CheckConstraint(condition=Q(side__in=["team", "staff"]), name="evt_event_enforcement_side"),
        ]
        indexes = [models.Index(fields=["event", "created_at"], name="evt_event_enforcement_idx")]


class EventListing(models.Model):
    """The public projection of a published event (DOC-205 P2PublicEvent): the approved revision's allowlisted fields
    and a venue snapshot taken at publication. It exists only while the event is published; nothing public is read
    from drafts or revisions."""
    event = models.OneToOneField(Event, primary_key=True, on_delete=models.CASCADE, related_name="listing")
    organizer = models.ForeignKey(Organizer, on_delete=models.CASCADE, related_name="listings")
    revision = models.ForeignKey(EventRevision, on_delete=models.PROTECT, related_name="+")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    timezone = models.CharField(max_length=64)
    venue = models.JSONField(null=True)
    county = models.CharField(max_length=80, blank=True)
    version = models.PositiveIntegerField()

    class Meta:
        indexes = [models.Index(fields=["starts_at", "event"], name="evt_listing_start_idx"),
                   models.Index(fields=["county", "starts_at"], name="evt_listing_county_idx")]


class TicketType(models.Model):
    """A kind of ticket for one event (DOC-205 P2TicketType). Money is integer minor units of one currency.

    `quantity_reserved` counts active holds and `quantity_sold` issued tickets (E5/E6); the database keeps
    reserved + sold within the total, so inventory can never be oversold.
    """

    class State(models.TextChoices):
        ACTIVE = "active", "Active"
        PAUSED = "paused", "Paused"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="ticket_types")
    state = models.CharField(max_length=8, choices=State.choices, default=State.ACTIVE)
    name = models.CharField(max_length=200)
    currency = models.CharField(max_length=3)
    price_minor = models.BigIntegerField()
    quantity_total = models.PositiveIntegerField()
    quantity_reserved = models.PositiveIntegerField(default=0)
    quantity_sold = models.PositiveIntegerField(default=0)
    sales_start = models.DateTimeField(null=True, blank=True)
    sales_end = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(state__in=["active", "paused"]), name="evt_ticket_type_state"),
            models.CheckConstraint(condition=Q(price_minor__gte=0), name="evt_ticket_type_price"),
            models.CheckConstraint(condition=Q(quantity_total__gte=1), name="evt_ticket_type_total"),
            models.CheckConstraint(
                condition=Q(quantity_reserved__lte=models.F("quantity_total") - models.F("quantity_sold")),
                name="evt_ticket_type_no_oversell"),
        ]


class Reservation(models.Model):
    """A short hold on inventory for one account (DOC-205 reservation lifecycle). Expired holds never revive."""

    class State(models.TextChoices):
        ACTIVE = "active", "Active"
        CONVERTED = "converted", "Converted"
        RELEASED = "released", "Released"
        EXPIRED = "expired", "Expired"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="reservations")
    account_id = models.UUIDField()
    state = models.CharField(max_length=9, choices=State.choices, default=State.ACTIVE)
    currency = models.CharField(max_length=3)
    total_minor = models.BigIntegerField()
    pricing_snapshot_hash = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(state__in=["active", "converted", "released", "expired"]),
                                   name="evt_reservation_state"),
            models.CheckConstraint(condition=Q(total_minor__gte=0), name="evt_reservation_total"),
        ]
        indexes = [models.Index(fields=["state", "expires_at"], name="evt_reservation_expiry_idx"),
                   models.Index(fields=["event", "account_id", "state"], name="evt_reservation_account_idx")]


class ReservationItem(models.Model):
    reservation = models.ForeignKey(Reservation, on_delete=models.CASCADE, related_name="items")
    ticket_type = models.ForeignKey(TicketType, on_delete=models.PROTECT, related_name="+")
    quantity = models.PositiveIntegerField()
    unit_price_minor = models.BigIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["reservation", "ticket_type"], name="evt_reservation_item_once"),
            models.CheckConstraint(condition=Q(quantity__gte=1), name="evt_reservation_item_quantity"),
        ]


class Order(models.Model):
    """A buyer's order for one reservation (DOC-205 order lifecycle). Its pricing snapshot is frozen at creation.

    Only a Finance-verified payment success may mark it paid (DEC-P2-24); Events never posts or infers money.
    """

    class State(models.TextChoices):
        PENDING_PAYMENT = "pending_payment", "Pending payment"
        PAID = "paid", "Paid"
        EXPIRED = "expired", "Expired"
        CANCELLED = "cancelled", "Cancelled"
        REFUND_PENDING = "refund_pending", "Refund pending"
        PARTIALLY_REFUNDED = "partially_refunded", "Partially refunded"
        REFUNDED = "refunded", "Refunded"
        EXCEPTION = "exception", "Exception"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="orders")
    organizer = models.ForeignKey(Organizer, on_delete=models.PROTECT, related_name="orders")
    reservation = models.OneToOneField(Reservation, on_delete=models.PROTECT, related_name="order")
    account_id = models.UUIDField()
    state = models.CharField(max_length=18, choices=State.choices, default=State.PENDING_PAYMENT)
    version = models.PositiveIntegerField(default=1)
    currency = models.CharField(max_length=3)
    subtotal_minor = models.BigIntegerField()
    fee_minor = models.BigIntegerField()
    total_minor = models.BigIntegerField()
    fee_bearer = models.CharField(max_length=9)
    fee_policy_id = models.UUIDField()
    refund_policy_id = models.UUIDField()
    pricing_snapshot = models.JSONField()
    pricing_snapshot_hash = models.CharField(max_length=64)
    payment_id = models.UUIDField(null=True, blank=True)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(state__in=["pending_payment", "paid", "expired", "cancelled",
                                                          "refund_pending", "partially_refunded", "refunded",
                                                          "exception"]), name="evt_order_state"),
            # Only a Finance payment fact marks an order paid, so a paid order always names its payment (E5c).
            models.CheckConstraint(condition=~Q(state="paid") | Q(payment_id__isnull=False, paid_at__isnull=False),
                                   name="evt_order_paid_has_payment"),
            models.CheckConstraint(condition=Q(subtotal_minor__gte=0, fee_minor__gte=0, total_minor__gt=0),
                                   name="evt_order_amounts"),
            # The buyer pays the fee on top, or the organizer bears it out of the price; nothing else adds up.
            models.CheckConstraint(
                condition=(Q(fee_bearer="buyer", total_minor=F("subtotal_minor") + F("fee_minor"))
                           | Q(fee_bearer="organizer", total_minor=F("subtotal_minor"),
                               fee_minor__lte=F("subtotal_minor"))),
                name="evt_order_total"),
        ]
        indexes = [models.Index(fields=["account_id", "id"], name="evt_order_account_idx"),
                   models.Index(fields=["event", "id"], name="evt_order_event_idx")]


class FinanceFact(models.Model):
    """The Events inbox of verified Finance facts (catalogue transport.finance_to_events_outcomes).

    One row per producer and event id, written in the same transaction as the fact's effect, so a redelivered fact
    never applies twice. The body digest lets a redelivery with a changed body be told apart (integrity conflict).
    Ids and codes only: the envelope itself is never stored.
    """

    class Outcome(models.TextChoices):
        APPLIED = "applied", "Applied: order paid and tickets issued"
        ALREADY_APPLIED = "already_applied", "The order already holds this payment"
        LATE = "late_exception", "Late success: order moved to exception, no tickets"
        CONTRADICTORY = "contradictory", "Contradicts an applied fact: order moved to exception"
        MISMATCH = "mismatch", "Amount or currency differs from the order: order moved to exception"
        EVENT_CLOSED = "event_closed", "The event is cancelled or over: order moved to exception, no tickets"
        UNKNOWN_ORDER = "unknown_order", "No such order: recorded, nothing applied"
        STALE = "stale", "Older than a fact already recorded for the payment: ignored"
        RECORDED = "recorded", "Recorded with no effect on tickets"

    id = models.BigAutoField(primary_key=True)
    producer = models.CharField(max_length=40)
    event_id = models.UUIDField()
    event_type = models.CharField(max_length=100)
    aggregate_id = models.UUIDField()
    aggregate_version = models.PositiveIntegerField()
    body_digest = models.CharField(max_length=64)
    order_id = models.UUIDField(null=True, blank=True)
    outcome = models.CharField(max_length=16, choices=Outcome.choices)
    received_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["producer", "event_id"], name="evt_finance_fact_once"),
            models.CheckConstraint(condition=Q(outcome__in=["applied", "already_applied", "late_exception",
                                                            "contradictory", "mismatch", "event_closed", "unknown_order",
                                                            "stale", "recorded"]),
                                   name="evt_finance_fact_outcome"),
            models.CheckConstraint(condition=Q(aggregate_version__gte=1), name="evt_finance_fact_version"),
        ]
        indexes = [models.Index(fields=["aggregate_id", "aggregate_version"], name="evt_finance_fact_agg_idx")]


class Ticket(models.Model):
    """One admission, issued only from a verified Finance payment fact (EV-R-070; DOC-205 ticket lifecycle).

    `sequence` numbers the units of one order from 1, and the database allows each (order, sequence) once, so a
    replayed or concurrent fact can never issue a second set. The ticket belongs to the buying account for its life
    (DR-EV-41 recommendation). `credential_version` is bound into the signed QR credential; raising it invalidates
    every earlier credential for this ticket. No buyer name, email or phone is held here (DR-EV-43 recommendation).
    """

    class State(models.TextChoices):
        ISSUED = "issued", "Issued"
        ADMITTED = "admitted", "Admitted"
        REVOKED = "revoked", "Revoked"
        REFUNDED = "refunded", "Refunded"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="tickets")
    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="tickets")
    ticket_type = models.ForeignKey(TicketType, on_delete=models.PROTECT, related_name="tickets")
    account_id = models.UUIDField()
    sequence = models.PositiveIntegerField()
    state = models.CharField(max_length=8, choices=State.choices, default=State.ISSUED)
    version = models.PositiveIntegerField(default=1)
    credential_version = models.PositiveIntegerField(default=1)
    issued_at = models.DateTimeField(default=timezone.now)
    admitted_at = models.DateTimeField(null=True, blank=True)
    admitted_gate = models.CharField(max_length=80, blank=True, default="")
    admitted_by_account_id = models.UUIDField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["order", "sequence"], name="evt_ticket_once_per_unit"),
            models.CheckConstraint(condition=Q(state__in=["issued", "admitted", "revoked", "refunded"]),
                                   name="evt_ticket_state"),
            models.CheckConstraint(condition=Q(sequence__gte=1, version__gte=1, credential_version__gte=1),
                                   name="evt_ticket_counters"),
            # Admission is recorded with its time and scanner, and only an admitted ticket has them.
            models.CheckConstraint(
                condition=(Q(state="admitted", admitted_at__isnull=False, admitted_by_account_id__isnull=False)
                           | Q(state="issued", admitted_at__isnull=True, admitted_by_account_id__isnull=True)
                           | Q(state__in=["revoked", "refunded"])),
                name="evt_ticket_admission"),
        ]
        indexes = [models.Index(fields=["account_id", "id"], name="evt_ticket_account_idx"),
                   models.Index(fields=["event", "state"], name="evt_ticket_event_idx")]


class TicketRevocation(models.Model):
    """Append-only record of a staff revocation of one ticket (EV-R-074): who, why and when; ids and codes only."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket = models.ForeignKey(Ticket, on_delete=models.PROTECT, related_name="revocations")
    actor_account_id = models.UUIDField()
    reason_code = models.CharField(max_length=80)
    created_at = models.DateTimeField(default=timezone.now)


class TicketCredentialKeyUse(models.Model):
    """When each ticket credential key last signed, and the latest end of an event it signed for (DEC-P2-27 O3).

    A retired key keeps verifying only until `last_event_ends_at` plus the policy's number of days; a key with no
    row here never signed anything and verifies nothing once retired. The key itself is never stored."""

    key_id = models.CharField(max_length=32, primary_key=True)
    first_signed_at = models.DateTimeField(default=timezone.now)
    last_signed_at = models.DateTimeField(default=timezone.now)
    last_event_ends_at = models.DateTimeField()


class EventRefundTerms(models.Model):
    """The buyer refund policy the organizer chose for one event (DEC-P2-27 O2, DR-EV-25).

    `no_refund`, or `refund_until` a time at least the policy's number of hours before the start. It can be set only
    while the event has no order, so every buyer buys under the terms that apply to them. An event without terms
    gives buyers no rule-based refund: their requests go to review."""

    class Policy(models.TextChoices):
        NO_REFUND = "no_refund", "No refund"
        REFUND_UNTIL = "refund_until", "Refund until"

    event = models.OneToOneField(Event, on_delete=models.PROTECT, primary_key=True, related_name="refund_terms")
    policy = models.CharField(max_length=12, choices=Policy.choices)
    refund_until = models.DateTimeField(null=True, blank=True)
    set_by_account_id = models.UUIDField()
    set_at = models.DateTimeField(default=timezone.now)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=(Q(policy="no_refund", refund_until__isnull=True)
                                              | Q(policy="refund_until", refund_until__isnull=False)),
                                   name="evt_refund_terms_shape"),
        ]


class RefundRequest(models.Model):
    """One refund of named tickets of one order (EV-R-060 to EV-R-063; DEC-P2-27 O2). Events moves no money.

    Its id is the refund id Finance uses (P2FinanceRefundRequest.refund_request_id), so Finance's signed
    `refund.settled` and `refund.failed` facts correlate to exactly this request and its tickets. `amount_minor` is
    Events' figure from the frozen pricing snapshot, used for the second-approver threshold and to check Finance's
    settled amount; Finance recomputes the money itself and is the only ledger."""

    class Kind(models.TextChoices):
        BUYER_REQUEST = "buyer_request", "Buyer request"
        EVENT_CANCELLATION = "event_cancellation", "Event cancellation"
        DISPUTE = "dispute", "Dispute outcome"

    class State(models.TextChoices):
        UNDER_REVIEW = "under_review", "Under review"
        APPROVED = "approved", "Approved, not yet accepted by Finance"
        PROCESSING = "processing", "Accepted by Finance"
        REFUNDED = "refunded", "Refunded"
        REJECTED = "rejected", "Rejected"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="refunds")
    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="refunds")
    organizer = models.ForeignKey(Organizer, on_delete=models.PROTECT, related_name="refunds")
    account_id = models.UUIDField()  # the buyer, who receives the refund
    requested_by_account_id = models.UUIDField()
    kind = models.CharField(max_length=18, choices=Kind.choices)
    state = models.CharField(max_length=12, choices=State.choices)
    version = models.PositiveIntegerField(default=1)
    reason_code = models.CharField(max_length=80)
    currency = models.CharField(max_length=3)
    amount_minor = models.BigIntegerField()
    include_fee = models.BooleanField(default=False)
    approved_by_rule = models.BooleanField(default=False)
    claimed_by_account_id = models.UUIDField(null=True, blank=True)
    first_approver_account_id = models.UUIDField(null=True, blank=True)
    second_approver_account_id = models.UUIDField(null=True, blank=True)
    decided_by_account_id = models.UUIDField(null=True, blank=True)
    decision_reason_code = models.CharField(max_length=80, blank=True, default="")
    finance_accepted_at = models.DateTimeField(null=True, blank=True)
    delivery_attempts = models.PositiveIntegerField(default=0)
    # Audit BE-06: delivery to Finance. A transient failure waits `delivery_next_at` (exponential backoff) and is
    # retried; a permanent Finance refusal (4xx) is counted, and at the configured number of refusals the delivery
    # stops (`delivery_failed_at`, Finance's refusal code) until an operator requeues it. The refund itself stays
    # `approved`: what the buyer is told after a terminal refusal is an owner decision, not this service's.
    delivery_next_at = models.DateTimeField(null=True, blank=True)
    delivery_refusals = models.PositiveIntegerField(default=0)
    delivery_failed_at = models.DateTimeField(null=True, blank=True)
    delivery_failure_code = models.CharField(max_length=80, blank=True, default="")
    journal_id = models.UUIDField(null=True, blank=True)
    failure_class = models.CharField(max_length=80, blank=True, default="")
    created_at = models.DateTimeField(default=timezone.now)
    decided_at = models.DateTimeField(null=True, blank=True)
    settled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(kind__in=["buyer_request", "event_cancellation", "dispute"]),
                                   name="evt_refund_kind"),
            models.CheckConstraint(condition=Q(state__in=["under_review", "approved", "processing", "refunded",
                                                          "rejected", "failed"]), name="evt_refund_state"),
            models.CheckConstraint(condition=Q(amount_minor__gt=0), name="evt_refund_amount"),
            # The requester is never an approver, and the two approvers are different people (EV-R-063).
            models.CheckConstraint(condition=~Q(first_approver_account_id=F("requested_by_account_id"))
                                   & ~Q(second_approver_account_id=F("requested_by_account_id"))
                                   & ~Q(first_approver_account_id=F("account_id"))
                                   & ~Q(second_approver_account_id=F("account_id"))
                                   & ~Q(second_approver_account_id=F("first_approver_account_id")),
                                   name="evt_refund_separation"),
            # An organizer cancellation refunds each order once (EV-R-061: automatic and idempotent).
            models.UniqueConstraint(fields=["order"], condition=Q(kind="event_cancellation"),
                                    name="evt_refund_one_cancellation_per_order"),
        ]
        indexes = [models.Index(fields=["state", "id"], name="evt_refund_state_idx"),
                   models.Index(fields=["account_id", "id"], name="evt_refund_account_idx"),
                   models.Index(fields=["state", "delivery_next_at"], condition=Q(delivery_failed_at__isnull=True),
                                name="evt_refund_delivery_due_idx")]


class RefundRequestTicket(models.Model):
    """A ticket named by a refund request. One open refund per ticket (EV-R-060): `open` ends when the request is
    rejected or fails, so a later request may name the ticket again; a refunded ticket is final."""

    id = models.BigAutoField(primary_key=True)
    refund = models.ForeignKey(RefundRequest, on_delete=models.PROTECT, related_name="items")
    ticket = models.ForeignKey(Ticket, on_delete=models.PROTECT, related_name="refund_items")
    ticket_type_id = models.UUIDField()
    unit_price_minor = models.BigIntegerField()
    open = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["ticket"], condition=Q(open=True), name="evt_refund_one_open_per_ticket"),
            models.UniqueConstraint(fields=["refund", "ticket"], name="evt_refund_ticket_once"),
            models.CheckConstraint(condition=Q(unit_price_minor__gte=0), name="evt_refund_ticket_price"),
        ]


class TicketDispute(models.Model):
    """A buyer's dispute about one of their tickets (EV-R-065; DR-EV-28 and DEC-P2-27 O2; DEC-P2-30 P4).

    Ids and codes only: no free text, no reviewer identity shown to the buyer. One open dispute per ticket (a
    database rule). Staff with a `dispute_review` grant claim and decide it within the policy's outcomes: `dismiss`,
    `refund` (a `dispute` refund under the ordinary refund review; never money here) or `reinstate` (a revoked
    ticket becomes valid again with a new credential). The buyer is never the reviewer."""

    class State(models.TextChoices):
        OPEN = "open", "Open"
        INVESTIGATING = "investigating", "Claimed by a reviewer"
        RESOLVED = "resolved", "Resolved"
        DISMISSED = "dismissed", "Dismissed"

    class Outcome(models.TextChoices):
        DISMISS = "dismiss", "Dismiss"
        REFUND = "refund", "Refund"
        REINSTATE = "reinstate", "Reinstate the ticket"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket = models.ForeignKey(Ticket, on_delete=models.PROTECT, related_name="disputes")
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="disputes")
    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="disputes")
    organizer = models.ForeignKey(Organizer, on_delete=models.PROTECT, related_name="disputes")
    account_id = models.UUIDField()  # the buyer who opened it
    reason_code = models.CharField(max_length=80)
    state = models.CharField(max_length=13, choices=State.choices, default=State.OPEN)
    version = models.PositiveIntegerField(default=1)
    due_at = models.DateTimeField()
    claimed_by_account_id = models.UUIDField(null=True, blank=True)
    decided_by_account_id = models.UUIDField(null=True, blank=True)
    outcome = models.CharField(max_length=9, choices=Outcome.choices, blank=True, default="")
    policy_version = models.CharField(max_length=80, blank=True, default="")
    refund = models.OneToOneField(RefundRequest, null=True, blank=True, on_delete=models.PROTECT,
                                  related_name="dispute")
    created_at = models.DateTimeField(default=timezone.now)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(state__in=["open", "investigating", "resolved", "dismissed"]),
                                   name="evt_dispute_state"),
            models.UniqueConstraint(fields=["ticket"], condition=Q(state__in=["open", "investigating"]),
                                    name="evt_dispute_one_open_per_ticket"),
            # The buyer never claims or decides their own dispute.
            models.CheckConstraint(condition=~Q(claimed_by_account_id=F("account_id"))
                                   & ~Q(decided_by_account_id=F("account_id")), name="evt_dispute_separation"),
            # An open dispute has no outcome; a decided one has its outcome, decider, time and policy version, and
            # only a `refund` outcome names a refund.
            models.CheckConstraint(
                condition=(Q(state__in=["open", "investigating"], outcome="", decided_by_account_id__isnull=True,
                             decided_at__isnull=True, refund__isnull=True)
                           | Q(state="dismissed", outcome="dismiss", decided_by_account_id__isnull=False,
                               decided_at__isnull=False, refund__isnull=True)
                           | Q(state="resolved", outcome="refund", decided_by_account_id__isnull=False,
                               decided_at__isnull=False, refund__isnull=False)
                           | Q(state="resolved", outcome="reinstate", decided_by_account_id__isnull=False,
                               decided_at__isnull=False, refund__isnull=True)),
                name="evt_dispute_decision_shape"),
        ]
        indexes = [models.Index(fields=["state", "due_at", "id"], name="evt_dispute_queue_idx"),
                   models.Index(fields=["account_id", "id"], name="evt_dispute_account_idx")]


class CheckinAssignment(models.Model):
    """A check-in member's explicit assignment to one event (DOC-205 checkin-staff; EV-R-072 scanner assignment).

    Owners and managers may scan any of their organizer's events; a `checkin` member only an event they are assigned
    to, and only while both the membership and the assignment are active."""

    class State(models.TextChoices):
        ACTIVE = "active", "Active"
        REMOVED = "removed", "Removed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="checkin_assignments")
    membership = models.ForeignKey(OrganizerMembership, on_delete=models.PROTECT, related_name="checkin_assignments")
    account_id = models.UUIDField()
    state = models.CharField(max_length=8, choices=State.choices, default=State.ACTIVE)
    assigned_by_account_id = models.UUIDField()
    assigned_at = models.DateTimeField(default=timezone.now)
    removed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["event", "account_id"], condition=Q(state="active"),
                                    name="evt_one_active_checkin_assignment"),
            models.CheckConstraint(condition=Q(state__in=["active", "removed"]), name="evt_checkin_assignment_state"),
        ]


class CheckinAttempt(models.Model):
    """Append-only record of every scan, admitted or refused (EV-R-075). Ids and codes only: never the credential."""

    class Result(models.TextChoices):
        ADMITTED = "admitted", "Admitted"
        ALREADY_ADMITTED = "already_admitted", "Already admitted"
        REVOKED = "revoked", "Revoked"
        REFUNDED = "refunded", "Refunded"
        WRONG_EVENT = "wrong_event", "Wrong event"
        NOT_OPEN = "not_open", "Not open"
        INVALID = "invalid", "Invalid"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="checkin_attempts")
    ticket = models.ForeignKey(Ticket, null=True, blank=True, on_delete=models.PROTECT, related_name="checkin_attempts")
    scanner_account_id = models.UUIDField()
    result = models.CharField(max_length=16, choices=Result.choices)
    gate = models.CharField(max_length=80, blank=True, default="")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.CheckConstraint(
            condition=Q(result__in=["admitted", "already_admitted", "revoked", "refunded", "wrong_event", "not_open",
                                    "invalid"]), name="evt_checkin_attempt_result")]
        indexes = [models.Index(fields=["event", "created_at"], name="evt_checkin_attempt_idx")]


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
                                               name="evt_idempotency_unique")]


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
        db_table = "events_audit_event"


class AuditDelivery(models.Model):
    event = models.OneToOneField(AuditEvent, primary_key=True, on_delete=models.PROTECT)
    attempts = models.PositiveIntegerField(default=0)
    delivered_at = models.DateTimeField(null=True)
    next_attempt_at = models.DateTimeField(default=timezone.now)

