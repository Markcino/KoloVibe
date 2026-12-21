"""The RabbitMQ connection Finance uses (issue 383): authenticated amqps on 5671, verified TLS, publisher confirms.

The payment-fact publisher and producer replay (`build_app()`) run only in local development: a deployed publisher
needs the owner's approved broker plan first, and production keeps money closed.

The domain-event worker and its privacy-reply dispatcher (`build_app(..., privacy=True)`) also run in staging and
production, but only as the erasure-only worker of the owner decision of 21 December 2026 (E-09, "Add erasure-only
workers"), and only when KOLOVIBE_STAGING_CAPABILITIES names `privacy_erasure` (`privacy_only`). That worker accepts only
Identity's privacy erasure and export requests; revenue and allocation facts are refused. Its broker URI and CA come
from the deployed secret files (staging_runtime.broker_url, broker_ca), never from the environment.
Not imported by Django's HTTP settings.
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
    raise RuntimeError("The Finance worker runs outside local development only as the erasure-only worker "
                       "(privacy_erasure capability)")


def build_app(name="kolovibe-finance", queue=None, *, privacy=False):
    """`privacy=False` (payment facts, producer replay): local only. `privacy=True`: see `privacy_only`."""
    ca_file = None
    if privacy:
        privacy = privacy_only()
    elif os.getenv("KOLOVIBE_ENV") != "local":
        raise RuntimeError("Finance broker publishing is blocked outside local development until the broker plan is "
                           "approved")
    if os.getenv("KOLOVIBE_ENV") == "local":
        broker = validate_broker_url(os.getenv("KOLOVIBE_RABBITMQ_URL", ""))
    else:
        from staging_runtime import broker_ca, broker_url

        broker, ca_file = validate_broker_url(broker_url()), broker_ca()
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
        broker_heartbeat=30, task_serializer="json", accept_content=["json"], result_backend=None,
        task_ignore_result=True, task_publish_retry=True,
        task_publish_retry_policy={"max_retries": 3, "interval_start": 0, "interval_step": 1, "interval_max": 3},
    )
    if queue is not None:
        app.conf.update(task_default_queue=queue, task_acks_late=True, task_reject_on_worker_lost=True,
                        worker_prefetch_multiplier=1)
    return app
