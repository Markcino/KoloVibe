"""PostgreSQL-backed outbox and idempotent inbox for at-least-once Celery delivery.

These primitives are not a business-rule processor. Business effects must be
committed in the same transaction as accept_once().
"""
import json
import uuid
from django.db import connection, transaction

from .delivery_policy import MAX_DELIVERY_ATTEMPTS as MAX_PREPARE_ATTEMPTS
from .event_signing import domain_envelope, domain_wire_args, wire_args

SERVICE = "engagement"
TASK_NAME = f"kolovibe.{SERVICE}.event"
QUALIFIED_VIEW = "dec003.qualified_view"
ERASURE_CONFIRMED = "privacy.erasure_confirmed"
EXPORT_DELIVERED = "privacy.export_delivered"
PRIVACY_REPLIES = (ERASURE_CONFIRMED, EXPORT_DELIVERED)
# Ids-only domain-v1 facts for Identity's notification resolver (catalogue `notification_resolution`).
COMMENT_CREATED = "kolovibe.engagement.comment.created.v1"
COMMENT_REMOVED = "kolovibe.engagement.comment.removed.v1"
FOLLOW_CREATED = "kolovibe.engagement.follow.created.v1"
NOTIFY_TYPES = (COMMENT_CREATED, COMMENT_REMOVED, FOLLOW_CREATED)
NOTIFY_TASK, NOTIFY_QUEUE = "kolovibe.identity.domain_event.v1", "kolovibe.identity.notify"
# DEC-P2-27 O11 (audit BE-10/11): the finalized monthly qualified-views snapshot, signed for Finance alone.
VIEWS_SNAPSHOT_FINALIZED = "kolovibe.engagement.qualified_views_snapshot.finalized.v1"
FINANCE_TASK, FINANCE_QUEUE = "kolovibe.finance.domain_event.v1", "kolovibe.finance"
DOMAIN_TYPES = NOTIFY_TYPES + (VIEWS_SNAPSHOT_FINALIZED,)
# D-08 (local control test, 20 December 2026): one event that cannot be prepared (a domain fact whose signing key is
# missing or invalid, a malformed stored payload) must not hold back every event behind it. Preparation failures are
# counted per event in `attempts`; an unpublished event that has failed MAX_PREPARE_ATTEMPTS times is parked (left
# unpublished and logged, never deleted) until an operator fixes the cause and runs `dispatch_engagement_events
# --release-parked`. The bound reuses the owner's delivery bound (DEC-P2-08, MAX_PREPARE_ATTEMPTS above).
# Broker failures are not counted: they stop the batch, as before, so an outage never parks good events.

# Ordering is kept only where a consumer depends on it: the facts of one comment (created before removed). Every other
# event is independent and is delivered as soon as it can be prepared.
ORDERED_TYPES = (COMMENT_CREATED, COMMENT_REMOVED)
_SELECT = "SELECT id,event_type,payload FROM event_outbox AS o WHERE o.published_at IS NULL AND o.attempts < %s"
_ORDERED = (" AND NOT (o.event_type IN (%s, %s) AND EXISTS (SELECT 1 FROM event_outbox AS earlier"
            " WHERE earlier.published_at IS NULL AND earlier.event_type IN (%s, %s)"
            " AND earlier.payload->>'aggregate_id' = o.payload->>'aggregate_id' AND earlier.created_at < o.created_at))")
_ORDER = " ORDER BY o.created_at FOR UPDATE SKIP LOCKED LIMIT 1"


class EventPreparationError(RuntimeError):
    """One outbox event could not be turned into a message (counted against that event only)."""

    def __init__(self, event_id, event_type):
        super().__init__("Engagement outbox event could not be prepared")
        self.event_id, self.event_type = str(event_id), event_type


