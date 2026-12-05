"""Bounded consumer retry and sanitized dead-lettering for the RabbitMQ event consumers (#311).

One identical copy lives in every consumer service (scripts/test_delivery_policy.py keeps them equal), like the shared
service-identity code. The values are the owner's (DEC-P2-08 as clarified by DEC-P2-21, catalogue
`transport.retry_policy`):

- At most 10 deliveries in total. The initial delivery is attempt 1, so at most 9 redeliveries follow.
- Before redelivery n (1..9) the worker waits uniform(0, min(900, 2 * 2^(n-1))) seconds: exponential backoff with full
  jitter. The bounds are 2, 4 ... 512 seconds; the worst case adds up to 1,022 seconds.
- Only transient failures are retried. A terminal failure (schema, integrity, authorization, unknown type) is
  dead-lettered at once, with no retry storm.
- A dead-letter record holds opaque identifiers and integrity metadata only: never the payload, the exception text or
  a traceback. Personal export data therefore never reaches a dead-letter queue.

The redelivery uses Celery's own retry, which republishes to the service's own exchange: the consumer's existing write
grant, and the attempt count travels in the message headers, so it survives a worker restart.
If retry publication fails, the original is held briefly, then requeued without incrementing the attempt count.

Where the dead-letter record goes is chosen by KOLOVIBE_DEAD_LETTER_MODE:

- `log` (the default): one sanitized JSON line on stderr, then the delivery is acknowledged. This needs no broker change.
- `publish`: the record is published, with publisher confirms and `mandatory`, to the service's own exchange under the
  routing key `<queue>.deadletter`, which the operator binds to the bounded queue `<queue>.deadletter`. If the record
  cannot be stored (the queue is missing, the broker refuses or is down) the original delivery is NOT acknowledged:
  the worker pauses for 5 minutes across its attempts, then rejects it with requeue. Publication and logging time
  are additional and can be unbounded; this is not a five-minute wall-clock guarantee.
Consumers requiring a particular mode validate it at startup and keep it for the lifetime of the task policy.

Replay is never done from a dead-letter record. The owning service re-publishes the original event id and digest from
its own PostgreSQL record, through its normal publisher, by an administrator (catalogue `retry_policy.replay`).
For a supported v2 record, publish mode records a consumer-owned digest receipt only after the broker confirms the
mandatory dead-letter publication; without that receipt the replay path refuses before consuming step-up.
"""
import hashlib
import json
import os
import random
import re
import sys
import time
import uuid
from datetime import datetime, timezone

MAX_DELIVERY_ATTEMPTS = 10
BACKOFF_BASE_SECONDS = 2
BACKOFF_CAP_SECONDS = 900
DEAD_LETTER_RETENTION_DAYS = 14
DEAD_LETTER_SUFFIX = ".deadletter"
DEAD_LETTER_MODES = ("log", "publish")
LEGACY_RECORD_VERSION = 1
RECORD_VERSION = 2
# While the dead-letter queue cannot take a record the worker holds the delivery (unacknowledged) and tries again
# every 30 seconds, 10 times (5 minutes of pauses, excluding publishing). Only then is the delivery
# requeued, which re-runs the handler: so the 10-attempt bound can be exceeded only while the dead-letter path itself
# has been down for more than 5 minutes, and never by losing a message.
UNAVAILABLE_PAUSE_SECONDS = 30
UNAVAILABLE_PUBLISH_ATTEMPTS = 10

EVENT_TYPE = re.compile(r"[a-z][a-z0-9_.]{0,99}")
TYPE_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
PRODUCER_NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")
SIGNATURE_FIELDS = {"v", "producer", "audience", "key_id", "issued_at", "signature"}
DOMAIN_ENVELOPE_FIELDS = {
    "schema_version", "event_id", "producer", "type", "occurred_at", "aggregate_id", "aggregate_version",
    "correlation_id", "payload_hash", "data",
}
REPLAYABLE_EVENT_TYPES = {
    ("engagement", "identity"): frozenset({
        "kolovibe.engagement.comment.created.v1",
        "kolovibe.engagement.comment.removed.v1",
        "kolovibe.engagement.follow.created.v1",
    }),
    ("finance", "events"): frozenset({
        "kolovibe.finance.payment.succeeded.v1",
        "kolovibe.finance.payment.failed.v1",
    }),
}
_random = random.SystemRandom()


class TransientError(Exception):
    """A dependency is unavailable. The delivery may succeed later, so it is retried within the bound."""


def backoff_bound(redelivery):
    """Upper bound, in seconds, of the wait before redelivery `redelivery` (1..9)."""
    if not isinstance(redelivery, int) or not 1 <= redelivery < MAX_DELIVERY_ATTEMPTS:
        raise ValueError("Redelivery number is out of range")
    return min(BACKOFF_CAP_SECONDS, BACKOFF_BASE_SECONDS * 2 ** (redelivery - 1))


