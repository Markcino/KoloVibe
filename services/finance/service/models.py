"""Finance-owned ledger core (DR-FIN-02, DR-FIN-03, DR-FIN-07; FIN ERD section 2, F1).

One double-entry, append-only, hash-chained ledger. Amounts are positive integer minor units with an explicit side;
there is no float column and no stored authoritative balance. Only sandbox books can exist: the database itself
refuses any other environment, so a live book needs a reviewed migration and its own approval (DR-FIN-07).
Journals and postings cannot be updated or deleted (migration 0003 installs the refusing triggers).
"""
import uuid

from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class Currency(models.Model):
    """Only currencies the reviewed Finance policy lists (DR-FIN-10); the exponent is the ISO 4217 minor unit."""
    code = models.CharField(max_length=3, primary_key=True)
    minor_exponent = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(minor_exponent__lte=4), name="fin_currency_exponent")]


class Book(models.Model):
    class Environment(models.TextChoices):
        SANDBOX = "sandbox", "Sandbox"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    environment = models.CharField(max_length=8, choices=Environment.choices, default=Environment.SANDBOX)
    label = models.CharField(max_length=80, unique=True)
    base_currency = models.ForeignKey(Currency, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        # DR-FIN-07: no live book can be created by this schema; it needs a reviewed migration and approval.
        constraints = [models.CheckConstraint(condition=Q(environment="sandbox"), name="fin_book_sandbox_only")]


class Account(models.Model):
    """A ledger account. The chart itself needs independent sign-off (DR-FIN-04); none is seeded here."""

    class Type(models.TextChoices):
        ASSET = "asset", "Asset"
        LIABILITY = "liability", "Liability"
        EQUITY = "equity", "Equity"
        REVENUE = "revenue", "Revenue"
        EXPENSE = "expense", "Expense"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    book = models.ForeignKey(Book, on_delete=models.PROTECT, related_name="accounts")
    code = models.CharField(max_length=16)
    name = models.CharField(max_length=120)
    type = models.CharField(max_length=10, choices=Type.choices)
    currency = models.ForeignKey(Currency, on_delete=models.PROTECT, related_name="+")
    subledger_key = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["book", "code", "subledger_key", "currency"], name="fin_account_unique"),
            models.CheckConstraint(condition=Q(type__in=["asset", "liability", "equity", "revenue", "expense"]),
                                   name="fin_account_type"),
        ]


class Period(models.Model):
    """`open → closing → closed`, never reopened. A closed period accepts no journal (INV-09)."""

    class State(models.TextChoices):
        OPEN = "open", "Open"
        CLOSING = "closing", "Closing"
        CLOSED = "closed", "Closed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    book = models.ForeignKey(Book, on_delete=models.PROTECT, related_name="periods")
    label = models.CharField(max_length=40)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    state = models.CharField(max_length=8, choices=State.choices, default=State.OPEN)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["book", "label"], name="fin_period_label"),
            models.CheckConstraint(condition=Q(ends_at__gt=F("starts_at")), name="fin_period_range"),
            models.CheckConstraint(condition=Q(state__in=["open", "closing", "closed"]), name="fin_period_state"),
        ]


