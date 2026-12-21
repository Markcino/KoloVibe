"""The RabbitMQ connection Events' domain-event worker and privacy-reply dispatcher use: authenticated amqps on 5671,
verified TLS, publisher confirms, late acknowledgement after the inbox and effect commit.

Two modes (`privacy_only`):
- local development runs the full worker, as before;
- staging and production run it only as the erasure-only worker of the owner decision of 21 December 2026 (E-09,
  "Add erasure-only workers"), and only when KOLOVIBE_STAGING_CAPABILITIES names `privacy_erasure`. That worker accepts
  only Identity's privacy erasure and export requests; every other event is refused. Its broker URI and CA come from
  the deployed secret files (staging_runtime.broker_url, broker_ca), never from the environment.
Anything else refuses to start. Not imported by Django's HTTP settings.
Startup also requires explicit positive connect, publish and confirm timeouts in
KOLOVIBE_BROKER_CONNECT_TIMEOUT_SECONDS, KOLOVIBE_BROKER_PUBLISH_TIMEOUT_SECONDS and
KOLOVIBE_BROKER_CONFIRM_TIMEOUT_SECONDS; no production values are supplied here (they are owner inputs).
"""
import os
import ssl
from urllib.parse import urlsplit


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


def _timeout(name):
    try:
        value = int(os.environ[name])
    except (KeyError, ValueError):
        raise RuntimeError(f"{name} must be a positive whole number of seconds") from None
    if value <= 0:
        raise RuntimeError(f"{name} must be a positive whole number of seconds")
    return value


PRIVACY_CAPABILITY = "privacy_erasure"


def privacy_only():
    """False for the full local worker; True for the deployed erasure-only worker. Refuses every other start."""
    environment = os.getenv("KOLOVIBE_ENV")
    if environment == "local":
        return False
    if environment in ("staging", "production") and PRIVACY_CAPABILITY in os.getenv(
            "KOLOVIBE_STAGING_CAPABILITIES", "").split(","):
        return True
    raise RuntimeError("The Events worker runs outside local development only as the erasure-only worker "
                       "(privacy_erasure capability)")


def _broker():
    if os.getenv("KOLOVIBE_ENV") == "local":
        return validate_broker_url(os.getenv("KOLOVIBE_RABBITMQ_URL", "")), None
    from staging_runtime import broker_ca, broker_url

    return validate_broker_url(broker_url()), broker_ca()


def build_app(queue, name):
    privacy = privacy_only()
    # The publish requirement protects the Finance payment facts' replay receipts, which only the full (local) worker
    # accepts. The erasure-only worker uses the platform's dead-letter mode, like every other deployed consumer.
    if not privacy and os.getenv("KOLOVIBE_DEAD_LETTER_MODE") != "publish":
        raise RuntimeError("The Events worker requires KOLOVIBE_DEAD_LETTER_MODE=publish")
    broker, ca_file = _broker()
    connect_timeout = _timeout("KOLOVIBE_BROKER_CONNECT_TIMEOUT_SECONDS")
    publish_timeout = _timeout("KOLOVIBE_BROKER_PUBLISH_TIMEOUT_SECONDS")
    confirm_timeout = _timeout("KOLOVIBE_BROKER_CONFIRM_TIMEOUT_SECONDS")
    from celery import Celery

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "service.settings")
    app = Celery(name)
    app.conf.update(
        broker_url=broker,
        broker_use_ssl={"cert_reqs": ssl.CERT_REQUIRED, **({"ca_certs": ca_file} if ca_file else {})},
        broker_connection_retry_on_startup=True, broker_transport_options={"confirm_publish": True},
        broker_connection_timeout=connect_timeout, kolovibe_publish_timeout=publish_timeout,
        kolovibe_confirm_timeout=confirm_timeout, kolovibe_privacy_only=privacy,
        broker_heartbeat=30, task_default_queue=queue, task_serializer="json", accept_content=["json"],
        result_backend=None, task_ignore_result=True, task_acks_late=True, task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1, task_publish_retry=True,
        task_publish_retry_policy={"max_retries": 3, "interval_start": 0, "interval_step": 1, "interval_max": 3},
    )
    return app
