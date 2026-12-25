"""Worker and scheduled-job roles for the shared image (Celery is the approved execution mechanism).

A role is an explicit (service, role) pair that needs one approved capability. Nothing is selected by
default and nothing is shell-evaluated: a role maps to a fixed Celery application and queue, or to one
named Django management command that a bounded loop runs on a fixed interval. The service's own staging
configuration (TLS, secrets, capabilities) is loaded first, so a role cannot start on a service that has
not been approved for the capability.
"""

import os
import signal
import sys
import time

# role -> (capability the settings must carry, kind, target, extra)
ROLES = {
    ("content", "media-worker"): ("media", "celery", "service.media_tasks:app", "kolovibe.content.media"),
    ("engagement", "consumer"): ("engagement", "celery", "service.celery_app:app", "kolovibe.engagement"),
    ("points", "consumer"): ("points", "celery", "service.celery_app:app", "kolovibe.points"),
    ("engagement", "dispatch-events"): ("points", "job", "dispatch_engagement_events", None),
    ("points", "deliver-audit"): ("points", "job", "deliver_audit_events", None),
    ("moderation", "deliver-audit"): ("moderation", "job", "deliver_audit_events", None),
    # Video and creator lifecycle evidence (D11-007, D13-002). Both services hold it under their media capability.
    ("content", "deliver-audit"): ("media", "job", "deliver_audit_events", None),
    ("creators", "deliver-audit"): ("media", "job", "deliver_audit_events", None),
    # Decision C account erasure (D13-003, #273). Identity dispatches requests and consumes confirmations; each
    # participating service consumes requests on its own queue and dispatches its confirmations. Engagement's consumer
    # and dispatcher, and Content's media worker, already carry their part. Business is not on staging yet.
    ("identity", "consumer"): ("account_management", "celery", "service.celery_app:app", "kolovibe.identity"),
    ("identity", "dispatch-events"): ("account_management", "job", "dispatch_identity_events", None),
    ("creators", "consumer"): ("account_management", "celery", "service.celery_app:app", "kolovibe.creators"),
    ("creators", "dispatch-events"): ("account_management", "job", "dispatch_creators_events", None),
    ("moderation", "consumer"): ("account_management", "celery", "service.celery_app:app", "kolovibe.moderation"),
    ("moderation", "dispatch-events"): ("account_management", "job", "dispatch_moderation_events", None),
    ("content", "dispatch-events"): ("media", "job", "dispatch_content_events", None),
    ("identity", "deliver-security-audit"): ("privileged", "job", "deliver_security_audit", None),
    # Maintenance (Phase 3 A5): retention of expired throttle/code/session rows and re-publication of stalled
    # media jobs. Both are bounded, idempotent and print counts only.
    ("identity", "purge-security-rows"): ("account_management", "job", "purge_expired_security_rows", None),
    # E-18 (local retest of 25 December 2026): Identity's transactional email (verification and reset codes, the
    # existing-address notice, moderator invitations) is queued by the request and sent by this job. It runs whenever
    # accounts are switched on, because every one of those emails needs accounts (`accounts` below means the
    # KOLOVIBE_STAGING_ACCOUNTS switch, as `privileged` means the privileged switch).
    ("identity", "dispatch-mail"): ("accounts", "job", "dispatch_identity_mail", None),
    ("content", "requeue-media"): ("media", "job", "requeue_stalled_media", None),
    # E-09 (owner decision of 21 December 2026, "Add erasure-only workers"): Identity's erasure and export fan-out also
    # reaches Business, Finance, Events and Advertising. Each gets an erasure-only queue worker, which outside local
    # development accepts only Identity's two privacy requests, and the dispatcher that returns its replies to Identity.
    # They need only `privacy_erasure`, which opens no route, so every feature of those services stays closed.
    ("business", "consumer"): ("privacy_erasure", "celery", "service.celery_app:app", "kolovibe.business"),
    ("business", "dispatch-events"): ("privacy_erasure", "job", "dispatch_business_events", None),
    ("finance", "consumer"): ("privacy_erasure", "celery", "service.domain_worker:app", "kolovibe.finance"),
    ("finance", "dispatch-events"): ("privacy_erasure", "job", "dispatch_privacy_replies", None),
    ("events", "consumer"): ("privacy_erasure", "celery", "service.domain_worker:app", "kolovibe.events"),
    ("events", "dispatch-events"): ("privacy_erasure", "job", "dispatch_privacy_replies", None),
    ("advertising", "consumer"): ("privacy_erasure", "celery", "service.domain_worker:app", "kolovibe.advertising"),
    ("advertising", "dispatch-events"): ("privacy_erasure", "job", "dispatch_privacy_replies", None),
    # E-09c (local retest of 21 to 25 December 2026): Points consumed Identity's requests and wrote its replies, but no
    # process ever sent them. Its reply dispatcher sends only those two reply types to Identity, under the same
    # `points` capability as the Points worker that writes them.
    ("points", "dispatch-events"): ("points", "job", "dispatch_privacy_replies", None),
}