class Journal(models.Model):
    """An append-only, hash-chained journal. `seq` is gap-free per book; `hash` covers `prev_hash` and the content."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    book = models.ForeignKey(Book, on_delete=models.PROTECT, related_name="journals")
    seq = models.PositiveBigIntegerField()
    kind = models.CharField(max_length=40)
    template = models.CharField(max_length=40)
    period = models.ForeignKey(Period, on_delete=models.PROTECT, related_name="journals")
    reverses = models.OneToOneField("self", null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="reversed_by")
    idempotency_key = models.CharField(max_length=128)
    content_digest = models.CharField(max_length=64)
    source_ref = models.CharField(max_length=128, blank=True, default="")
    policy_hashes = models.JSONField(default=list)
    created_at = models.DateTimeField(default=timezone.now)
    prev_hash = models.CharField(max_length=64)
    hash = models.CharField(max_length=64, unique=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["book", "seq"], name="fin_journal_seq"),
            models.UniqueConstraint(fields=["book", "idempotency_key"], name="fin_journal_idempotency"),
            models.CheckConstraint(condition=Q(seq__gte=1), name="fin_journal_seq_positive"),
        ]


class Posting(models.Model):
    class Side(models.TextChoices):
        DEBIT = "debit", "Debit"
        CREDIT = "credit", "Credit"

    id = models.BigAutoField(primary_key=True)
    journal = models.ForeignKey(Journal, on_delete=models.PROTECT, related_name="postings")
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="postings")
    side = models.CharField(max_length=6, choices=Side.choices)
    amount_minor = models.BigIntegerField()
    currency = models.ForeignKey(Currency, on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(amount_minor__gt=0), name="fin_posting_positive"),
            models.CheckConstraint(condition=Q(side__in=["debit", "credit"]), name="fin_posting_side"),
        ]


class BalanceProjection(models.Model):
    """Non-authoritative: debits minus credits up to `as_of_seq`. The verifier proves it equals the postings."""
    account = models.OneToOneField(Account, primary_key=True, on_delete=models.PROTECT, related_name="projection")
    as_of_seq = models.PositiveBigIntegerField(default=0)
    balance_minor = models.BigIntegerField(default=0)


class Payment(models.Model):
    """A sandbox ticket payment for one Events order (DEC-P2-24: Finance is the only monetary authority).

    Events asks for it with the order's total and pricing-snapshot digest; Finance reads the snapshot from Events,
    recomputes the split from the cited fee policy and refuses a mismatch. Only Finance settles it, and a success
    posts exactly one journal. The schema permits the sandbox provider only; a live provider needs a separately
    reviewed migration and approval.
    """

    class State(models.TextChoices):
        CREATED = "created", "Created"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order_id = models.UUIDField(unique=True)
    buyer_id = models.UUIDField()
    event_id = models.UUIDField()
    organizer_id = models.UUIDField()
    provider = models.CharField(max_length=16, default="sandbox")
    currency = models.CharField(max_length=3)
    amount_minor = models.BigIntegerField()
    organizer_payable_minor = models.BigIntegerField()
    platform_fee_minor = models.BigIntegerField()
    fee_policy_id = models.UUIDField()
    pricing_snapshot_hash = models.CharField(max_length=64)
    state = models.CharField(max_length=9, choices=State.choices, default=State.CREATED)
    version = models.PositiveIntegerField(default=1)
    expires_at = models.DateTimeField()
    journal = models.OneToOneField(Journal, null=True, blank=True, on_delete=models.PROTECT, related_name="payment")
    failure_code = models.CharField(max_length=80, blank=True, default="")
    created_at = models.DateTimeField(default=timezone.now)
    settled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(state__in=["created", "succeeded", "failed"]), name="fin_payment_state"),
            models.CheckConstraint(condition=Q(provider="sandbox"), name="fin_payment_sandbox_only"),
            models.CheckConstraint(
                condition=Q(amount_minor__gt=0, organizer_payable_minor__gte=0, platform_fee_minor__gte=0,
                            amount_minor=F("organizer_payable_minor") + F("platform_fee_minor")),
                name="fin_payment_split"),
            # A journal exists exactly when the payment succeeded.
            models.CheckConstraint(condition=Q(state="succeeded", journal__isnull=False)
                                   | (~Q(state="succeeded") & Q(journal__isnull=True)), name="fin_payment_journal"),
        ]
        indexes = [models.Index(fields=["buyer_id", "id"], name="fin_payment_buyer_idx")]


class PaymentFact(models.Model):
    """The Finance outbox of payment outcomes for Events (catalogue transport.finance_to_events_outcomes).

    Written in the same transaction as the outcome. `aggregate_version` is the payment's version after the change,
    so a consumer can order facts and detect gaps. service/fact_publisher.py sends committed rows to Events over
    RabbitMQ and sets `published_at` (issue 383); the partial index keeps the unpublished scan small."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    type = models.CharField(max_length=64)
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="facts")
    aggregate_version = models.PositiveIntegerField()
    occurred_at = models.DateTimeField()
    data = models.JSONField()
    payload_hash = models.CharField(max_length=64)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["payment", "aggregate_version"], name="fin_payment_fact_once")]
        indexes = [models.Index(fields=["occurred_at", "aggregate_version"], condition=Q(published_at__isnull=True),
                                name="fin_payment_fact_unpublished")]


