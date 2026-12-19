"""Celery/RabbitMQ worker for R2 media: local development or the approved staging `media` capability."""

import os
import ssl
from urllib.parse import urlsplit

from celery import Celery
from django.conf import settings
from django.db import DatabaseError

from . import media_encoding, media_storage
from .delivery_policy import consumer_task_base


QUEUE = "kolovibe.content.media"


def _build_app():
    if not settings.LOCAL_MEDIA_ENABLED:
        raise RuntimeError("Media processing is disabled")
    ca_file = None
    if settings.ENVIRONMENT in ("staging", "production"):
        from staging_runtime import broker_ca, broker_url

        broker, ca_file = broker_url(), broker_ca()
    else:
        broker = os.environ.get("KOLOVIBE_RABBITMQ_URL", "")
    try:
        uri = urlsplit(broker)
        valid = (uri.scheme == "amqps" and uri.hostname and uri.username and uri.password
                 and uri.port in (None, 5671) and not uri.query and not uri.fragment)
    except ValueError:
        valid = False
    if not valid:
        raise RuntimeError("Media worker requires an authenticated AMQPS broker")
    app = Celery("kolovibe-content-media", broker=broker)
    app.conf.update(
        broker_use_ssl={"cert_reqs": ssl.CERT_REQUIRED, **({"ca_certs": ca_file} if ca_file else {})},
        broker_connection_retry_on_startup=True,
        broker_transport_options={"confirm_publish": True},
        broker_connection_timeout=5, broker_heartbeat=30,
        task_default_queue=QUEUE, task_serializer="json", accept_content=["json"],
        task_ignore_result=True, task_acks_late=True, task_reject_on_worker_lost=True,
        task_time_limit=240, worker_prefetch_multiplier=1,
        # No remote control: the broker account may not declare `celery.pidbox`.
        worker_enable_remote_control=False,
    )
    return app


app = _build_app()


@app.task(bind=True, name="kolovibe.content.process_video", max_retries=12)
def process_video(self, video_id):
    from .media_processing import LeaseBusy, process

    try:
        process(video_id)
    except LeaseBusy:
        raise self.retry(countdown=60) from None
    except (media_storage.StorageUnavailable, media_encoding.EncoderUnavailable, DatabaseError, OSError):
        raise self.retry(countdown=min(30 * (self.request.retries + 1), 180)) from None


@app.task(bind=True, name="kolovibe.content.render_cover", max_retries=12)
def render_cover(self, video_id):
    from .media_processing import render_cover as render

    try:
        render(video_id)
    except (media_storage.StorageUnavailable, media_encoding.EncoderUnavailable, DatabaseError, OSError):
        raise self.retry(countdown=min(30 * (self.request.retries + 1), 180)) from None


@app.task(bind=True, name="kolovibe.content.process_image", max_retries=12)
def process_image(self, asset_id):
    """Shared image pipeline (P2-E17): the same queue, broker account and retry shape as video processing."""
    from .image_processing import LeaseBusy, process

    try:
        process(asset_id)
    except LeaseBusy:
        raise self.retry(countdown=60) from None
    except (media_storage.StorageUnavailable, media_encoding.EncoderUnavailable, DatabaseError, OSError):
        raise self.retry(countdown=min(30 * (self.request.retries + 1), 180)) from None


# Bounded retry and sanitized dead-lettering (#311, DEC-P2-21): service/delivery_policy.py. An R2 outage or a local
# I/O failure is transient, like a database outage.
@app.task(name="kolovibe.content.event", ignore_result=True,
          base=consumer_task_base("content", QUEUE, transient=(media_storage.StorageUnavailable, OSError)))
def receive_event(event_id, event_type, payload, signature=None):
    """Decision C: erase one creator's videos, or assemble their export, once. Anything else is rejected, never
    acknowledged as handled."""
    from .event_signing import verify

    # DEC-P2-21 item 4: only Identity may ask, and only for this service (service/event_signing.py).
    verify(event_id, event_type, payload, signature, audience="content",
           producers={t: frozenset({"identity"}) for t in ("privacy.erasure_requested", "privacy.export_requested")}, legacy_default=("privacy.erasure_requested", "privacy.export_requested"))
    from .events import ERASURE_REQUESTED, EXPORT_REQUESTED
    from .privacy import erase, export

    if not isinstance(payload, dict) or event_type not in (ERASURE_REQUESTED, EXPORT_REQUESTED):
        raise ValueError("Unexpected Content event")
    return (erase if event_type == ERASURE_REQUESTED else export)(event_id, payload)
