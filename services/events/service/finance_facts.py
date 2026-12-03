"""E5c: Finance payment facts reach Events, and tickets are issued (catalogue transport.finance_to_events_outcomes;
DEC-P2-24; DOC-205 order and ticket lifecycles; EV-R-070).

Finance is the only monetary authority. Events never posts, reverses or infers money: it changes only its own order,
hold and ticket state, and only on a verified, signed domain-v1 fact from Finance addressed to Events.

`receive` is the consumer body for `kolovibe.events.domain_event.v1` on `kolovibe.events`:

1. It verifies the signature before anything else (event_signing.verify_domain): the producer must be Finance for the
   event type, the audience Events, the key trusted. Unsigned, forged, mis-addressed or malformed messages raise
   UnverifiedEvent, which is terminal and never retried. The data must match the catalogue schema exactly.
2. It records the fact in the inbox (one row per producer and event id) in the same transaction as the effect. A
   redelivery of the same event id is a no-op; the same id with a different body is an integrity conflict and is
   never applied.
3. A payment success marks a pending order paid and issues one ticket per unit, under the same lock order every
   inventory path uses (ticket types in id order, then the hold, then the order): held inventory moves to sold, so
   the database's no-oversell check holds, and the database allows each (order, unit) once, so no fact, repeated or
   concurrent, can issue a second set.
4. Nothing else issues a ticket. A success that arrives after the hold or the order ended, for a cancelled event, for
   a different amount, or that contradicts an earlier fact for the same payment moves the order to `exception`, ends
   any hold still active at once (its stock goes back) and never reacquires inventory. A verified fact older than one already recorded for its payment is ignored. A failure
   fact is recorded; the hold stays until it is cancelled or expires.

The RabbitMQ worker that calls this function is service/domain_worker.py (issue 383). The refund that a late success
needs and the ticket.issued notification fact are not built here (issue 319 and the Events outbox).
"""
import logging
import re
from datetime import datetime
from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from .errors import ApiError
from .event_signing import UnverifiedEvent, body_digest, verify_domain
from .models import Event, FinanceFact, Order, Reservation, ReservationItem, Ticket, TicketType
from .ticketing import _end, _lock_types, _money

logger = logging.getLogger(__name__)
AUDIENCE = "events"
SUCCEEDED = "kolovibe.finance.payment.succeeded.v1"
FAILED = "kolovibe.finance.payment.failed.v1"
PRODUCERS = {SUCCEEDED: frozenset({"finance"}), FAILED: frozenset({"finance"})}
DATA_FIELDS = {SUCCEEDED: {"order_id", "payment_id", "journal_id", "money"},
               FAILED: {"order_id", "payment_id", "reason_code"}}
REASON = re.compile(r"[a-z][a-z0-9_]{0,79}")
AMOUNT = re.compile(r"(0|[1-9][0-9]*)(\.[0-9]+)?")
CURRENCY = re.compile(r"[A-Z]{3}")
OS, RS, TS, OUT = Order.State, Reservation.State, Ticket.State, FinanceFact.Outcome
# Outcomes the worker reports for a redelivery; neither changes anything.
DUPLICATE, INTEGRITY_CONFLICT = "duplicate", "integrity_conflict"
CLOSED_EVENT = (Event.State.CANCELLED, Event.State.COMPLETED)


class Fact:
    def __init__(self, producer, event_id, event_type, envelope):
        data = envelope["data"]
        self.producer, self.event_id, self.event_type = producer, UUID(event_id), event_type
        self.payment_id, self.order_id = _uuid(data["payment_id"]), _uuid(data["order_id"])
        self.version = envelope["aggregate_version"]
        self.occurred_at = datetime.fromisoformat(envelope["occurred_at"])
        self.money = data.get("money")
        self.digest = body_digest(envelope)


def _uuid(value):
    try:
        parsed = UUID(value)
    except (ValueError, TypeError, AttributeError):
        raise UnverifiedEvent("Invalid identifier") from None
    if str(parsed) != value:
        raise UnverifiedEvent("Invalid identifier")
    return parsed