class Refund(models.Model):
    """A sandbox refund of named tickets of one succeeded payment (issue 319; DEC-P2-27 O2; DEC-P2-24).

    Its id is the Events refund request id (DOC-205 P2FinanceRefundRequest.refund_request_id), so the
    `refund.settled` / `refund.failed` facts correlate to exactly one Events request. Every amount is Finance's own:
    unit prices from the digest-bound pricing snapshot of this payment, bounded by this payment's split and by every
    refund not failed. `organizer_payable_minor` reverses ticket proceeds payable, `platform_fee_minor` the platform
    fee (kept on a buyer request, refunded once on an organizer cancellation). Only the sandbox simulator settles it,
    and a settlement posts exactly one journal. The identifying and monetary columns never change and the state moves
    only created -> settled or created -> failed (migration 0012)."""

    class State(models.TextChoices):
        CREATED = "created", "Created"
        SETTLED = "settled", "Settled"
        FAILED = "failed", "Failed"

    class Kind(models.TextChoices):
        BUYER_REQUEST = "buyer_request", "Buyer request"
        EVENT_CANCELLATION = "event_cancellation", "Event cancellation"
        DISPUTE = "dispute", "Dispute"

    id = models.UUIDField(primary_key=True)
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="refunds")
    order_id = models.UUIDField()
    kind = models.CharField(max_length=18, choices=Kind.choices)
    reason_code = models.CharField(max_length=80)
    policy_id = models.UUIDField()
    request_hash = models.CharField(max_length=64)
    provider = models.CharField(max_length=16, default="sandbox")
    currency = models.CharField(max_length=3)
    amount_minor = models.BigIntegerField()
    organizer_payable_minor = models.BigIntegerField()
    platform_fee_minor = models.BigIntegerField()
    state = models.CharField(max_length=7, choices=State.choices, default=State.CREATED)
    version = models.PositiveIntegerField(default=1)
    journal = models.OneToOneField(Journal, null=True, blank=True, on_delete=models.PROTECT, related_name="refund")
    failure_class = models.CharField(max_length=80, blank=True, default="")
    created_at = models.DateTimeField(default=timezone.now)
    settled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(state__in=["created", "settled", "failed"]), name="fin_refund_state"),
            models.CheckConstraint(condition=Q(kind__in=["buyer_request", "event_cancellation", "dispute"]),
                                   name="fin_refund_kind"),
            models.CheckConstraint(condition=Q(provider="sandbox"), name="fin_refund_sandbox_only"),
            models.CheckConstraint(
                condition=Q(amount_minor__gt=0, organizer_payable_minor__gte=0, platform_fee_minor__gte=0,
                            amount_minor=F("organizer_payable_minor") + F("platform_fee_minor")),
                name="fin_refund_split"),
            # O2: a buyer request never returns the platform fee; no owner decision returns it on a dispute either.
            models.CheckConstraint(condition=~Q(kind__in=["buyer_request", "dispute"]) | Q(platform_fee_minor=0),
                                   name="fin_refund_buyer_keeps_fee"),
            models.CheckConstraint(condition=Q(state="settled", journal__isnull=False, settled_at__isnull=False)
                                   | (~Q(state="settled") & Q(journal__isnull=True)), name="fin_refund_journal"),
            models.CheckConstraint(condition=~Q(state="failed") | ~Q(failure_class=""), name="fin_refund_failure"),
        ]
        indexes = [models.Index(fields=["payment", "state"], name="fin_refund_payment_idx")]


class RefundTicket(models.Model):
    """A ticket a refund names, priced from the payment's snapshot. One refund not failed per ticket: `open` ends only
    when its refund fails, so a later request may name the ticket again."""
    id = models.BigAutoField(primary_key=True)
    refund = models.ForeignKey(Refund, on_delete=models.PROTECT, related_name="tickets")
    ticket_id = models.UUIDField()
    ticket_type_id = models.UUIDField()
    unit_price_minor = models.BigIntegerField()
    open = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["ticket_id"], condition=Q(open=True), name="fin_refund_ticket_open_once"),
            models.UniqueConstraint(fields=["refund", "ticket_id"], name="fin_refund_ticket_once"),
            models.CheckConstraint(condition=Q(unit_price_minor__gte=0), name="fin_refund_ticket_price"),
        ]


class RefundFact(models.Model):
    """The Finance outbox of refund outcomes for Events, like PaymentFact: written with the outcome, the aggregate is
    the refund, and service/fact_publisher.py sends committed rows. Only `published_at` may ever change."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    type = models.CharField(max_length=64)
    refund = models.ForeignKey(Refund, on_delete=models.PROTECT, related_name="facts")
    aggregate_version = models.PositiveIntegerField()
    occurred_at = models.DateTimeField()
    data = models.JSONField()
    payload_hash = models.CharField(max_length=64)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["refund", "aggregate_version"], name="fin_refund_fact_once")]
        indexes = [models.Index(fields=["occurred_at", "aggregate_version"], condition=Q(published_at__isnull=True),
                                name="fin_refund_fact_unpublished")]


class PaymentProviderSubmission(models.Model):
    """Append-only proof of the deterministic request sent through one approved payment adapter."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    payment = models.OneToOneField(Payment, on_delete=models.PROTECT, related_name="provider_submission")
    provider = models.CharField(max_length=16)
    provider_reference = models.CharField(max_length=128)
    idempotency_key = models.CharField(max_length=128)
    request_hash = models.CharField(max_length=64)
    submitted_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(provider="sandbox"), name="fin_payment_submission_sandbox"),
            models.UniqueConstraint(fields=["provider", "provider_reference"],
                                    name="fin_payment_submission_reference"),
            models.UniqueConstraint(fields=["provider", "idempotency_key"],
                                    name="fin_payment_submission_idempotency"),
        ]


