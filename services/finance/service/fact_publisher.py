"""Finance's transactional-outbox publisher for payment and refund facts to Events (issue 383; catalogue
transport.finance_to_events_outcomes; DEC-P2-24).

The outbox row is the PaymentFact itself: payments.settle writes it in the same transaction as the payment's outcome
and its journal, so there is no dual write. A fact exists exactly when its outcome committed, and an outcome cannot
commit without its fact.

This module only moves committed facts to RabbitMQ:

- it takes the oldest unpublished fact under FOR UPDATE SKIP LOCKED, so two dispatchers never send the same row at once;
- it rebuilds the signed domain-v1 envelope from the stored row alone (event id = the fact id, aggregate = the payment,
  aggregate_version = the payment version, occurred_at and data as stored), so every re-send carries the same event id
  and the same body digest, and Events' inbox recognises a redelivery as a duplicate;
- it refuses to send a row whose stored hash does not match its data, or whose data names another payment;
- it publishes to the pre-provisioned `kolovibe.events` exchange with an explicit routing key, never the default
  exchange and never declaring anything (Finance holds only a WRITE grant on that exchange,
  generate_r1_secrets.PROPOSED_FINANCE_EVENTS_BROKER_PERMISSIONS), persistent, mandatory and with publisher confirms;
- it marks the row published in the same transaction, after the broker confirmed. If that commit fails the fact is sent
  again later: delivery is at least once, and Events' inbox makes it effectively once.

The envelope is signed with Finance's key for the single audience `events` (service/event_signing.py); it carries ids
and codes only.
"""
from django.db import transaction
from django.utils import timezone

from .event_signing import body_digest, domain_envelope, domain_wire_args
from .models import PaymentFact, RefundFact

SERVICE = "finance"
AUDIENCE = "events"
TASK = "kolovibe.events.domain_event.v1"
QUEUE = "kolovibe.events"
SUCCEEDED, FAILED = "kolovibe.finance.payment.succeeded.v1", "kolovibe.finance.payment.failed.v1"
TYPES = (SUCCEEDED, FAILED)  # payment facts; producer_replay.py replays these only
REFUND_SETTLED, REFUND_FAILED = "kolovibe.finance.refund.settled.v1", "kolovibe.finance.refund.failed.v1"
REFUND_TYPES = (REFUND_SETTLED, REFUND_FAILED)  # issue 319: aggregate = the refund (the Events refund request id)


class UnpublishableFact(RuntimeError):
    """A stored fact that does not agree with itself. It is never sent; an operator must investigate."""


def _reject_returned_message(error, exchange, routing_key, message):
    """Keep the outbox unpublished when the broker returns an unroutable message."""
    raise UnpublishableFact(f"Payment fact was returned by broker: {exchange}/{routing_key}") from error


def envelope(fact):
    """The deterministic domain-v1 envelope for one stored payment or refund fact."""
    if isinstance(fact, RefundFact):
        types, key, aggregate = REFUND_TYPES, "refund_id", fact.refund_id
    else:
        types, key, aggregate = TYPES, "payment_id", fact.payment_id
    if fact.type not in types:
        raise UnpublishableFact(f"Finance fact {fact.id}: unknown type")
    if not isinstance(fact.data, dict) or fact.payload_hash != body_digest(fact.data) \
            or fact.data.get(key) != str(aggregate):
        raise UnpublishableFact(f"Finance fact {fact.id}: integrity check failed")
    return domain_envelope(fact.id, fact.type, producer=SERVICE, aggregate_id=aggregate,
                           aggregate_version=fact.aggregate_version, data=fact.data, now=fact.occurred_at)


def destination():
    """(Queue, publish options) for the pre-provisioned Events queue. Nothing is declared here."""
    from kombu import Exchange, Queue

    queue = Queue(QUEUE, exchange=Exchange(QUEUE, type="direct", durable=True, no_declare=True), routing_key=QUEUE,
                  durable=True, no_declare=True)
    return queue, {"exchange": QUEUE, "routing_key": QUEUE}


def publish_fact(celery_app, fact):
    """Publish a verified producer-owned fact through Finance's normal confirmed publisher.

    The envelope is rebuilt exclusively from the immutable PaymentFact. Re-signing changes the wire signature
    timestamp, but not the event id or stable domain-envelope digest.
    """
    from kombu import Producer

    body = envelope(fact)
    queue, options = destination()
    with celery_app.connection_for_write() as connection:
        producer = Producer(connection, auto_declare=False, on_return=_reject_returned_message)
        celery_app.send_task(
            TASK, args=domain_wire_args(body, audience=AUDIENCE), queue=queue,
            task_id=str(fact.id), producer=producer, delivery_mode=2, mandatory=True,
            timeout=celery_app.conf.kolovibe_publish_timeout,
            confirm_timeout=celery_app.conf.kolovibe_confirm_timeout, **options,
        )
    return body


def _oldest(model, types):
    return (model.objects.select_for_update(skip_locked=True).filter(published_at__isnull=True, type__in=types)
            .order_by("occurred_at", "aggregate_version", "id").first())


def dispatch_one(celery_app, now=None):
    """Send the oldest unpublished payment fact, else the oldest refund fact. Returns its id, or None when nothing
    is waiting. Order matters only within one aggregate, and each aggregate lives in one table."""
    for model, types in ((PaymentFact, TYPES), (RefundFact, REFUND_TYPES)):
        with transaction.atomic():
            fact = _oldest(model, types)
            if fact is None:
                continue
            publish_fact(celery_app, fact)
            model.objects.filter(pk=fact.pk).update(published_at=now or timezone.now())
        return fact.id
    return None


def dispatch(celery_app, limit=100):
    """Send up to `limit` facts; returns how many were sent."""
    sent = 0
    while sent < limit and dispatch_one(celery_app) is not None:
        sent += 1
    return sent