def _strict(event_type, envelope):
    """The catalogue schema (additionalProperties false) for the data; the envelope itself is checked by
    verify_domain. Anything else is terminal."""
    data = envelope["data"]
    if set(data) != DATA_FIELDS[event_type]:
        raise UnverifiedEvent("Unexpected fact fields")
    for name in ("order_id", "payment_id") + (("journal_id",) if event_type == SUCCEEDED else ()):
        _uuid(data[name])
    if envelope["aggregate_id"] != data["payment_id"]:
        raise UnverifiedEvent("The aggregate is not the payment")
    if event_type == SUCCEEDED:
        money = data["money"]
        if (not isinstance(money, dict) or set(money) != {"amount", "currency"}
                or not isinstance(money["amount"], str) or len(money["amount"]) > 40
                or not AMOUNT.fullmatch(money["amount"])
                or not isinstance(money["currency"], str) or not CURRENCY.fullmatch(money["currency"])):
            raise UnverifiedEvent("Invalid money")
    elif not isinstance(data["reason_code"], str) or not REASON.fullmatch(data["reason_code"]):
        raise UnverifiedEvent("Invalid reason code")


def receive(event_id, event_type, envelope, signature=None, *, now=None):
    """Verify, then apply the fact once. Returns the outcome code; raises UnverifiedEvent (terminal) otherwise."""
    producer = verify_domain(event_id, event_type, envelope, signature, audience=AUDIENCE, producers=PRODUCERS)
    _strict(event_type, envelope)
    fact = Fact(producer, event_id, event_type, envelope)
    now = now or timezone.now()
    try:
        with transaction.atomic():
            # Claim the event id first: a concurrent delivery of the same fact waits here and then fails, unapplied.
            row = FinanceFact.objects.create(
                producer=producer, event_id=fact.event_id, event_type=event_type, aggregate_id=fact.payment_id,
                aggregate_version=fact.version, body_digest=fact.digest, order_id=fact.order_id,
                outcome=OUT.RECORDED, received_at=now)
            outcome = (_succeeded if event_type == SUCCEEDED else _failed)(fact, row, now)
            if outcome != row.outcome:
                row.outcome = outcome
                row.save(update_fields=["outcome"])
    except IntegrityError:
        existing = FinanceFact.objects.filter(producer=producer, event_id=fact.event_id).first()
        if existing is None:
            raise
        if existing.body_digest != fact.digest:
            logger.error("Finance fact integrity conflict: same event id, different body")
            return INTEGRITY_CONFLICT
        return DUPLICATE
    if outcome not in (OUT.APPLIED, OUT.ALREADY_APPLIED, OUT.RECORDED, OUT.STALE):
        logger.warning("Finance fact needs reconciliation: %s", outcome)  # ids and codes only, never the body
    return outcome


def _earlier(fact, row):
    """Other facts already recorded for the same payment (the same aggregate)."""
    return FinanceFact.objects.filter(producer=fact.producer, aggregate_id=fact.payment_id).exclude(pk=row.pk)


def _exception(order, reservation, now):
    """Move the order to exception for reconciliation. A hold still active ends at once (expired), so its stock goes
    back now rather than at the sweep; the caller holds the ticket-type, hold and order locks, in that order."""
    if reservation is not None and reservation.state == RS.ACTIVE:
        _end(reservation, RS.EXPIRED, now)
        order.refresh_from_db()
    if order.state == OS.EXCEPTION:
        return
    order.state = OS.EXCEPTION
    order.ended_at = order.ended_at or now
    order.version += 1
    order.save(update_fields=["state", "ended_at", "version"])