class PaymentProviderOutcome(models.Model):
    """The one terminal provider outcome accepted for a payment, after all Finance-side comparisons pass."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    payment = models.OneToOneField(Payment, on_delete=models.PROTECT, related_name="provider_outcome")
    provider = models.CharField(max_length=16)
    event_id = models.CharField(max_length=128)
    provider_reference = models.CharField(max_length=128)
    state = models.CharField(max_length=9, choices=Payment.State.choices)
    amount_minor = models.BigIntegerField()
    currency = models.CharField(max_length=3)
    reason_code = models.CharField(max_length=80, blank=True, default="")
    outcome_hash = models.CharField(max_length=64)
    occurred_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(provider="sandbox"), name="fin_payment_outcome_sandbox"),
            models.CheckConstraint(condition=Q(state__in=["succeeded", "failed"]),
                                   name="fin_payment_outcome_state"),
            models.CheckConstraint(condition=Q(amount_minor__gt=0), name="fin_payment_outcome_positive"),
            models.UniqueConstraint(fields=["provider", "event_id"], name="fin_payment_outcome_event"),
            models.UniqueConstraint(fields=["provider", "provider_reference"],
                                    name="fin_payment_outcome_reference"),
        ]


class PaymentWebhookReceipt(models.Model):
    """Append-only webhook replay key. A same event id with different bytes is an integrity conflict."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    provider = models.CharField(max_length=16)
    event_id = models.CharField(max_length=128)
    payload_hash = models.CharField(max_length=64)
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="webhook_receipts")
    received_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(provider="sandbox"), name="fin_payment_webhook_sandbox"),
            models.UniqueConstraint(fields=["provider", "event_id"], name="fin_payment_webhook_event_once"),
        ]


class PaymentReconciliationRun(models.Model):
    """One immutable daily statement revision per sandbox provider.

    A corrected statement for a completed day creates a new revision; identical statement bytes return the existing
    revision. Current and future UTC days are refused before a run is created.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    provider = models.CharField(max_length=16)
    reconciliation_date = models.DateField()
    revision = models.PositiveIntegerField(default=1)
    supersedes = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    input_hash = models.CharField(max_length=64)
    completed_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(provider="sandbox"), name="fin_payment_reconciliation_sandbox"),
            models.CheckConstraint(condition=Q(revision__gte=1), name="fin_payment_reconciliation_revision"),
            models.UniqueConstraint(fields=["provider", "reconciliation_date", "revision"],
                                    name="fin_payment_reconciliation_revision_once"),
            models.UniqueConstraint(fields=["provider", "reconciliation_date", "input_hash"],
                                    name="fin_payment_reconciliation_input_once"),
        ]


class PaymentReconciliationDayLock(models.Model):
    """Stable provider/day row used only to serialize reconciliation creation across concurrent workers."""
    provider = models.CharField(max_length=16)
    reconciliation_date = models.DateField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(provider="sandbox"), name="fin_payment_reconciliation_lock_sandbox"),
            models.UniqueConstraint(fields=["provider", "reconciliation_date"],
                                    name="fin_payment_reconciliation_day_lock"),
        ]


class PaymentReconciliationRecord(models.Model):
    """An immutable per-reference result. Reconciliation never posts, reverses or repairs a journal."""
    class State(models.TextChoices):
        MATCHING = "matching", "Matching"
        UNMATCHED = "unmatched", "Unmatched"
        EXCEPTION = "exception", "Exception"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    run = models.ForeignKey(PaymentReconciliationRun, on_delete=models.PROTECT, related_name="records")
    provider_reference = models.CharField(max_length=128)
    payment = models.ForeignKey(Payment, null=True, blank=True, on_delete=models.PROTECT,
                                related_name="reconciliation_records")
    state = models.CharField(max_length=9, choices=State.choices)
    expected = models.JSONField()
    observed = models.JSONField()
    reason_codes = models.JSONField(default=list)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["run", "provider_reference"],
                                    name="fin_payment_reconciliation_reference_once"),
            models.CheckConstraint(condition=Q(state__in=["matching", "unmatched", "exception"]),
                                   name="fin_payment_reconciliation_state"),
        ]


# ---- P5-02: revenue records, Points snapshots and allocation runs (#314; FN-R-009, 020, 021, 030 to 034) -------------
class InboxEvent(models.Model):
    """One signed domain-v1 event Finance accepted (service/inbox.py). Append-only (migration 0006): the row and its
    effect commit together, so a redelivery finds it and never repeats the effect."""
    id = models.BigAutoField(primary_key=True)
    producer = models.CharField(max_length=40)
    event_id = models.UUIDField()
    type = models.CharField(max_length=100)
    envelope_digest = models.CharField(max_length=64)
    received_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["producer", "event_id"], name="fin_inbox_event_once")]


REVENUE_SOURCE_CLASSES = ("network_advertising", "direct_advertising", "sponsorship", "ticket_platform_fee",
                          "ticket_face_value", "refund_or_chargeback", "other")


class RevenueRecord(models.Model):
    """A revenue record from a signed producer event (FN-R-020), unique per producer reference (FN-R-021).

    `recorded` is the only state any code reaches today: recognition, collection and reconciliation need the
    recognition rule (DR-FIN-12) and the reconciliation slice, so no journal is posted for a record. Its source,
    amount and currency can never change, it cannot be deleted, and its state only moves one step forward
    (migration 0006). A frozen column named in an UPDATE is refused even with its old value: save with
    `update_fields`."""

    class State(models.TextChoices):
        RECORDED = "recorded", "Recorded"
        RECOGNIZED = "recognized", "Recognized"
        COLLECTED = "collected", "Collected"
        RECONCILED = "reconciled", "Reconciled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source_class = models.CharField(max_length=24)
    producer = models.CharField(max_length=40)
    provider_reference = models.CharField(max_length=128)
    evidence_id = models.UUIDField()
    evidence_hash = models.CharField(max_length=64)
    currency = models.CharField(max_length=3)
    amount_minor = models.BigIntegerField()
    state = models.CharField(max_length=10, choices=State.choices, default=State.RECORDED)
    inbox_event = models.OneToOneField(InboxEvent, on_delete=models.PROTECT, related_name="revenue_record")
    recorded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["producer", "provider_reference"], name="fin_revenue_reference_once"),
            models.CheckConstraint(condition=Q(amount_minor__gt=0), name="fin_revenue_positive"),
            models.CheckConstraint(condition=Q(source_class__in=REVENUE_SOURCE_CLASSES), name="fin_revenue_class"),
            models.CheckConstraint(condition=Q(state__in=["recorded", "recognized", "collected", "reconciled"]),
                                   name="fin_revenue_state"),
        ]


class PointsSnapshot(models.Model):
    """A finalized eligible-Points snapshot that a signed Points event announced before DEC-P2-27 O11.

    Retained, append-only, and never read: O11 makes the allocation basis finalized qualified views per creator, never
    Points, so Finance no longer accepts this event (service/inbox.py) and no run can use one. Removing the tables
    needs its own reviewed migration. Nothing here or anywhere in Finance gives a point a money value."""
    snapshot_id = models.UUIDField(primary_key=True)
    period_id = models.UUIDField()
    rule_version = models.CharField(max_length=80)
    snapshot_hash = models.CharField(max_length=64)
    inbox_event = models.OneToOneField(InboxEvent, on_delete=models.PROTECT, related_name="points_snapshot")
    announced_at = models.DateTimeField(default=timezone.now)


class PointsSnapshotLoad(models.Model):
    """Exists only once the snapshot's rows have been verified against its signed hash and stored. Append-only."""
    snapshot = models.OneToOneField(PointsSnapshot, primary_key=True, on_delete=models.PROTECT, related_name="load")
    row_count = models.PositiveIntegerField()
    total_points = models.BigIntegerField()
    loaded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(total_points__gte=0), name="fin_snapshot_total")]


