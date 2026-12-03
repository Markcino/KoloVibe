"""The RabbitMQ connection Events' domain-event worker uses (issue 383): authenticated amqps on 5671, verified TLS,
publisher confirms, late acknowledgement after the inbox and effect commit.

Events carries no staging capability (staging_runtime.capabilities), so only the local profile may build this app: a
staging worker needs the owner's approved broker plan first. Not imported by Django's HTTP settings.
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


def build_app(queue, name):
    if os.getenv("KOLOVIBE_ENV") != "local":
        raise RuntimeError("The Events worker is blocked outside local development until the broker plan is approved")
    broker = validate_broker_url(os.getenv("KOLOVIBE_RABBITMQ_URL", ""))
    from celery import Celery

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "service.settings")
    app = Celery(name)
    app.conf.update(
        broker_url=broker, broker_use_ssl={"cert_reqs": ssl.CERT_REQUIRED},
        broker_connection_retry_on_startup=True, broker_transport_options={"confirm_publish": True},
        broker_heartbeat=30, task_default_queue=queue, task_serializer="json", accept_content=["json"],
        result_backend=None, task_ignore_result=True, task_acks_late=True, task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1, task_publish_retry=True,
        task_publish_retry_policy={"max_retries": 3, "interval_start": 0, "interval_step": 1, "interval_max": 3},
    )
    return app
