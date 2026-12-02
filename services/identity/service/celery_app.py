"""RabbitMQ-backed Celery worker for Identity: erasure confirmations (Decision C slice 2a).

Not imported by Django's HTTP settings. The worker needs an explicitly provisioned RabbitMQ account and verified TLS,
like Engagement and Points. Staging runs it only with the `account_management` capability and an approved broker plan.
"""
import os
import ssl
from urllib.parse import urlsplit

from .delivery_policy import consumer_task_base

QUEUE = "kolovibe.identity"


def validate_broker_url(value: str) -> str:
    try:
        parsed = urlsplit(value)
        valid = (parsed.scheme == "amqps" and bool(parsed.hostname) and bool(parsed.username)
                 and bool(parsed.password) and parsed.port in (None, 5671) and not parsed.query and not parsed.fragment)
    except ValueError:
        valid = False
    if not valid:
        raise RuntimeError("KOLOVIBE_RABBITMQ_URL must be an authenticated amqps:// URI using port 5671 with no query or "
                           "fragment")
    return value


def build_app():
    environment = os.getenv("KOLOVIBE_ENV")
    ca_file = None
    if environment == "local":
        broker = validate_broker_url(os.getenv("KOLOVIBE_RABBITMQ_URL", ""))
    elif environment == "staging" and "account_management" in os.getenv("KOLOVIBE_STAGING_CAPABILITIES", "").split(","):
        from staging_runtime import broker_ca, broker_url

        broker, ca_file = validate_broker_url(broker_url()), broker_ca()
    else:
        raise RuntimeError("Celery worker deployment is blocked until environment review")
    from celery import Celery

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "service.settings")
    app = Celery("kolovibe-identity")
    app.conf.update(
        broker_url=broker,
        broker_use_ssl={"cert_reqs": ssl.CERT_REQUIRED, **({"ca_certs": ca_file} if ca_file else {})},
        broker_connection_retry_on_startup=True, broker_transport_options={"confirm_publish": True},
        broker_heartbeat=30, task_default_queue=QUEUE, task_serializer="json", accept_content=["json"],
        result_backend=None, task_ignore_result=True, task_acks_late=True, task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1, task_publish_retry=True,
        task_publish_retry_policy={"max_retries": 3, "interval_start": 0, "interval_step": 1, "interval_max": 3},
    )
    return app


# Explicit worker entrypoint: celery -A service.celery_app:app worker -Q kolovibe.identity
app = build_app()


# Bounded retry and sanitized dead-lettering (#311, DEC-P2-21): service/delivery_policy.py.
@app.task(name="kolovibe.identity.event", ignore_result=True, base=consumer_task_base("identity", QUEUE))
def receive_event(event_id, event_type, payload, signature=None):
    """Apply an erasure confirmation or an export part once. Anything else is rejected, never acknowledged as handled."""
    from .event_signing import UnverifiedEvent, verify

    from .events import ERASURE_CONFIRMED, ERASURE_SERVICES, EXPORT_DELIVERED

    replies, participants = (ERASURE_CONFIRMED, EXPORT_DELIVERED), frozenset(ERASURE_SERVICES)
    # DEC-P2-21 item 4: a reply is accepted only from a participating service, and only about itself.
    producer = verify(event_id, event_type, payload, signature, audience="identity",
                      producers={t: participants for t in replies}, legacy_default=replies)
    if producer is not None and (not isinstance(payload, dict) or payload.get("service") != producer):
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
