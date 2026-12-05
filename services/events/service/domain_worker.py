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
committed. Not imported by Django's HTTP settings.
"""
from .broker import build_app
from .delivery_policy import TransientError, consumer_task_base

QUEUE = "kolovibe.events"
TASK = "kolovibe.events.domain_event.v1"
SUCCEEDED, FAILED = "kolovibe.finance.payment.succeeded.v1", "kolovibe.finance.payment.failed.v1"
# The same allow-list as service/finance_facts.PRODUCERS (tests/test_domain_worker.py keeps them equal); repeated here
# so that verification runs before Django and the models load.
PRODUCERS = {SUCCEEDED: frozenset({"finance"}), FAILED: frozenset({"finance"})}


class IntegrityConflict(ValueError):
    """The same event id arrived with a different body. Terminal: quarantined, never applied or retried."""


# Explicit worker entrypoint: celery -A service.domain_worker:app worker -Q kolovibe.events
app = build_app(QUEUE, "kolovibe-events")


@app.task(name="kolovibe.events.domain_event.v1", ignore_result=True,
          base=consumer_task_base("events", QUEUE, transient=(TransientError,), required_dead_letter_mode="publish",
                                  publish_timeout=app.conf.kolovibe_publish_timeout,
                                  confirm_timeout=app.conf.kolovibe_confirm_timeout))
def receive_event(event_id, event_type, payload, signature=None):
    """Verify, then apply one Finance payment fact once. Returns the finance_facts outcome code."""
    from .event_signing import verify_domain

    verify_domain(event_id, event_type, payload, signature, audience="events", producers=PRODUCERS)
    import django
    django.setup()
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
