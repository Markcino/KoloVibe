"""RabbitMQ-backed Celery worker for Business: erasure requests (Decision C slice 2d).

Not imported by Django's HTTP settings. The worker needs an explicitly provisioned RabbitMQ account and verified TLS,
like the other services' workers. It accepts only Identity's privacy erasure and export requests, in every mode.

Local development reads the broker URI from settings (DJANGO_SETTINGS_MODULE must be set). Staging and production run
the worker and its confirmation dispatcher only as the erasure-only worker of the owner decision of 21 December 2026
(E-09, "Add erasure-only workers"): only when the validated capability set names `privacy_erasure`, with the broker URI
and CA from the deployed secret files (staging_runtime.broker_url, broker_ca). Anything else refuses to start.
"""
import ssl
from urllib.parse import urlsplit

from django.conf import settings
from .delivery_policy import consumer_task_base

QUEUE = "kolovibe.business"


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


PRIVACY_CAPABILITY = "privacy_erasure"


def build_app():
    ca_file = None
    if settings.ENVIRONMENT == "local":
        broker = validate_broker_url(settings.ERASURE_BROKER_URL)
    elif settings.ENVIRONMENT in ("staging", "production") and PRIVACY_CAPABILITY in getattr(
            settings, "STAGING_CAPABILITIES", frozenset()):
        from staging_runtime import broker_ca, broker_url

        broker, ca_file = validate_broker_url(broker_url()), broker_ca()
    else:
        raise RuntimeError("Celery worker deployment is blocked until environment review")
    from celery import Celery

    app = Celery("kolovibe-business")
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


# Explicit worker entrypoint: celery -A service.celery_app:app worker -Q kolovibe.business
app = build_app()


# Bounded retry and sanitized dead-lettering (#311, DEC-P2-21): service/delivery_policy.py.
@app.task(name="kolovibe.business.event", ignore_result=True, base=consumer_task_base("business", QUEUE))
def receive_event(event_id, event_type, payload, signature=None):
    """Apply an erasure or export request once. Anything else is rejected, never acknowledged as handled."""
    from .event_signing import verify

    # DEC-P2-21 item 4: only Identity may ask, and only for this service (service/event_signing.py).
    verify(event_id, event_type, payload, signature, audience="business",
           producers={t: frozenset({"identity"}) for t in ("privacy.erasure_requested", "privacy.export_requested")}, legacy_default=("privacy.erasure_requested", "privacy.export_requested"))
    import django
    django.setup()
    from .events import ERASURE_REQUESTED, EXPORT_REQUESTED
    from .privacy import erase, export

    if not isinstance(payload, dict) or event_type not in (ERASURE_REQUESTED, EXPORT_REQUESTED):
        raise ValueError("Unexpected Business event")
    return (erase if event_type == ERASURE_REQUESTED else export)(event_id, payload)
