"""Finance's signed domain-event inbox (P5-02, #314; FN-R-009, FN-R-010, FN-R-020, FN-R-021; Decision J).

Finance accepts a producer's fact only as a signed domain-v1 message (catalogue `transport.security`) addressed to
Finance, from the one producer this module allows for its type, verified by the shared `event_signing.verify_domain`
before anything is read. The producer field inside the envelope is never trusted on its own.

Two event types have an effect here:

- `kolovibe.advertising.invoice.issued.v1` creates one revenue record (`direct_advertising`: chart 4200 is revenue
  from advertiser invoices). It is only *recorded*: recognition needs the recognition rule (DR-FIN-12), so nothing is
  posted to the ledger and nothing can be allocated until a later slice recognises, collects and reconciles it.
- `kolovibe.engagement.qualified_views_snapshot.finalized.v1` announces a finalized qualified-views-per-creator
  snapshot for one calendar month: its id, month ("YYYY-MM"), rule version and hash. Its rows are weights, loaded and
  verified separately (service/snapshots.py). DEC-P2-27 O11 makes this the allocation basis, never Points, so the
  earlier `kolovibe.points.eligible_snapshot.finalized.v1` is no longer accepted: it is refused as an unlisted type.

The inbox row and its effect commit in one transaction and the inbox is unique per (producer, event id), so a
redelivery repeats nothing. The same event id with a different envelope, or a second event that restates a known
invoice or snapshot differently, is an integrity conflict and changes nothing. The Finance domain worker
(catalogue task `kolovibe.finance.domain_event.v1`, service/domain_worker.py) calls `receive`; nothing here moves money.
"""
import re
from uuid import UUID

from django.db import IntegrityError, transaction

from . import event_signing, money, policy
from .event_signing import UnverifiedEvent  # noqa: F401  (re-exported: a terminal refusal for the consumer)
from .models import InboxEvent, RevenueRecord, ViewsSnapshot

AUDIENCE = "finance"
INVOICE_ISSUED = "kolovibe.advertising.invoice.issued.v1"
VIEWS_SNAPSHOT_FINALIZED = "kolovibe.engagement.qualified_views_snapshot.finalized.v1"
# Event type -> the only producer allowed to send it (catalogue producer/consumer rows for consumer `finance`).
PRODUCERS = {INVOICE_ISSUED: frozenset({"advertising"}), VIEWS_SNAPSHOT_FINALIZED: frozenset({"engagement"})}
PERIOD = re.compile(r"(20[0-9]{2})-(0[1-9]|1[0-2])")
HEX64 = re.compile(r"[a-f0-9]{64}")
RULE_VERSION = re.compile(r"[a-z][a-z0-9_]{0,79}")


class InvalidEvent(ValueError):
    """Terminal: a verified message that does not satisfy its contract. Never retried."""


class EventConflict(ValueError):
    """Terminal integrity incident: a known event or fact restated with different content. Nothing is written."""


def _uuid(value):
    try:
        parsed = UUID(value)
    except (ValueError, TypeError, AttributeError):
        raise InvalidEvent("identifier") from None
    if str(parsed) != value:
        raise InvalidEvent("identifier")
    return parsed


def _hash(value):
    if not isinstance(value, str) or not HEX64.fullmatch(value):
        raise InvalidEvent("hash")
    return value


def _invoice(data):
    if not isinstance(data, dict) or set(data) != {"invoice_id", "fact_set_id", "fact_set_hash", "money"}:
        raise InvalidEvent("invoice")
    amount = data["money"]
    if not isinstance(amount, dict) or set(amount) != {"amount", "currency"}:
        raise InvalidEvent("money")
    exponents = policy.currencies()  # PolicyUnavailable: Finance is not configured; the consumer retries later
    if amount["currency"] not in exponents:
        raise InvalidEvent("currency_not_approved")
    try:
        minor = money.to_minor(amount["amount"], exponents[amount["currency"]])
    except money.MoneyError:
        raise InvalidEvent("money") from None  # zero, negative, malformed or finer than the currency: never rounded
    return {"invoice_id": _uuid(data["invoice_id"]), "fact_set_id": _uuid(data["fact_set_id"]),
            "fact_set_hash": _hash(data["fact_set_hash"]), "currency": amount["currency"], "amount_minor": minor}