class PointsSnapshotRow(models.Model):
    """One account's eligible points in a snapshot: a weight, never an amount. Append-only."""
    id = models.BigAutoField(primary_key=True)
    snapshot = models.ForeignKey(PointsSnapshot, on_delete=models.PROTECT, related_name="rows")
    account_id = models.UUIDField()
    eligible_points = models.BigIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["snapshot", "account_id"], name="fin_snapshot_row_once"),
            models.CheckConstraint(condition=Q(eligible_points__gt=0), name="fin_snapshot_row_positive"),
        ]


class ViewsSnapshot(models.Model):
    """A finalized qualified-views-per-creator snapshot for one calendar month, announced by a signed Engagement event
    (DEC-P2-27 O11: the allocation basis is finalized qualified views per creator, never Points).

    A qualified view is a relative, non-cash weight: nothing in Finance gives a view a money value. The rows are
    accepted only when they hash to the signed `snapshot_hash` (ViewsSnapshotLoad). Append-only (migration 0012)."""
    snapshot_id = models.UUIDField(primary_key=True)
    period = models.CharField(max_length=7)  # calendar month, "YYYY-MM" (policy `allocation_period: calendar_month`)
    rule_version = models.CharField(max_length=80)
    snapshot_hash = models.CharField(max_length=64)
    inbox_event = models.OneToOneField(InboxEvent, on_delete=models.PROTECT, related_name="views_snapshot")
    announced_at = models.DateTimeField(default=timezone.now)

    class Meta:
        # One finalized snapshot per month: a second, different one for the same month would make a run ambiguous.
        constraints = [models.UniqueConstraint(fields=["period"], name="fin_views_snapshot_period_once")]


