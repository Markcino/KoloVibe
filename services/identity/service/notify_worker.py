"""FP-NT: Identity's notification worker for other services' signed, ids-only domain-v1 facts.

A separate worker on its own queue, `kolovibe.identity.notify`, switched by the `notifications` staging capability, so
it can hold its own broker account and never shares the erasure worker's queue. Unsigned messages are never accepted.
Not imported by Django's HTTP settings.
"""
from .broker import build_app
from .delivery_policy import TransientError, consumer_task_base

QUEUE = "kolovibe.identity.notify"
TASK = "kolovibe.identity.domain_event.v1"

# Explicit worker entrypoint: celery -A service.notify_worker:app worker -Q kolovibe.identity.notify
app = build_app("notifications", QUEUE, "kolovibe-identity-notify")


@app.task(name=TASK, ignore_result=True, base=consumer_task_base("identity", QUEUE, transient=(TransientError,)))
def receive_event(event_id, event_type, payload, signature=None):
    """Verify, ask the owning service who to tell, then create each notice once. A fact never names its recipients."""
    from .event_signing import verify_domain
    from .notification_intake import PRODUCERS

    producer = verify_domain(event_id, event_type, payload, signature, audience="identity", producers=PRODUCERS)
    import django
    django.setup()
    from .notification_intake import receive

    return receive(event_id, event_type, payload, producer)
