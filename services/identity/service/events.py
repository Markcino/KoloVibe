"""PostgreSQL-backed outbox and idempotent inbox for Identity (Decision C erasure).

The same primitives as Engagement and Points: the tables are provisioned by infra/postgres/schema_isolation.sql. An
event is recorded in the same transaction as the change it announces; a dispatcher publishes it at least once; a
consumer accepts each event id once, in the same transaction as its effect.

Identity sends `privacy.erasure_requested` to each participating service's own queue and reads confirmations from
`kolovibe.identity`. It publishes to the destination's named exchange with an explicit routing key and never
declares anything, so its broker account needs write access to those exchanges only (see generate_r1_secrets).
"""
import json
import uuid

from django.db import connection, transaction
from django.utils.dateparse import parse_datetime

from .event_signing import domain_envelope, domain_wire_args, wire_args

SERVICE = "identity"
QUEUE = "kolovibe.identity"
ERASURE_REQUESTED = "privacy.erasure_requested"
ERASURE_CONFIRMED = "privacy.erasure_confirmed"
EXPORT_REQUESTED = "privacy.export_requested"
EXPORT_DELIVERED = "privacy.export_delivered"
# Decision C: every service that owns account data. The first five use the original privacy route; the four services
# added after the domain-v1 contract use the catalogue's signed envelope and service-specific task.
LEGACY_SERVICES = ("engagement", "creators", "moderation", "content", "business")
DOMAIN_SERVICES = ("finance", "events", "advertising", "points")
ERASURE_SERVICES = LEGACY_SERVICES + DOMAIN_SERVICES
# Moderation and Content key a creator's records by the creator profile id, which only Creators knows.
# Identity asks them only after Creators has confirmed, passing on the profile id Creators reported.
AFTER_CREATORS = ("moderation", "content")
# Content erases on its media worker, the only Content process with R2 access, so its requests use that queue.
QUEUES = {"content": "kolovibe.content.media"}
INSERT_POSTGRES = "INSERT INTO event_outbox (id,event_type,payload) VALUES (%s,%s,%s::jsonb)"
INSERT_SQLITE = "INSERT INTO event_outbox (id,event_type,payload) VALUES (%s,%s,%s)"  # the test fixture has no jsonb


def record_event(event_type, payload):
    if not connection.in_atomic_block:
        raise RuntimeError("Record the event in the same transaction as the business change")
    if (event_type not in (ERASURE_REQUESTED, EXPORT_REQUESTED) or not isinstance(payload, dict)
            or payload.get("service") not in ERASURE_SERVICES):
        raise ValueError("Invalid event")
    ident = uuid.uuid4()
    with connection.cursor() as cur:
        cur.execute(INSERT_POSTGRES if connection.vendor == "postgresql" else INSERT_SQLITE,
                    [str(ident), event_type, json.dumps(payload, separators=(",", ":"), allow_nan=False)])
    return str(ident)


def _destination(payload):
    from kombu import Exchange, Queue

    service = payload.get("service") if isinstance(payload, dict) else None
    if service not in ERASURE_SERVICES:
        raise ValueError("Unknown erasure destination")
    name = QUEUES.get(service, f"kolovibe.{service}")
    queue = Queue(name, exchange=Exchange(name, type="direct", durable=True, no_declare=True), routing_key=name,
                  durable=True, no_declare=True)
    task = f"kolovibe.{service}.domain_event.v1" if service in DOMAIN_SERVICES else f"kolovibe.{service}.event"
    return task, queue, {"exchange": name, "routing_key": name}


def dispatch_one(celery_app):
    """At-least-once dispatch: publishing may succeed before the database acknowledges it."""
    with transaction.atomic():
        with connection.cursor() as cur:
            cur.execute("SELECT id,event_type,payload,created_at FROM event_outbox WHERE published_at IS NULL "
                        "ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1")
            row = cur.fetchone()
            if row is None:
                return False
            ident, event_type, payload, created_at = row
            if isinstance(payload, str):
                payload = json.loads(payload)
            if isinstance(created_at, str):
                created_at = parse_datetime(created_at)
            task_name, queue, options = _destination(payload)
            service = payload["service"]
            if service in DOMAIN_SERVICES:
                domain_type = {
                    ERASURE_REQUESTED: f"kolovibe.identity.privacy.erasure_requested.v1",
                    EXPORT_REQUESTED: f"kolovibe.identity.privacy.export_requested.v1",
                }[event_type]
                envelope = domain_envelope(
                    ident, domain_type, producer=SERVICE, aggregate_id=payload["request_id"],
                    aggregate_version=1, data=payload, now=created_at,
                )
                args = domain_wire_args(envelope, audience=service)
            else:
                args = wire_args(ident, event_type, payload, producer=SERVICE, audience=service)
            celery_app.send_task(task_name, args=args, queue=queue, task_id=str(ident), delivery_mode=2, **options)
            cur.execute("UPDATE event_outbox SET published_at = now(), attempts = attempts + 1 WHERE id = %s", [ident])
    return True


def accept_once(event_id, event_type):
    """Call within the SAME transaction as every resulting change."""
    uuid.UUID(str(event_id))
    if not connection.in_atomic_block:
        raise RuntimeError("Idempotent event processing requires an atomic transaction")
    with connection.cursor() as cur:
        cur.execute("INSERT INTO event_inbox (id,event_type) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                    [str(event_id), event_type])
        return cur.rowcount == 1