class ViewsSnapshotLoad(models.Model):
    """Exists only once the snapshot's rows have been verified against its signed hash and stored. Append-only."""
    snapshot = models.OneToOneField(ViewsSnapshot, primary_key=True, on_delete=models.PROTECT, related_name="load")
    row_count = models.PositiveIntegerField()
    total_views = models.BigIntegerField()
    loaded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(total_views__gte=0), name="fin_views_snapshot_total")]


class ViewsSnapshotRow(models.Model):
    """One creator account's finalized qualified views in a snapshot: a weight, never an amount. Append-only."""
    id = models.BigAutoField(primary_key=True)
    snapshot = models.ForeignKey(ViewsSnapshot, on_delete=models.PROTECT, related_name="rows")
    creator_account_id = models.UUIDField()
    qualified_views = models.BigIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["snapshot", "creator_account_id"], name="fin_views_row_once"),
            models.CheckConstraint(condition=Q(qualified_views__gt=0), name="fin_views_row_positive"),
        ]


class SharingPolicyVersion(models.Model):
    """A revenue-sharing policy version (FIN accounting design 5.1; FN-R-030, FN-R-031).

    Every parameter is required and nothing is defaulted, in code or here. The 40/60 split is a provisional owner
    direction (DEC-P2-05) that only an approved version can carry. Only `sandbox_fixture` versions can exist. The
    parameters, their hash and the author can never change (migration 0006); a change is a new version.

    Status moves only draft -> submitted -> approved -> superseded. Once approved, the approval columns never change;
    superseding sets only `effective_until` (the next version's start), after which nothing changes. At most one
    version is approved at a time, so the version in force at any instant is unique. The database refuses any other
    change, and a frozen column named in an UPDATE is refused even with its old value: save with `update_fields`."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Submitted"
        APPROVED = "approved", "Approved"
        SUPERSEDED = "superseded", "Superseded"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    label = models.CharField(max_length=80, unique=True)
    environment = models.CharField(max_length=16, default="sandbox_fixture")
    parameters = models.JSONField()
    content_hash = models.CharField(max_length=64)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    author_id = models.UUIDField()
    approver_id = models.UUIDField(null=True, blank=True)
    independent_evidence_ref = models.CharField(max_length=128, blank=True, default="")
    effective_from = models.DateTimeField(null=True, blank=True)
    effective_until = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["environment"], condition=Q(status="approved"),
                                    name="fin_sharing_policy_one_approved"),
            # Only a superseded version has an end, and it ends after it starts.
            models.CheckConstraint(
                condition=Q(status="superseded", effective_until__gt=F("effective_from"))
                | (~Q(status="superseded") & Q(effective_until__isnull=True)),
                name="fin_sharing_policy_window"),
            models.CheckConstraint(condition=Q(environment="sandbox_fixture"), name="fin_sharing_policy_sandbox"),
            models.CheckConstraint(condition=Q(status__in=["draft", "submitted", "approved", "superseded"]),
                                   name="fin_sharing_policy_status"),
            # An approved (or later superseded) version names a different approver, independent evidence and a start.
            models.CheckConstraint(
                condition=~Q(status__in=["approved", "superseded"]) | (Q(approver_id__isnull=False, effective_from__isnull=False,
                                                     approved_at__isnull=False)
                                                   & ~Q(independent_evidence_ref="") & ~Q(approver_id=F("author_id"))),
                name="fin_sharing_policy_approval"),
        ]


class AllocationRun(models.Model):
    """A computed creator-pool allocation for one closed calendar-month ledger period and currency (FIN accounting
    design 5.3; DEC-P2-27 O11). Immutable and append-only: review, approval and posting (T5) are later, separate
    records, and an operator can never edit a figure (FN-R-040). The weights are the period's finalized qualified
    views per creator; `hold_until` is the end of the hold on these new allocations (O11: 30 days, from the policy)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    idempotency_key = models.CharField(max_length=128, unique=True)
    policy_version = models.ForeignKey(SharingPolicyVersion, on_delete=models.PROTECT, related_name="runs")
    policy_hash = models.CharField(max_length=64)
    period = models.ForeignKey(Period, on_delete=models.PROTECT, related_name="allocation_runs")
    basis_snapshot = models.ForeignKey(ViewsSnapshot, on_delete=models.PROTECT, related_name="runs")
    snapshot_hash = models.CharField(max_length=64)
    currency = models.CharField(max_length=3)
    hold_days = models.PositiveSmallIntegerField()
    hold_until = models.DateTimeField()
    revenue_total_minor = models.BigIntegerField()
    creator_pool_minor = models.BigIntegerField()
    platform_share_minor = models.BigIntegerField()
    total_weight = models.BigIntegerField()
    inputs_hash = models.CharField(max_length=64)
    run_hash = models.CharField(max_length=64)
    computed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(revenue_total_minor__gt=0, creator_pool_minor__gte=0, platform_share_minor__gte=0,
                            total_weight__gt=0,
                            revenue_total_minor=F("creator_pool_minor") + F("platform_share_minor")),
                name="fin_allocation_run_conserves"),
            # A month's pool in one currency is allocated once; a correction is a later, reviewed correction run.
            models.UniqueConstraint(fields=["period", "currency"], name="fin_allocation_run_period_once"),
            models.CheckConstraint(condition=Q(hold_days__gt=0, hold_until__gt=F("computed_at")),
                                   name="fin_allocation_run_hold"),
        ]