# The E-09 erasure-only roles run in the production stack only: no AWS staging process exists for them
# (infra/swarm/staging-aws.yml), so the production renderer builds their commands itself (render_production_stack.py).
PRIVACY_ERASURE_ROLES = frozenset(role for role, (capability, *_rest) in ROLES.items()
                                  if capability == "privacy_erasure")
# Every role the production renderer builds without an AWS staging process: the erasure-only roles and the Points
# reply dispatcher (E-09c).
PRODUCTION_ONLY_ROLES = PRIVACY_ERASURE_ROLES | frozenset({("points", "dispatch-events")})

# Read-only health signals a job emits after each batch (staging_runtime/signals.py, #145). Only the job that owns a
# backlog reports it, so no extra process runs.
ROLE_SIGNALS = {
    ("points", "deliver-audit"): ("audit_backlog",),
    ("moderation", "deliver-audit"): ("audit_backlog",),
    ("identity", "deliver-security-audit"): ("audit_backlog",),
    ("content", "deliver-audit"): ("audit_backlog",),
    ("creators", "deliver-audit"): ("audit_backlog",),
    ("content", "requeue-media"): ("media_stalled", "queue_depth"),
}


def signals_for(service, role):
    return ROLE_SIGNALS.get((service, role), ())


MIN_INTERVAL, MAX_INTERVAL = 5, 3600
MAX_CONSECUTIVE_FAILURES = 5


def resolve(service, role):
    try:
        return ROLES[(service, role)]
    except KeyError:
        raise RuntimeError("Unsupported worker role for this service") from None


# Roles that sign domain-v1 facts (catalogue `transport.security`): in a deployed profile they refuse to start, and
# their readiness check fails, without a valid event signing key. Before this, Engagement's dispatcher started without
# one and its first follow or comment fact stopped every event behind it (local control test D-08).
SIGNING_ROLES = frozenset({("engagement", "dispatch-events")}) | frozenset(
    role for role in PRODUCTION_ONLY_ROLES if role[1] == "dispatch-events")


def preflight(service, role, settings):
    """Role-specific start-up checks, run before the role starts and by `launch --check-settings --role`.

    E-09a/b (local retest of 21 to 25 December 2026): Identity accepts only signed privacy replies, so in production
    every dispatcher signs (KOLOVIBE_EVENT_PUBLISH_MODE=signed) with a valid key. Before this the production
    dispatchers published unsigned replies, which Identity refused, and an approved deletion never completed.
    """
    environment = getattr(settings, "ENVIRONMENT", None)
    signing = (service, role) in SIGNING_ROLES and environment in ("staging", "production")
    if environment == "production" and role == "dispatch-events":
        from service import event_signing

        if event_signing.publish_mode() != "signed":
            raise RuntimeError("A production dispatcher must sign its events (KOLOVIBE_EVENT_PUBLISH_MODE=signed)")
        signing = True
    if signing:
        from service import event_signing

        try:
            event_signing._signing_key()
        except (OSError, ValueError, TypeError, RuntimeError):
            # Never render the cause: it may carry key material.
            raise RuntimeError("Event signing key is missing or invalid (KOLOVIBE_EVENT_SIGNING_KEY_FILE)") from None


def require_capability(settings, capability):
    if capability == "privileged":
        approved = settings.STAGING_PRIVILEGED
    elif capability == "accounts":
        approved = settings.STAGING_ACCOUNTS
    else:
        approved = capability in settings.STAGING_CAPABILITIES
    if settings.ENVIRONMENT not in ("staging", "production") or not approved:
        raise RuntimeError("The worker role is not approved for this service")


# One process, one task at a time, recycled before it can grow without bound: the media worker runs
# FFmpeg on untrusted uploads in a memory-constrained node. Gossip and mingle stay off; heartbeats stay on.
CELERY_WORKER_OPTIONS = ("--concurrency=1", "--prefetch-multiplier=1", "--loglevel=WARNING",
                         "--max-tasks-per-child=20", "--max-memory-per-child=262144",
                         "--without-gossip", "--without-mingle", "--without-heartbeat")