def backoff_delay(redelivery, rng=_random):
    """Full jitter: uniform between 0 and the bound."""
    return rng.uniform(0, backoff_bound(redelivery))


def transient_errors(extra=()):
    """Failures worth retrying: the database or a network dependency is unavailable, or a concurrent writer won a race
    that a second attempt resolves. Everything else is terminal."""
    from django.db import IntegrityError, InterfaceError, OperationalError

    return (TransientError, OperationalError, InterfaceError, IntegrityError, ConnectionError, TimeoutError,
            *tuple(extra))


def dead_letter_mode():
    mode = os.environ.get("KOLOVIBE_DEAD_LETTER_MODE", "log")
    if mode not in DEAD_LETTER_MODES:
        raise RuntimeError("KOLOVIBE_DEAD_LETTER_MODE must be log or publish")
    return mode


def dead_letter_routing_key(queue):
    return queue + DEAD_LETTER_SUFFIX


def body_digest(args, kwargs):
    """SHA-256 of the canonical JSON task arguments: lets a replay prove it re-sends the same event."""
    canonical = json.dumps([list(args), kwargs or {}], sort_keys=True, separators=(",", ":"), default=str,
                           ensure_ascii=True)
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def _canonical_digest(value):
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def _event_id(value):
    try:
        return str(uuid.UUID(str(value)))
    except (TypeError, ValueError, AttributeError):
        return None


def _domain_replay_metadata(service, args):
    """Return safe v2 locator metadata only for a structurally valid signed domain-v1 envelope.

    The producer field and signature header are not trusted here. Replay treats them only as locators and verifies
    every value against the authoritative producer-owned row before publishing anything.
    """
    if len(args) != 4:
        return None
    event_id = _event_id(args[0])
    event_type, envelope, signature = args[1], args[2], args[3]
    if (event_id is None or not isinstance(event_type, str) or not EVENT_TYPE.fullmatch(event_type)
            or not isinstance(envelope, dict) or set(envelope) != DOMAIN_ENVELOPE_FIELDS
            or type(envelope.get("schema_version")) is not int or envelope["schema_version"] != 1
            or event_type not in REPLAYABLE_EVENT_TYPES.get((envelope.get("producer"), service), frozenset())
            or envelope.get("event_id") != event_id or envelope.get("type") != event_type
            or not isinstance(envelope.get("producer"), str) or not PRODUCER_NAME.fullmatch(envelope["producer"])
            or not isinstance(envelope.get("data"), dict)
            or envelope.get("payload_hash") != _canonical_digest(envelope["data"])
            or not isinstance(signature, dict) or set(signature) != SIGNATURE_FIELDS
            or signature.get("v") != 1 or signature.get("producer") != envelope["producer"]
            or signature.get("audience") != service or not isinstance(signature.get("signature"), str)
            or not signature["signature"] or len(signature["signature"]) > 128):
        return None
    return {
        "event_id": event_id,
        "event_type": event_type,
        "producer": envelope["producer"],
        "event_version": envelope["schema_version"],
        "envelope_digest": _canonical_digest(envelope),
    }


def dead_letter_record(*, service, route, args, kwargs, attempts, failure_class, error, now=None):
    """Identifiers and integrity metadata only. The event type and error type are kept only when they are plain names,
    so no free text from a message or an exception can be copied into the record."""
    args = tuple(args or ())
    event_type = args[1] if len(args) > 1 else None
    error_type = type(error).__name__
    event = _domain_replay_metadata(service, args)
    if event is not None:
        return {
            "record_version": RECORD_VERSION,
            "service": service,
            "route": route,
            **event,
            "attempts": attempts,
            "failure_class": failure_class,
            "error_type": error_type if TYPE_NAME.fullmatch(error_type) else "Exception",
            "dead_lettered_at": (now or datetime.now(timezone.utc)).isoformat(),
        }
    return {
        "record_version": LEGACY_RECORD_VERSION,
        "service": service,
        "route": route,
        "event_id": _event_id(args[0]) if args else None,
        "event_type": event_type if isinstance(event_type, str) and EVENT_TYPE.fullmatch(event_type) else None,
        "body_digest": body_digest(args, kwargs),
        "attempts": attempts,
        "failure_class": failure_class,
        "error_type": error_type if TYPE_NAME.fullmatch(error_type) else "Exception",
        "dead_lettered_at": (now or datetime.now(timezone.utc)).isoformat(),
    }


def _reject_returned_message(error, exchange, routing_key, message):
    raise RuntimeError("Mandatory message was returned by the broker") from error


