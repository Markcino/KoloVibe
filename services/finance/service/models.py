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


class BusinessEvent(models.Model):
    """The inbox (INV-07): one row per producer event, written in the same transaction as its journal, so a replayed
    or concurrently redelivered event takes effect exactly once. Only identifiers and a digest are kept, never the
    producer's raw payload."""
    id = models.BigAutoField(primary_key=True)
    producer = models.CharField(max_length=32)
    event_id = models.UUIDField()
    type = models.CharField(max_length=64)
    version = models.PositiveSmallIntegerField()
    payload_digest = models.CharField(max_length=64)
    journal = models.OneToOneField(Journal, on_delete=models.PROTECT, related_name="business_event")
    received_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["producer", "event_id"], name="fin_business_event_once")]