class AllocationRunRevenue(models.Model):
    """The revenue records a run allocated. A record enters at most one run. Append-only."""
    id = models.BigAutoField(primary_key=True)
    run = models.ForeignKey(AllocationRun, on_delete=models.PROTECT, related_name="revenue")
    revenue_record = models.OneToOneField(RevenueRecord, on_delete=models.PROTECT, related_name="allocation")


class AllocationLine(models.Model):
    """One payee's share: floor(pool x weight / total weight), plus one minor unit when its remainder ranks within the
    units left over (largest remainder, ties by ascending account id). Append-only."""
    id = models.BigAutoField(primary_key=True)
    run = models.ForeignKey(AllocationRun, on_delete=models.PROTECT, related_name="lines")
    account_id = models.UUIDField()
    weight = models.BigIntegerField()
    floor_minor = models.BigIntegerField()
    remainder = models.BigIntegerField()
    rank = models.PositiveIntegerField()
    adjustment_minor = models.PositiveSmallIntegerField()
    amount_minor = models.BigIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["run", "account_id"], name="fin_allocation_line_once"),
            models.UniqueConstraint(fields=["run", "rank"], name="fin_allocation_line_rank"),
            models.CheckConstraint(condition=Q(weight__gt=0, floor_minor__gte=0, remainder__gte=0,
                                               adjustment_minor__lte=1,
                                               amount_minor=F("floor_minor") + F("adjustment_minor")),
                                   name="fin_allocation_line_sum"),
        ]


# ---- DEC-P2-30 P6 and P7 (#314): Finance authority grants and period close -------------------------------------------
# Every table below is insert-only for the runtime role (infra/postgres/schema_isolation.sql grants Finance SELECT and
# INSERT only, unless a column is named there) and append-only in the database itself (migration 0013). A grant's
# history is therefore its rows: a change request, one decision, and the grant or revocation the decision created.
FINANCE_GRANTS = ("fin_preparer", "fin_approver", "fin_releaser", "fin_reconciler", "fin_policy_author",
                  "fin_policy_approver", "fin_auditor", "fin_fraud")
GRANT_ENVIRONMENTS = ("sandbox",)  # DR-FIN-07: sandbox and live books stay separate; no live grant can exist yet


class FinanceGrantChange(models.Model):
    """A request by one administrator to grant or revoke one Finance grant (DR-FIN-06, DR-FIN-41; DEC-P2-30 P6).

    It has no effect until a second, different administrator decides it (FinanceGrantDecision). The requester can
    never be the grant's subject (no self-grant). `request_digest` binds the decision to this exact content."""

    class Action(models.TextChoices):
        GRANT = "grant", "Grant"
        REVOKE = "revoke", "Revoke"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    action = models.CharField(max_length=6, choices=Action.choices)
    account_id = models.UUIDField()
    grant = models.CharField(max_length=24)
    environment = models.CharField(max_length=8, default="sandbox")
    reason_code = models.CharField(max_length=64)
    requested_by = models.UUIDField()
    request_digest = models.CharField(max_length=64)
    requested_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(action__in=["grant", "revoke"]), name="fin_grant_change_action"),
            models.CheckConstraint(condition=Q(grant__in=FINANCE_GRANTS), name="fin_grant_change_grant"),
            models.CheckConstraint(condition=Q(environment__in=GRANT_ENVIRONMENTS), name="fin_grant_change_sandbox"),
            models.CheckConstraint(condition=~Q(requested_by=F("account_id")), name="fin_grant_change_not_self"),
        ]
        indexes = [models.Index(fields=["account_id", "grant", "environment"], name="fin_grant_change_subject_idx")]


class FinanceGrantDecision(models.Model):
    """The one decision on a grant change, by a second administrator. The requester and subject are copied from the
    change so the database itself refuses a decision by either of them (two administrators, no self-approval)."""

    class Outcome(models.TextChoices):
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    change = models.OneToOneField(FinanceGrantChange, primary_key=True, on_delete=models.PROTECT,
                                  related_name="decision")
    outcome = models.CharField(max_length=8, choices=Outcome.choices)
    requested_by = models.UUIDField()
    account_id = models.UUIDField()
    decided_by = models.UUIDField()
    decided_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(outcome__in=["approved", "rejected"]), name="fin_grant_decision_outcome"),
            models.CheckConstraint(condition=~Q(decided_by=F("requested_by")) & ~Q(decided_by=F("account_id")),
                                   name="fin_grant_decision_second_administrator"),
        ]


