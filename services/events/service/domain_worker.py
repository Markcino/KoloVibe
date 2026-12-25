"""Events' worker for signed domain-v1 facts on its own queue, `kolovibe.events` (issue 383; catalogue
transport.finance_to_events_outcomes; DEC-P2-24).

Today it accepts only Finance's payment facts. The task verifies the signature, the audience (`events`) and the
producer allow-list (only Finance, only for these two types) before Django is even set up, then hands the message to
service/finance_facts.receive, which verifies again, checks the data against the catalogue schema and applies the fact
once under the inbox (producer, event id) in the same transaction as the effect. Unsigned messages are never accepted.

Delivery (service/delivery_policy.py, the shared copy):
- an unverified, malformed or unknown message (UnverifiedEvent) is terminal: dead-lettered at once, never retried;
- the same event id with a different body is an integrity conflict: never applied, dead-lettered as terminal so it is
  quarantined and alerted (ids and digest only, never the body);
- a redelivery of an applied fact returns `duplicate` and changes nothing;
- a database outage or a missing currency policy is transient and retried within the owner's bound (10 deliveries).

The broker acknowledges a delivery only after the task returns (late acks), so only after the inbox row and the effect
committed. The worker refuses to start without a readable, valid trusted key for every allowed producer. Not imported
by Django's HTTP settings.

Outside local development the worker runs only as the erasure-only worker (owner decision of 21 December 2026, E-09;
service/broker.privacy_only): its allow-list is the two Identity privacy requests alone, so a Finance payment or
refund fact fails verification and is dead-lettered as terminal, never applied and never acknowledged as handled. It
then needs a trusted key for Identity only, and uses the platform's dead-letter mode (the publish requirement protects
the payment facts' replay receipts, which this mode never accepts).
"""
from .broker import build_app
from .delivery_policy import TransientError, consumer_task_base

QUEUE = "kolovibe.events"
TASK = "kolovibe.events.domain_event.v1"
SUCCEEDED, FAILED = "kolovibe.finance.payment.succeeded.v1", "kolovibe.finance.payment.failed.v1"
REFUND_SETTLED, REFUND_FAILED = "kolovibe.finance.refund.settled.v1", "kolovibe.finance.refund.failed.v1"
# The same allow-list as service/finance_facts.PRODUCERS (tests/test_domain_worker.py keeps them equal); repeated here
# so that verification runs before Django and the models load.
PRODUCERS = {SUCCEEDED: frozenset({"finance"}), FAILED: frozenset({"finance"}),
             REFUND_SETTLED: frozenset({"finance"}), REFUND_FAILED: frozenset({"finance"})}
PRIVACY_ERASURE = "kolovibe.identity.privacy.erasure_requested.v1"
PRIVACY_EXPORT = "kolovibe.identity.privacy.export_requested.v1"
PRIVACY_PRODUCERS = {
    PRIVACY_ERASURE: frozenset({"identity"}),
    PRIVACY_EXPORT: frozenset({"identity"}),
}


class IntegrityConflict(ValueError):
    """The same event id arrived with a different body. Terminal: quarantined, never applied or retried."""


def require_trust(producers):
    """Refuse to start unless every allowed producer has a readable, valid trusted key.

    Verification reads the trust configuration for each message, and a refusal is terminal. A worker started without
    usable trust would therefore dead-letter every genuine fact that Finance has already marked published.
    """
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    from .event_signing import _b64decode, _json_source

    try:
        data = _json_source("KOLOVIBE_EVENT_TRUST_FILE", "KOLOVIBE_EVENT_TRUST")
    except (OSError, ValueError):
        raise RuntimeError("The Events worker cannot read its event trust configuration") from None
    for producer in sorted(frozenset().union(*producers.values())):
        keys = data.get(producer) if isinstance(data, dict) else None
        if not isinstance(keys, dict) or not keys:
            raise RuntimeError(f"The Events worker has no trusted key for {producer}")
        for key in keys.values():
            try:
                Ed25519PublicKey.from_public_bytes(_b64decode(key, 32))
            except ValueError:
                raise RuntimeError(f"The Events worker has an invalid trusted key for {producer}") from None


# Explicit worker entrypoint: celery -A service.domain_worker:app worker -Q kolovibe.events
app = build_app(QUEUE, "kolovibe-events")
PRIVACY_ONLY = app.conf.kolovibe_privacy_only
ACCEPTED = dict(PRIVACY_PRODUCERS) if PRIVACY_ONLY else {**PRODUCERS, **PRIVACY_PRODUCERS}
require_trust(ACCEPTED)


@app.task(name="kolovibe.events.domain_event.v1", ignore_result=True,
          base=consumer_task_base("events", QUEUE, transient=(TransientError,),
                                  required_dead_letter_mode=None if PRIVACY_ONLY else "publish",
                                  publish_timeout=app.conf.kolovibe_publish_timeout,
                                  confirm_timeout=app.conf.kolovibe_confirm_timeout))
def receive_event(event_id, event_type, payload, signature=None):
    """Verify, then apply one Finance payment fact once. Returns the finance_facts outcome code."""
    from .event_signing import verify_domain

    verify_domain(event_id, event_type, payload, signature, audience="events", producers=ACCEPTED)
    if event_type not in ACCEPTED:  # unreachable after verification; kept so no later edit can widen the worker
        raise ValueError("Unexpected Events domain event")
    import django
    django.setup()
    if event_type in PRIVACY_PRODUCERS:
        from .privacy import erase, export

        data = payload.get("data") if isinstance(payload, dict) else None
        return (erase if event_type == PRIVACY_ERASURE else export)(event_id, data)
    from .errors import ApiError
    from .finance_facts import INTEGRITY_CONFLICT, receive

    try:
        outcome = receive(event_id, event_type, payload, signature)
    except ApiError as error:
        if error.code == "policy_unavailable":
            raise TransientError("policy_unavailable") from None  # rolled back; a later delivery may succeed
        raise
    if outcome == INTEGRITY_CONFLICT:
        raise IntegrityConflict("Event id reused with a different body")
    return outcome