def _locked_order(fact):
    """Lock the order's ticket types (id order), then its hold, then the order: the order every inventory path uses."""
    found = Order.objects.filter(pk=fact.order_id).first()
    if found is None:
        return None, None
    _lock_types(list(ReservationItem.objects.filter(reservation_id=found.reservation_id)
                     .values_list("ticket_type_id", flat=True)))
    reservation = Reservation.objects.select_for_update().get(pk=found.reservation_id)
    order = Order.objects.select_for_update().select_related("event").get(pk=found.pk)
    return order, reservation


def _contradicts(fact, row, order):
    """A newer fact for this payment already exists (stale), or an earlier one had a different outcome."""
    earlier = _earlier(fact, row)
    if earlier.filter(aggregate_version__gt=fact.version).exists():
        return OUT.STALE
    if earlier.exclude(event_type=fact.event_type).exists():
        return OUT.CONTRADICTORY
    if order.payment_id is not None and order.payment_id != fact.payment_id:
        return OUT.CONTRADICTORY  # the order already holds a different payment
    return None


def _succeeded(fact, row, now):
    order, reservation = _locked_order(fact)
    if order is None:
        return OUT.UNKNOWN_ORDER
    verdict = _contradicts(fact, row, order)
    if verdict == OUT.STALE:
        return verdict
    if verdict == OUT.CONTRADICTORY:
        _exception(order, reservation, now)
        return verdict
    if order.state == OS.EXCEPTION:
        return OUT.RECORDED  # already waiting for reconciliation
    if order.state != OS.PENDING_PAYMENT and order.payment_id == fact.payment_id:
        return OUT.ALREADY_APPLIED  # paid, or later refund states: this payment is already applied
    if order.payment_id is None:
        order.payment_id = fact.payment_id
        order.save(update_fields=["payment_id"])
    try:
        currency, amount = _money(fact.money)
    except ApiError as error:
        if error.code == "policy_unavailable":
            raise  # transient configuration problem: roll back and let the delivery retry
        currency, amount = None, None
    if (currency, amount) != (order.currency, order.total_minor):
        _exception(order, reservation, now)
        return OUT.MISMATCH
    if order.event.state in CLOSED_EVENT:
        _exception(order, reservation, now)  # return the held inventory; never sell for a closed event
        return OUT.EVENT_CLOSED
    if (order.state != OS.PENDING_PAYMENT or reservation.state != RS.ACTIVE
            or fact.occurred_at > order.expires_at):
        # Late: the hold or the order had ended, or Finance settled after the hold's end. Never reacquire inventory.
        _exception(order, reservation, now)
        return OUT.LATE
    _issue(order, reservation, fact, now)
    return OUT.APPLIED


def _issue(order, reservation, fact, now):
    """Held units become sold units and tickets, in one step; the caller holds every lock."""
    tickets, sequence = [], 0
    for item in reservation.items.order_by("ticket_type_id"):
        TicketType.objects.filter(pk=item.ticket_type_id).update(
            quantity_reserved=F("quantity_reserved") - item.quantity, quantity_sold=F("quantity_sold") + item.quantity)
        for _ in range(item.quantity):
            sequence += 1
            tickets.append(Ticket(order=order, event_id=order.event_id, ticket_type_id=item.ticket_type_id,
                                  account_id=order.account_id, sequence=sequence, issued_at=now))
    Ticket.objects.bulk_create(tickets)
    reservation.state, reservation.ended_at = RS.CONVERTED, now
    reservation.version += 1
    reservation.save(update_fields=["state", "ended_at", "version"])
    order.state, order.paid_at = OS.PAID, fact.occurred_at
    order.version += 1
    order.save(update_fields=["state", "paid_at", "version", "payment_id"])


def _failed(fact, row, now):
    """A failure issues nothing. It contradicts an applied success for the same payment (first terminal fact wins)."""
    order, reservation = _locked_order(fact)  # the same lock order as a success, so the two serialize
    if order is None:
        return OUT.UNKNOWN_ORDER
    verdict = _contradicts(fact, row, order)
    if verdict == OUT.STALE:
        return verdict
    if verdict == OUT.CONTRADICTORY:
        _exception(order, reservation, now)
        return verdict
    return OUT.RECORDED