def next_event_query(privacy_only=False, notify=False, skip=()):
    """(sql, parameters) for the next sendable event.

    privacy_only limits the batch to privacy replies (and, with notify, the notification facts for Identity). Without
    notify the notification facts are never selected: they stay in the outbox, as points events do without points.
    `skip` holds the events that already failed in this batch.
    """
    sql, parameters = _SELECT, [MAX_PREPARE_ATTEMPTS]
    if privacy_only:
        types = PRIVACY_REPLIES + (NOTIFY_TYPES if notify else ())
        sql += " AND o.event_type IN (%s)" % ", ".join(["%s"] * len(types))
        parameters += list(types)
    elif not notify:
        sql += " AND o.event_type NOT IN (%s)" % ", ".join(["%s"] * len(NOTIFY_TYPES))
        parameters += list(NOTIFY_TYPES)
    if skip:
        sql += " AND o.id NOT IN (%s)" % ", ".join(["%s"] * len(skip))
        parameters += [str(ident) for ident in skip]
    return sql + _ORDERED + _ORDER, parameters + list(ORDERED_TYPES) * 2


def record_event(event_type, payload):
    if not connection.in_atomic_block:
        raise RuntimeError("Record the event in the same transaction as the business change")
    if not isinstance(event_type, str) or len(event_type) > 100 or not isinstance(payload, dict):
        raise ValueError("Invalid event")
    ident = uuid.uuid4()
    with connection.cursor() as cur:
        cur.execute(
            "INSERT INTO event_outbox (id,event_type,payload) VALUES (%s,%s,%s::jsonb)",
            [str(ident), event_type, json.dumps(payload, separators=(",",":"), allow_nan=False)],
        )
    return str(ident)


def record_domain_event(event_type, *, aggregate_id, aggregate_version, data):
    """Record one domain-v1 fact in the caller's transaction; the envelope is the stored payload, so a redelivery
    re-sends exactly what was committed."""
    if event_type not in DOMAIN_TYPES:
        raise ValueError("Unknown domain event")
    if not connection.in_atomic_block:
        raise RuntimeError("Record the event in the same transaction as the business change")
    ident = uuid.uuid4()
    envelope = domain_envelope(ident, event_type, producer=SERVICE, aggregate_id=aggregate_id,
                               aggregate_version=aggregate_version, data=data)
    with connection.cursor() as cur:
        cur.execute("INSERT INTO event_outbox (id,event_type,payload) VALUES (%s,%s,%s::jsonb)",
                    [str(ident), event_type, json.dumps(envelope, separators=(",", ":"), allow_nan=False)])
    return str(ident)


def published_fact(event_id, event_type):
    """The envelope of a domain fact this service committed, or None: the notification-context read answers only for
    facts that really exist here."""
    with connection.cursor() as cur:
        cur.execute("SELECT payload FROM event_outbox WHERE id = %s AND event_type = %s", [str(event_id), event_type])
        row = cur.fetchone()
    if row is None:
        return None
    return json.loads(row[0]) if isinstance(row[0], str) else row[0]


def _destination(event_type):
    """The pre-provisioned queue an event travels to: (task name, Queue, publish options). Nothing is declared here.

    A qualified view goes to Points; every other event goes to Engagement's own queue. In both cases the message is published
    to the destination's NAMED exchange with an explicit routing key and without declaring the queue or exchange. The
    owning worker creates and binds them. A producer-side declaration needs READ on the exchange, and since the exchange and
    queue share a name, that right would also let the Engagement account consume the Points queue. Publishing through the
    default exchange is not an option either: it routes by queue name to ANY queue, so granting it would let this account
    write to Points directly. Celery selects the default exchange for a bare queue name, hence the explicit options.
    """
    from kombu import Exchange, Queue

    if event_type in NOTIFY_TYPES:
        task_name, name = NOTIFY_TASK, NOTIFY_QUEUE
    elif event_type == VIEWS_SNAPSHOT_FINALIZED:
        task_name, name = FINANCE_TASK, FINANCE_QUEUE
    elif event_type == QUALIFIED_VIEW:
        task_name, name = "kolovibe.points.event", "kolovibe.points"
    elif event_type in PRIVACY_REPLIES:  # Decision C: confirmations and export parts go back to Identity's own queue
        task_name, name = "kolovibe.identity.event", "kolovibe.identity"
    else:
        task_name, name = TASK_NAME, f"kolovibe.{SERVICE}"
    queue = Queue(
        name,
        exchange=Exchange(name, type="direct", durable=True, no_declare=True),
        routing_key=name,
        durable=True,
        no_declare=True,
    )
    return task_name, queue, {"exchange": name, "routing_key": name}

