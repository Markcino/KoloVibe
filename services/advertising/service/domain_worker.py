"""Advertising's worker for signed domain-v1 privacy requests on `kolovibe.advertising`.

It accepts only Identity's privacy erasure and export requests, in every mode. Local development runs it as before;
staging and production run it only as the erasure-only worker (owner decision of 21 December 2026, E-09;
service/broker.privacy_only). Anything else is refused at verification and dead-lettered as terminal.
"""
from .broker import build_app
from .delivery_policy import consumer_task_base

QUEUE = "kolovibe.advertising"
TASK = "kolovibe.advertising.domain_event.v1"
ERASURE_REQUESTED = "kolovibe.identity.privacy.erasure_requested.v1"
EXPORT_REQUESTED = "kolovibe.identity.privacy.export_requested.v1"
PRODUCERS = {
    ERASURE_REQUESTED: frozenset({"identity"}),
    EXPORT_REQUESTED: frozenset({"identity"}),
}

# Explicit worker entrypoint: celery -A service.domain_worker:app worker -Q kolovibe.advertising
app = build_app(QUEUE, "kolovibe-advertising")


@app.task(name=TASK, ignore_result=True, base=consumer_task_base("advertising", QUEUE))
def receive_event(event_id, event_type, payload, signature=None):
    from .event_signing import verify_domain

    verify_domain(event_id, event_type, payload, signature, audience="advertising", producers=PRODUCERS)
    import django
    django.setup()
    from .privacy import erase, export

    data = payload.get("data") if isinstance(payload, dict) else None
    if event_type == ERASURE_REQUESTED:
        return erase(event_id, data)
    if event_type == EXPORT_REQUESTED:
        return export(event_id, data)
    raise ValueError("Unexpected Advertising domain event")
