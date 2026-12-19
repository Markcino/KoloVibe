"""RabbitMQ-backed Celery worker for Moderation: erasure requests (Decision C slice 2b).

Not imported by Django's HTTP settings. The worker needs an explicitly provisioned RabbitMQ account and verified TLS,
like Identity and Engagement. Staging would run it only with the `account_management` capability, which Moderation is
not granted yet, so the worker stays blocked there until the owner approves the broker plan.
"""
import os
import ssl
from urllib.parse import urlsplit

from .delivery_policy import consumer_task_base

QUEUE = "kolovibe.moderation"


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
    elif environment in ("staging", "production") and "account_management" in os.getenv("KOLOVIBE_STAGING_CAPABILITIES", "").split(","):
        from staging_runtime import broker_ca, broker_url

        broker, ca_file = validate_broker_url(broker_url()), broker_ca()
    else:
        raise RuntimeError("Celery worker deployment is blocked until environment review")
    from celery import Celery

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "service.settings")
    app = Celery("kolovibe-moderation")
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


# Explicit worker entrypoint: celery -A service.celery_app:app worker -Q kolovibe.moderation
app = build_app()


# Bounded retry and sanitized dead-lettering (#311, DEC-P2-21): service/delivery_policy.py.
@app.task(name="kolovibe.moderation.event", ignore_result=True, base=consumer_task_base("moderation", QUEUE))
def receive_event(event_id, event_type, payload, signature=None):
    """Apply an erasure or export request once. Anything else is rejected, never acknowledged as handled."""
    from .event_signing import verify

    # DEC-P2-21 item 4: only Identity may ask, and only for this service (service/event_signing.py).
    verify(event_id, event_type, payload, signature, audience="moderation",
           producers={t: frozenset({"identity"}) for t in ("privacy.erasure_requested", "privacy.export_requested")}, legacy_default=("privacy.erasure_requested", "privacy.export_requested"))
    import django
    django.setup()
    from .events import ERASURE_REQUESTED, EXPORT_REQUESTED
    from .privacy import erase, export

    if not isinstance(payload, dict) or event_type not in (ERASURE_REQUESTED, EXPORT_REQUESTED):
        raise ValueError("Unexpected Moderation event")
    return (erase if event_type == ERASURE_REQUESTED else export)(event_id, payload)
