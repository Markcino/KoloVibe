"""PostgreSQL-backed outbox and idempotent inbox for at-least-once Celery delivery.

These primitives are not a business-rule processor. Business effects must be
committed in the same transaction as accept_once(). No point awards are enabled.
"""
import json
import uuid
from django.db import connection, transaction

from .event_signing import domain_envelope, domain_wire_args, wire_args

SERVICE = "points"
TASK_NAME = f"kolovibe.{SERVICE}.event"
ERASURE_REQUESTED = "kolovibe.identity.privacy.erasure_requested.v1"
EXPORT_REQUESTED = "kolovibe.identity.privacy.export_requested.v1"
ERASURE_CONFIRMED = "kolovibe.points.privacy.erasure_confirmed.v1"
EXPORT_DELIVERED = "kolovibe.points.privacy.export_delivered.v1"
PRIVACY_REPLIES = (ERASURE_CONFIRMED, EXPORT_DELIVERED)
EXPORT_METADATA_FIELDS = {
    "schema_version", "event_id", "producer", "type", "occurred_at",
    "aggregate_id", "aggregate_version", "correlation_id", "payload_hash",
}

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


def record_reply(event_type, data, *, account_id, correlation_id):
    if not connection.in_atomic_block:
        raise RuntimeError("Record the event in the same transaction as the privacy handling")
    if event_type not in PRIVACY_REPLIES or data.get("service") != SERVICE:
        raise ValueError("Invalid Points privacy reply")
    ident = str(uuid.uuid4())
    envelope = domain_envelope(
        ident, event_type, producer=SERVICE, aggregate_id=account_id, aggregate_version=1,
        data=data, correlation_id=correlation_id,
    )
    statement = (
        "INSERT INTO event_outbox (id,event_type,payload) VALUES (%s,%s,%s::jsonb)"
        if connection.vendor == "postgresql"
        else "INSERT INTO event_outbox (id,event_type,payload) VALUES (%s,%s,%s)"
    )
    with connection.cursor() as cursor:
        cursor.execute(statement, [
            ident, event_type, json.dumps(envelope, separators=(",", ":"), allow_nan=False),
        ])
    return ident


_SELECT_ANY_POSTGRES = ("SELECT id,event_type,payload FROM event_outbox WHERE published_at IS NULL "
                        "ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1")
_SELECT_ANY_SQLITE = "SELECT id,event_type,payload FROM event_outbox WHERE published_at IS NULL ORDER BY created_at LIMIT 1"
_SELECT_REPLY_POSTGRES = ("SELECT id,event_type,payload FROM event_outbox WHERE published_at IS NULL "
                          "AND event_type IN (%s,%s) ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1")
_SELECT_REPLY_SQLITE = ("SELECT id,event_type,payload FROM event_outbox WHERE published_at IS NULL "
                        "AND event_type IN (%s,%s) ORDER BY created_at LIMIT 1")


def dispatch_one(celery_app, privacy_only=False):
    """At-least-once dispatch: publishing may succeed before DB acknowledgment.

    privacy_only selects only the two privacy replies to Identity (the production reply dispatcher, E-09c); every
    other outbox event stays where it is.
    """
    postgres = connection.vendor == "postgresql"
    with transaction.atomic():
        with connection.cursor() as cur:
            if privacy_only:
                cur.execute(_SELECT_REPLY_POSTGRES if postgres else _SELECT_REPLY_SQLITE, list(PRIVACY_REPLIES))
            else:
                cur.execute(_SELECT_ANY_POSTGRES if postgres else _SELECT_ANY_SQLITE)
            row = cur.fetchone()
            if row is None:
                return False
            ident, event_type, payload = row
            payload = json.loads(payload) if isinstance(payload, str) else payload
            if event_type in PRIVACY_REPLIES:
                from kombu import Exchange, Queue

                name = "kolovibe.identity"
                queue = Queue(
                    name, exchange=Exchange(name, type="direct", durable=True, no_declare=True),
                    routing_key=name, durable=True, no_declare=True,
                )
                celery_app.send_task(
                    "kolovibe.identity.domain_event.v1",
                    args=domain_wire_args(payload, audience="identity"),
                    queue=queue, task_id=str(ident), delivery_mode=2, exchange=name, routing_key=name,
                )
            else:
                celery_app.send_task(
                    TASK_NAME,
                    args=wire_args(ident, event_type, payload, producer=SERVICE, audience=SERVICE),
                    queue=f"kolovibe.{SERVICE}",
                    task_id=str(ident),
                    delivery_mode=2,
                )
            stored = payload if event_type != EXPORT_DELIVERED else {
                field: payload[field] for field in EXPORT_METADATA_FIELDS
            }
            encoded = json.dumps(stored, separators=(",", ":"), allow_nan=False)
            statement = (
                "UPDATE event_outbox SET payload=%s::jsonb, published_at=CURRENT_TIMESTAMP, attempts=attempts+1 "
                "WHERE id=%s"
                if connection.vendor == "postgresql"
                else "UPDATE event_outbox SET payload=%s, published_at=CURRENT_TIMESTAMP, attempts=attempts+1 "
                     "WHERE id=%s"
            )
            cur.execute(statement, [encoded, ident])
    return True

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
