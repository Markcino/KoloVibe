"""Raw PostgreSQL inbox/outbox primitives for Finance privacy participation."""
import json
import uuid

from django.db import connection, transaction

from .event_signing import domain_envelope, domain_wire_args

SERVICE = "finance"
ERASURE_REQUESTED = "kolovibe.identity.privacy.erasure_requested.v1"
EXPORT_REQUESTED = "kolovibe.identity.privacy.export_requested.v1"
ERASURE_CONFIRMED = "kolovibe.finance.privacy.erasure_confirmed.v1"
EXPORT_DELIVERED = "kolovibe.finance.privacy.export_delivered.v1"
REPLIES = (ERASURE_CONFIRMED, EXPORT_DELIVERED)
EXPORT_METADATA_FIELDS = {
    "schema_version", "event_id", "producer", "type", "occurred_at",
    "aggregate_id", "aggregate_version", "correlation_id", "payload_hash",
}


def accept_once(event_id, event_type):
    """Insert the event receipt in the caller's business transaction."""
    event_id = str(uuid.UUID(str(event_id)))
    if not connection.in_atomic_block:
        raise RuntimeError("Idempotent event processing requires an atomic transaction")
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO event_inbox (id,event_type) VALUES (%s,%s) ON CONFLICT DO NOTHING",
            [event_id, event_type],
        )
        return cursor.rowcount == 1


def record_reply(event_type, data, *, account_id, correlation_id):
    """Store one signed domain-v1 reply envelope in the same transaction as its effect."""
    if not connection.in_atomic_block:
        raise RuntimeError("Record the event in the same transaction as the privacy change")
    if event_type not in REPLIES or data.get("service") != SERVICE:
        raise ValueError("Invalid Finance privacy reply")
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


def dispatch_one(celery_app):
    """Publish one durable Finance privacy reply to Identity, signing it for Identity."""
    from kombu import Exchange, Queue

    with transaction.atomic():
        with connection.cursor() as cursor:
            statement = (
                "SELECT id,event_type,payload FROM event_outbox WHERE published_at IS NULL "
                "AND event_type IN (%s,%s) ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1"
                if connection.vendor == "postgresql"
                else "SELECT id,event_type,payload FROM event_outbox WHERE published_at IS NULL "
                     "AND event_type IN (%s,%s) ORDER BY created_at LIMIT 1"
            )
            cursor.execute(statement, REPLIES)
            row = cursor.fetchone()
            if row is None:
                return False
            ident, event_type, payload = row
            payload = json.loads(payload) if isinstance(payload, str) else payload
            name = "kolovibe.identity"
            queue = Queue(
                name, exchange=Exchange(name, type="direct", durable=True, no_declare=True),
                routing_key=name, durable=True, no_declare=True,
            )
            celery_app.send_task(
                "kolovibe.identity.domain_event.v1", args=domain_wire_args(payload, audience="identity"),
                queue=queue, task_id=str(ident), delivery_mode=2,
                exchange=name, routing_key=name,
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
            cursor.execute(statement, [encoded, ident])
    return True
