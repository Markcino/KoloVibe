"""PostgreSQL-backed outbox and idempotent inbox for Content (Decision C erasure).

The same primitives as Engagement, Identity, Creators and Moderation; the tables come from
infra/postgres/schema_isolation.sql. Content only sends two kinds of event, `privacy.erasure_confirmed` and
`privacy.export_delivered`, to Identity's named exchange with an explicit routing key, and never declares anything.
Erasure requests arrive on the media queue, because only the media worker holds the R2 credentials. Content's broker
account therefore needs write access to `kolovibe.identity` beyond its own media queue
(generate_r1_secrets.PROPOSED_BROKER_PERMISSIONS).
"""
import json
import uuid

from django.db import connection, transaction

from .event_signing import wire_args

SERVICE = "content"
QUEUE = "kolovibe.content.media"
ERASURE_REQUESTED = "privacy.erasure_requested"
ERASURE_CONFIRMED = "privacy.erasure_confirmed"
EXPORT_REQUESTED = "privacy.export_requested"
EXPORT_DELIVERED = "privacy.export_delivered"
REPLIES = (ERASURE_CONFIRMED, EXPORT_DELIVERED)  # the only events sent, both to Identity
INSERT_POSTGRES = "INSERT INTO event_outbox (id,event_type,payload) VALUES (%s,%s,%s::jsonb)"
INSERT_SQLITE = "INSERT INTO event_outbox (id,event_type,payload) VALUES (%s,%s,%s)"  # the test fixture has no jsonb


def record_event(event_type, payload):
    if not connection.in_atomic_block:
        raise RuntimeError("Record the event in the same transaction as the business change")
    if event_type not in REPLIES or not isinstance(payload, dict) or payload.get("service") != SERVICE:
        raise ValueError("Invalid event")
    ident = uuid.uuid4()
    with connection.cursor() as cur:
        cur.execute(INSERT_POSTGRES if connection.vendor == "postgresql" else INSERT_SQLITE,
                    [str(ident), event_type, json.dumps(payload, separators=(",", ":"), allow_nan=False)])
    return str(ident)


def _destination():
    from kombu import Exchange, Queue

    name = "kolovibe.identity"
    queue = Queue(name, exchange=Exchange(name, type="direct", durable=True, no_declare=True), routing_key=name,
                  durable=True, no_declare=True)
    return "kolovibe.identity.event", queue, {"exchange": name, "routing_key": name}


def dispatch_one(celery_app):
    """At-least-once dispatch: publishing may succeed before the database acknowledges it."""
    with transaction.atomic():
        with connection.cursor() as cur:
            cur.execute("SELECT id,event_type,payload FROM event_outbox WHERE published_at IS NULL "
                        "ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1")
            row = cur.fetchone()
            if row is None:
                return False
            ident, event_type, payload = row
            if event_type not in REPLIES:
                raise ValueError("Unexpected outbox event")
            if isinstance(payload, str):
                payload = json.loads(payload)
            task_name, queue, options = _destination()
            celery_app.send_task(task_name, args=wire_args(ident, event_type, payload, producer=SERVICE,
                                                          audience=task_name.split(".")[1]), queue=queue,
                                 task_id=str(ident), delivery_mode=2, **options)
            cur.execute("UPDATE event_outbox SET published_at = now(), attempts = attempts + 1 WHERE id = %s", [ident])
    return True


def already_accepted(event_id):
    """Read-only check before any storage work: a repeated delivery must not touch R2 again."""
    with connection.cursor() as cur:
        cur.execute("SELECT 1 FROM event_inbox WHERE id = %s", [str(uuid.UUID(str(event_id)))])
        return cur.fetchone() is not None


def accept_once(event_id, event_type):
    """Call within the SAME transaction as every resulting change."""
    uuid.UUID(str(event_id))
    if not connection.in_atomic_block:
        raise RuntimeError("Idempotent event processing requires an atomic transaction")
    with connection.cursor() as cur:
        cur.execute("INSERT INTO event_inbox (id,event_type) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                    [str(event_id), event_type])
        return cur.rowcount == 1