def _snapshot(data):
    if not isinstance(data, dict) or set(data) != {"snapshot_id", "period", "rule_version", "snapshot_hash"}:
        raise InvalidEvent("snapshot")
    if not isinstance(data["rule_version"], str) or not RULE_VERSION.fullmatch(data["rule_version"]):
        raise InvalidEvent("rule_version")
    if not isinstance(data["period"], str) or not PERIOD.fullmatch(data["period"]):
        raise InvalidEvent("period")
    return {"snapshot_id": _uuid(data["snapshot_id"]), "period": data["period"],
            "rule_version": data["rule_version"], "snapshot_hash": _hash(data["snapshot_hash"])}


def _record_invoice(inbox, producer, fact):
    reference = f"invoice:{fact['invoice_id']}"
    existing = RevenueRecord.objects.filter(producer=producer, provider_reference=reference).first()
    if existing is not None:
        if (existing.evidence_id, existing.evidence_hash, existing.currency, existing.amount_minor) != (
                fact["fact_set_id"], fact["fact_set_hash"], fact["currency"], fact["amount_minor"]):
            raise EventConflict("revenue_reference_conflict")
        return "duplicate"  # FN-R-021: the same invoice again is a no-op, never a second record
    RevenueRecord.objects.create(source_class="direct_advertising", producer=producer, provider_reference=reference,
                                 evidence_id=fact["fact_set_id"], evidence_hash=fact["fact_set_hash"],
                                 currency=fact["currency"], amount_minor=fact["amount_minor"], inbox_event=inbox)
    return "accepted"


def _record_snapshot(inbox, producer, fact):
    existing = ViewsSnapshot.objects.filter(snapshot_id=fact["snapshot_id"]).first()
    if existing is not None:
        if (existing.period, existing.rule_version, existing.snapshot_hash) != (
                fact["period"], fact["rule_version"], fact["snapshot_hash"]):
            raise EventConflict("snapshot_conflict")  # a finalized snapshot never changes
        return "duplicate"
    if ViewsSnapshot.objects.filter(period=fact["period"]).exists():
        raise EventConflict("period_snapshot_conflict")  # one finalized snapshot per month
    ViewsSnapshot.objects.create(inbox_event=inbox, **fact)
    return "accepted"


HANDLERS = {INVOICE_ISSUED: (_invoice, _record_invoice), VIEWS_SNAPSHOT_FINALIZED: (_snapshot, _record_snapshot)}


def receive(event_id, event_type, envelope, signature, *, now=None):
    """Verify and apply one message. Returns "accepted", "duplicate" (a new event restating a known fact) or
    "replayed" (this event again). Raises UnverifiedEvent, InvalidEvent or EventConflict (terminal) or
    policy.PolicyUnavailable (retry later)."""
    producer = event_signing.verify_domain(event_id, event_type, envelope, signature, audience=AUDIENCE,
                                           producers=PRODUCERS, now=now)
    parse, apply = HANDLERS[event_type]  # verify_domain refused every type PRODUCERS does not list
    digest = event_signing.body_digest(envelope)
    ident = UUID(envelope["event_id"])

    def replay():
        existing = InboxEvent.objects.filter(producer=producer, event_id=ident).first()
        if existing is None:
            return None
        if existing.envelope_digest != digest or existing.type != event_type:
            raise EventConflict("event_conflict")
        return "replayed"

    # An exact replay is answered before parsing, so a later policy change cannot turn it into a refusal.
    answer = replay()
    if answer is not None:
        return answer
    fact = parse(envelope["data"])
    for attempt in (1, 2):
        answer = replay()
        if answer is not None:
            return answer
        try:
            with transaction.atomic():
                inbox = InboxEvent.objects.create(producer=producer, event_id=ident, type=event_type,
                                                  envelope_digest=digest)
                return apply(inbox, producer, fact)
        except IntegrityError:
            # A concurrent delivery of this event, or another event carrying the same fact, committed first. The
            # second pass sees it and answers "replayed", "duplicate" or a conflict.
            if attempt == 2:
                raise EventConflict("concurrent_conflict") from None
    raise AssertionError("unreachable")