def _message_args(ident, event_type, payload):
    if event_type in NOTIFY_TYPES:
        return domain_wire_args(payload, audience="identity")
    if event_type == VIEWS_SNAPSHOT_FINALIZED:
        return domain_wire_args(payload, audience="finance")
    task_name = _destination(event_type)[0]
    return wire_args(ident, event_type, payload, producer=SERVICE, audience=task_name.split(".")[1])


def dispatch_one(celery_app, privacy_only=False, notify=False, skip=()):
    """At-least-once dispatch of one event: publishing may succeed before DB acknowledgment.

    Raises EventPreparationError when this one event cannot be prepared (nothing was published; the caller records the
    failure with `record_failure` and goes on with the next event), and lets a broker error propagate unchanged.
    """
    sql, parameters = next_event_query(privacy_only=privacy_only, notify=notify, skip=skip)
    with transaction.atomic():
        with connection.cursor() as cur:
            cur.execute(sql, parameters)
            row = cur.fetchone()
            if row is None:
                return False
            ident, event_type, payload = row
            try:
                if isinstance(payload, str):
                    payload = json.loads(payload)
                args = _message_args(ident, event_type, payload)
                task_name, queue, publish_options = _destination(event_type)
            except Exception as error:  # noqa: BLE001 - any preparation failure belongs to this event alone
                raise EventPreparationError(ident, event_type) from error
            celery_app.send_task(
                task_name,
                args=args,
                queue=queue,
                task_id=str(ident),
                delivery_mode=2,
                **publish_options,
            )
            cur.execute(
                "UPDATE event_outbox SET published_at = now(), attempts = attempts + 1 "
                "WHERE id = %s", [ident]
            )
    return True


def record_failure(event_id):
    """Count one preparation failure against one unpublished event; returns its attempts so far (None if it is gone
    or was published meanwhile)."""
    with transaction.atomic():
        with connection.cursor() as cur:
            cur.execute("UPDATE event_outbox SET attempts = attempts + 1 WHERE id = %s AND published_at IS NULL "
                        "RETURNING attempts", [str(event_id)])
            row = cur.fetchone()
    return None if row is None else row[0]


def dispatch_batch(celery_app, limit, *, privacy_only=False, notify=False, log=None):
    """Send up to `limit` events; an event that cannot be prepared is counted, skipped for this batch and parked
    after MAX_PREPARE_ATTEMPTS, so it never blocks the others. Returns (sent, failed, parked)."""
    sent = failed = parked = 0
    skip = []
    while sent < limit and len(skip) < limit:
        try:
            if not dispatch_one(celery_app, privacy_only=privacy_only, notify=notify, skip=skip):
                break
            sent += 1
        except EventPreparationError as error:
            skip.append(error.event_id)
            failed += 1
            attempts = record_failure(error.event_id)
            now_parked = attempts is not None and attempts >= MAX_PREPARE_ATTEMPTS
            parked += now_parked
            if log is not None:
                # Identifiers and the exception type only: never the payload or the exception text.
                cause = error.__cause__
                log(f"Engagement outbox event not sent id={error.event_id} type={error.event_type} "
                    f"cause_type={type(cause).__name__ if cause is not None else 'none'} attempts={attempts} "
                    f"parked={'yes' if now_parked else 'no'}")
    return sent, failed, parked


def release_parked(event_type=None):
    """Make parked events eligible again once their cause is fixed (operator action); returns how many."""
    sql = "UPDATE event_outbox SET attempts = 0 WHERE published_at IS NULL AND attempts >= %s"
    parameters = [MAX_PREPARE_ATTEMPTS]
    if event_type is not None:
        sql += " AND event_type = %s"
        parameters.append(event_type)
    with transaction.atomic():
        with connection.cursor() as cur:
            cur.execute(sql, parameters)
            return cur.rowcount


def accept_once(event_id, event_type):
    """Call within the SAME DB transaction as every resulting business mutation."""
    uuid.UUID(str(event_id))
    if not connection.in_atomic_block:
        raise RuntimeError("Idempotent event processing requires an atomic transaction")
    with connection.cursor() as cur:
        cur.execute(
            "INSERT INTO event_inbox (id,event_type) VALUES (%s,%s) "
            "ON CONFLICT DO NOTHING", [str(event_id), event_type]
        )
        return cur.rowcount == 1
