"""Finance's worker for signed domain events on `kolovibe.finance` (catalogue task `kolovibe.finance.domain_event.v1`).

Identity privacy requests go to service/privacy.py. The revenue and allocation-basis facts (`INBOX_PRODUCERS`, the same
allowlist as service/inbox.py) go to `inbox.receive`, which verifies the signature again, and commits the inbox row
with its effect. A verified message that breaks its contract or restates a known fact differently is terminal and is
dead-lettered at once; a missing Finance policy file is transient (the delivery is retried, never guessed).

Outside local development the worker runs only as the erasure-only worker (owner decision of 21 December 2026, E-09;
service/broker.privacy_only): its allow-list is the two Identity privacy requests alone, so a revenue or allocation
fact fails verification and is dead-lettered as terminal, never applied and never acknowledged as handled.
"""
from .broker import build_app
from .delivery_policy import consumer_task_base
from .policy import PolicyUnavailable

QUEUE = "kolovibe.finance"
TASK = "kolovibe.finance.domain_event.v1"
ERASURE_REQUESTED = "kolovibe.identity.privacy.erasure_requested.v1"
EXPORT_REQUESTED = "kolovibe.identity.privacy.export_requested.v1"
INVOICE_ISSUED = "kolovibe.advertising.invoice.issued.v1"
VIEWS_SNAPSHOT_FINALIZED = "kolovibe.engagement.qualified_views_snapshot.finalized.v1"
INBOX_PRODUCERS = {
    INVOICE_ISSUED: frozenset({"advertising"}),
    VIEWS_SNAPSHOT_FINALIZED: frozenset({"engagement"}),
}
PRIVACY_PRODUCERS = {
    ERASURE_REQUESTED: frozenset({"identity"}),
    EXPORT_REQUESTED: frozenset({"identity"}),
}
PRODUCERS = {**PRIVACY_PRODUCERS, **INBOX_PRODUCERS}

# Explicit worker entrypoint: celery -A service.domain_worker:app worker -Q kolovibe.finance
app = build_app(queue=QUEUE, privacy=True)
PRIVACY_ONLY = app.conf.kolovibe_privacy_only
ACCEPTED = PRIVACY_PRODUCERS if PRIVACY_ONLY else PRODUCERS


@app.task(name=TASK, ignore_result=True, base=consumer_task_base("finance", QUEUE, transient=(PolicyUnavailable,)))
def receive_event(event_id, event_type, payload, signature=None):
    from .event_signing import verify_domain

    verify_domain(event_id, event_type, payload, signature, audience="finance", producers=ACCEPTED)
    if event_type not in ACCEPTED:  # unreachable after verification; kept so no later edit can widen the worker
        raise ValueError("Unexpected Finance domain event")
    import django
    django.setup()

    if event_type in INBOX_PRODUCERS:
        from . import inbox
        return inbox.receive(event_id, event_type, payload, signature)
    from .privacy import erase, export

    data = payload.get("data") if isinstance(payload, dict) else None
    if event_type == ERASURE_REQUESTED:
        return erase(event_id, data)
    if event_type == EXPORT_REQUESTED:
        return export(event_id, data)
    raise ValueError("Unexpected Finance domain event")
