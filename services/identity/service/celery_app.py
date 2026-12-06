"""RabbitMQ-backed Celery worker for Identity: erasure confirmations (Decision C slice 2a).

Not imported by Django's HTTP settings. The worker needs an explicitly provisioned RabbitMQ account and verified TLS,
like Engagement and Points. Staging runs it only with the `account_management` capability and an approved broker plan.
"""
from .broker import build_app, validate_broker_url  # noqa: F401 - the broker checks are re-exported for tests
from .delivery_policy import consumer_task_base

QUEUE = "kolovibe.identity"
DOMAIN_ERASURE_CONFIRMED = {
    service: f"kolovibe.{service}.privacy.erasure_confirmed.v1"
    for service in ("finance", "events", "advertising", "points")
}
DOMAIN_EXPORT_DELIVERED = {
    service: f"kolovibe.{service}.privacy.export_delivered.v1"
    for service in ("finance", "events", "advertising", "points")
}


# Explicit worker entrypoint: celery -A service.celery_app:app worker -Q kolovibe.identity
app = build_app("account_management", QUEUE, "kolovibe-identity")


# Bounded retry and sanitized dead-lettering (#311, DEC-P2-21): service/delivery_policy.py.
@app.task(name="kolovibe.identity.event", ignore_result=True, base=consumer_task_base("identity", QUEUE))
def receive_event(event_id, event_type, payload, signature=None):
    """Apply an erasure confirmation or an export part once. Anything else is rejected, never acknowledged as handled."""
    from .event_signing import UnverifiedEvent, verify

    from .events import ERASURE_CONFIRMED, ERASURE_SERVICES, EXPORT_DELIVERED

    replies, participants = (ERASURE_CONFIRMED, EXPORT_DELIVERED), frozenset(ERASURE_SERVICES)
    # DEC-P2-21 item 4: a reply is accepted only from a participating service, and only about itself.
    producer = verify(event_id, event_type, payload, signature, audience="identity",
                      producers={t: participants for t in replies}, legacy_default=())
    if producer is None or not isinstance(payload, dict) or payload.get("service") != producer:
        raise UnverifiedEvent("A service may only report its own erasure or export")
    import django
    django.setup()
    from .access_export import deliver
    from .erasure import confirm
    from .events import ERASURE_CONFIRMED, EXPORT_DELIVERED

    if not isinstance(payload, dict):
        raise ValueError("Unexpected Identity event")
    if event_type == ERASURE_CONFIRMED:
        return confirm(event_id, payload)
    if event_type == EXPORT_DELIVERED:
        return deliver(event_id, payload)
    raise ValueError("Unexpected Identity event")


@app.task(name="kolovibe.identity.domain_event.v1", ignore_result=True,
          base=consumer_task_base("identity", QUEUE))
def receive_domain_event(event_id, event_type, envelope, signature=None):
    """Receive one signed domain-v1 privacy confirmation or export from a commercial/data service."""
    from .event_signing import UnverifiedEvent, verify_domain

    producers = {
        **{kind: frozenset({service}) for service, kind in DOMAIN_ERASURE_CONFIRMED.items()},
        **{kind: frozenset({service}) for service, kind in DOMAIN_EXPORT_DELIVERED.items()},
    }
    producer = verify_domain(
        event_id, event_type, envelope, signature, audience="identity", producers=producers,
    )
    payload = envelope.get("data") if isinstance(envelope, dict) else None
    if not isinstance(payload, dict) or payload.get("service") != producer:
        raise UnverifiedEvent("A service may only report its own erasure or export")

    import django
    django.setup()
    from .access_export import deliver
    from .erasure import confirm

    if event_type in DOMAIN_ERASURE_CONFIRMED.values():
        return confirm(event_id, payload)
    if event_type in DOMAIN_EXPORT_DELIVERED.values():
        return deliver(event_id, payload)
    raise UnverifiedEvent("Unexpected Identity domain event")