def celery_argv(queue):
    return ["worker", "-Q", queue, *CELERY_WORKER_OPTIONS]


GUARDED_STRATEGY = "staging_runtime.roles:guarded_strategy"


def guarded_strategy(task, app, consumer, **kwargs):
    """Celery's default task strategy, with malformed task envelopes turned into InvalidTaskError.

    Celery's `on_task_received` handles only InvalidTaskError, ContentDisallowed and DecodeError around the strategy. Any other
    exception while the strategy reads a malformed envelope (a `task` header with a list body, a missing `id`) is "unrecoverable"
    for the whole worker; with late acknowledgement the broker redelivers the message after every restart, so the consumer
    crash-loops until someone purges the queue (Phase 11 D11-001). InvalidTaskError is Celery's own path: it logs the message and
    rejects it without requeue.
    """
    from celery.exceptions import InvalidTaskError
    from celery.worker.strategy import default
    from kombu.exceptions import ContentDisallowed, DecodeError

    handler = default(task, app, consumer, **kwargs)

    def guarded(message, body, ack, reject, callbacks, *args, **kw):
        try:
            return handler(message, body, ack, reject, callbacks, *args, **kw)
        except (InvalidTaskError, ContentDisallowed, DecodeError):
            raise  # Celery already rejects these
        except (KeyError, TypeError, ValueError, AttributeError, UnicodeError) as error:
            raise InvalidTaskError("Malformed task message (" + type(error).__name__ + ")") from error

    return guarded


def guard_malformed_messages(app):
    app.Task.Strategy = GUARDED_STRATEGY
    # A task declared with its own base class (the shared delivery policy, #311) does not inherit from app.Task, so
    # each registered task is guarded too. Without this a malformed envelope would kill the worker again (D11-001).
    for task in app.tasks.values():
        task.Strategy = GUARDED_STRATEGY


def resolve_strategy(app):
    from kombu.utils.imports import symbol_by_name

    return symbol_by_name(app.Task.Strategy)


def run_celery(target, queue, argv_hook=None):
    import importlib

    module, _, attribute = target.partition(":")
    app = getattr(importlib.import_module(module), attribute)
    # Remote control (the `celery.pidbox` exchange and the per-node reply queue) is not used and the broker
    # accounts are not granted configure access to it. It must be off before the worker is built, because the
    # Pidbox/Control bootsteps are chosen from this setting at construction time.
    app.conf.worker_enable_remote_control = False
    guard_malformed_messages(app)
    app.worker_main(celery_argv(queue))


def run_job(command, interval, limit, *, sleep=time.sleep, clock=time.monotonic, call=None, stop=None,
            signals=(), service=None, emit=None):
    """Run one management command in a bounded loop; exit non-zero after repeated failure so Swarm restarts it.

    After every batch, failed or not, the job emits its read-only health signals (a growing backlog matters most
    exactly when delivery fails)."""
    if not MIN_INTERVAL <= interval <= MAX_INTERVAL or not 1 <= limit <= 1000:
        raise RuntimeError("Job interval or batch limit is out of range")
    if signals:
        from staging_runtime import signals as health

        for name in signals:
            health.approved_thresholds(name)  # a malformed threshold stops the job before it starts
        emit = emit or health.emit
    if call is None:
        from django.core.management import call_command as call
    state = {"stop": False}
    if stop is None:
        for number in (signal.SIGTERM, signal.SIGINT):
            signal.signal(number, lambda n, f: state.update(stop=True))
    failures = 0
    while not (stop() if stop else state["stop"]):
        started = clock()
        try:
            call(command, "--limit", str(limit))
            failures = 0
        except Exception as exc:  # noqa: BLE001 - never print the cause: it may carry configuration
            failures += 1
            if command == "dispatch_engagement_events":
                # Only trusted exception type names: never render str(exc), repr(exc), or tracebacks.
                # A wrapped AMQP refusal may be visible only in __cause__.
                cause = exc.__cause__ or exc.__context__
                print(
                    f"Engagement dispatch failure type={type(exc).__name__} "
                    f"cause_type={type(cause).__name__ if cause is not None else 'none'}",
                    file=sys.stderr,
                    flush=True,
                )
            print("Job failed; will retry", file=sys.stderr)
            if failures >= MAX_CONSECUTIVE_FAILURES:
                if signals:
                    emit(service, signals)
                raise SystemExit(1) from None
        if signals:
            emit(service, signals)
        sleep(max(1, interval - (clock() - started)))
    return 0