class FinanceGrant(models.Model):
    """One Finance grant held by one named account in one book environment, created by an approved grant change.
    It is active until a FinanceGrantRevocation names it; a later re-grant is a new row."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account_id = models.UUIDField()
    grant = models.CharField(max_length=24)
    environment = models.CharField(max_length=8, default="sandbox")
    change = models.OneToOneField(FinanceGrantChange, on_delete=models.PROTECT, related_name="granted")
    granted_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(grant__in=FINANCE_GRANTS), name="fin_grant_grant"),
            models.CheckConstraint(condition=Q(environment__in=GRANT_ENVIRONMENTS), name="fin_grant_sandbox"),
        ]
        indexes = [models.Index(fields=["account_id", "environment"], name="fin_grant_account_idx")]


class FinanceGrantRevocation(models.Model):
    """Ends one grant, from an approved revoke change. A grant is revoked at most once."""
    grant = models.OneToOneField(FinanceGrant, primary_key=True, on_delete=models.PROTECT, related_name="revocation")
    change = models.OneToOneField(FinanceGrantChange, on_delete=models.PROTECT, related_name="revoked")
    revoked_at = models.DateTimeField(default=timezone.now)


class PeriodCloseRequest(models.Model):
    """A `fin_preparer`'s request to close one period (DR-FIN-13; DEC-P2-30 P7). Moves the period open -> closing."""
    period = models.OneToOneField(Period, primary_key=True, on_delete=models.PROTECT, related_name="close_request")
    requested_by = models.UUIDField()
    requested_at = models.DateTimeField(default=timezone.now)


class PeriodCloseApproval(models.Model):
    """A different `fin_approver`'s approval of the close (DEC-P2-30 P7). Moves the period closing -> closed, once.
    The requester is copied so the database refuses an approval by the same person."""
    period = models.OneToOneField(Period, primary_key=True, on_delete=models.PROTECT, related_name="close_approval")
    requested_by = models.UUIDField()
    approved_by = models.UUIDField()
    approved_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.CheckConstraint(condition=~Q(approved_by=F("requested_by")),
                                              name="fin_period_close_two_people")]


FINANCE_AUTHORITY_AUDIT_KINDS = ("grant_change_requested", "grant_change_approved", "grant_change_rejected",
                                 "grant_list_read", "grant_change_list_read", "period_close_requested",
                                 "period_close_approved", "period_list_read")


class FinanceAuthorityAudit(models.Model):
    """Append-only evidence of every grant change, period close and staff read, written in the same transaction as the
    effect. Identifiers and a digest only: no amounts, no personal data."""
    id = models.BigAutoField(primary_key=True)
    kind = models.CharField(max_length=32)
    actor_id = models.UUIDField()
    subject_type = models.CharField(max_length=16)
    subject_id = models.UUIDField(null=True, blank=True)
    account_id = models.UUIDField(null=True, blank=True)
    detail_digest = models.CharField(max_length=64, blank=True, default="")
    occurred_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(kind__in=FINANCE_AUTHORITY_AUDIT_KINDS), name="fin_authority_audit_kind"),
            models.CheckConstraint(condition=Q(subject_type__in=["grant_change", "grant", "period", "book"]),
                                   name="fin_authority_audit_subject"),
        ]


class FinanceStaffIdempotency(models.Model):
    """The stored answer to one Finance staff write (service/staff_api.py), so a retry with the same Idempotency-Key
    and the same command returns it again without a new proof and without applying the effect twice. The key is kept
    only as an HMAC digest. Insert-only and append-only (migration 0015)."""
    id = models.BigAutoField(primary_key=True)
    actor_id = models.UUIDField()
    operation = models.CharField(max_length=40)
    key_digest = models.CharField(max_length=64)
    payload_digest = models.CharField(max_length=64)
    status = models.PositiveSmallIntegerField()
    body = models.JSONField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["actor_id", "operation", "key_digest"],
                                               name="fin_staff_idempotency_key")]


class FinanceStaffAttempt(models.Model):
    """One counted Finance staff request, for the per-actor budget in service/staff_api.py. Only an HMAC of the actor
    and budget is stored. Insert-only and append-only (migration 0015): a window is counted, never updated."""
    id = models.BigAutoField(primary_key=True)
    key_digest = models.CharField(max_length=64)
    attempted_at = models.DateTimeField(default=timezone.now)

    class Meta:
        indexes = [models.Index(fields=["key_digest", "attempted_at"], name="fin_staff_attempt_idx")]