def publish_dead_letter(app, queue, record, *, timeout=None, confirm_timeout=None):
    """Store the record in `<queue>.deadletter` through the service's own exchange. Raises if it is not stored: the
    publish is confirmed by the broker and `mandatory`, so a missing binding is an error, not a silent drop."""
    from kombu import Exchange, Producer

    with app.connection_for_write() as connection:
        producer = Producer(connection, auto_declare=False, on_return=_reject_returned_message)
        producer.publish(
            record, exchange=Exchange(queue, type="direct", durable=True, no_declare=True),
            routing_key=dead_letter_routing_key(queue), serializer="json", delivery_mode=2, declare=[],
            mandatory=True, retry=True,
            timeout=timeout, confirm_timeout=confirm_timeout,
            retry_policy={"max_retries": 2, "interval_start": 1, "interval_step": 1, "interval_max": 2},
            headers={"kolovibe-record": "dead-letter-v%d" % record["record_version"]},
        )


def confirm_dead_letter_evidence(record):
    """Persist consumer-owned proof only after the broker confirmed the v2 record's publication."""
    if record["record_version"] == RECORD_VERSION:
        from .event_replay_evidence import confirm
        confirm(record)


def _log(kind, record):
    print(json.dumps({kind: record}, sort_keys=True, separators=(",", ":")), file=sys.stderr, flush=True)


def consumer_task_base(service, queue, transient=(), sleep=time.sleep, required_dead_letter_mode=None,
                       publish_timeout=None, confirm_timeout=None):
    """A Celery Task base class that applies this policy to every delivery a worker runs.

    A direct call (tests, the in-process pipeline harness) runs the task body unchanged and lets its exception
    propagate; the policy applies only to deliveries from the broker."""
    from celery import Task
    from celery.exceptions import Ignore, Reject, Retry

    mode = dead_letter_mode()  # a misconfigured worker refuses to start rather than guess
    if required_dead_letter_mode is not None and (
            required_dead_letter_mode not in DEAD_LETTER_MODES or mode != required_dead_letter_mode):
        raise RuntimeError("The required dead-letter mode is not configured")

    class ConsumerPolicyTask(Task):
        def __call__(self, *args, **kwargs):
            request = self.request
            if request.called_directly:
                return super().__call__(*args, **kwargs)
            try:
                return super().__call__(*args, **kwargs)
            except (Retry, Ignore, Reject):
                raise
            except Exception as error:  # noqa: BLE001 - classified below; never rendered
                return self.apply_delivery_policy(error, args, kwargs, request)

        def apply_delivery_policy(self, error, args, kwargs, request):
            attempt = int(request.retries or 0) + 1
            retryable = isinstance(error, transient_errors(transient))
            if retryable and attempt < MAX_DELIVERY_ATTEMPTS:
                # No `exc=`: Celery would log the exception text with the retry.
                try:
                    from kombu import Producer

                    with self.app.connection_for_write() as connection:
                        producer = Producer(connection, auto_declare=False, on_return=_reject_returned_message)
                        raise self.retry(countdown=backoff_delay(attempt), max_retries=MAX_DELIVERY_ATTEMPTS - 1,
                                         producer=producer, mandatory=True, timeout=publish_timeout,
                                         confirm_timeout=confirm_timeout) from None
                except Retry:
                    raise
                except Exception:
                    logging_failed = False
                    try:
                        _log("kolovibe_retry_unavailable", {"service": service, "route": self.name})
                    except Exception:
                        logging_failed = True
                    try:
                        sleep(UNAVAILABLE_PAUSE_SECONDS)
                    except Exception:
                        raise Reject("retry publication and outage pause failed", requeue=True) from None
                    reason = "retry publication and outage logging failed" if logging_failed else \
                             "retry publication unavailable"
                    raise Reject(reason, requeue=True) from None
            record = dead_letter_record(
                service=service, route=self.name, args=args, kwargs=kwargs, attempts=attempt,
                failure_class="transient-exhausted" if retryable else "terminal", error=error)
            if (required_dead_letter_mode or dead_letter_mode()) == "log":
                _log("kolovibe_dead_letter", record)
                return None
            for publish_attempt in range(1, UNAVAILABLE_PUBLISH_ATTEMPTS + 1):
                try:
                    publish_dead_letter(self.app, queue, record, timeout=publish_timeout,
                                        confirm_timeout=confirm_timeout)
                    confirm_dead_letter_evidence(record)
                    return None
                except Exception as failure:  # noqa: BLE001 - the delivery stays on the broker
                    logging_failed = False
                    try:
                        _log("kolovibe_dead_letter_unavailable",
                             {"service": service, "route": self.name, "event_id": record["event_id"],
                              "integrity_digest": record.get("envelope_digest", record.get("body_digest")),
                              "attempts": attempt,
                              "publish_attempt": publish_attempt, "publish_error_type": type(failure).__name__})
                    except Exception:
                        logging_failed = True
                    try:
                        sleep(UNAVAILABLE_PAUSE_SECONDS)
                    except Exception:
                        raise Reject("dead-letter outage pause failed", requeue=True) from None
                    if logging_failed:
                        raise Reject("dead-letter outage logging failed", requeue=True) from None
            # Still unavailable: hand the delivery back to the broker rather than lose it.
            raise Reject("dead-letter queue unavailable", requeue=True)

    return ConsumerPolicyTask
