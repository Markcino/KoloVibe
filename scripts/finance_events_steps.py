"""Child-process steps for scripts/verify_finance_events_broker.py (issue 383).

Run Finance's or Events' real code against its own disposable database. The broker recovery harness supplies PostgreSQL
settings; the configuration-isolation tests can still use KOLOVIBE_STEPS_DATABASE for a disposable SQLite database.
Two services cannot share a process (both are the Python package `service`), which is also how they run in production.
Each normal step prints one `RESULT <json>` line.
"""
import json
import os
import sys
import uuid
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = '''from service.settings import *  # noqa: F401,F403
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": %r, "OPTIONS": {"timeout": 30}}}
'''


def setup(service):
    directory = ROOT / "services" / service
    if os.environ.get("KOLOVIBE_DB_NAME"):
        sys.path[:0] = [str(directory), str(ROOT / "services")]
        settings = "service.settings"
    else:
        # A settings module that only points the service at the disposable database: everything else is its own.
        database = Path(os.environ["KOLOVIBE_STEPS_DATABASE"])
        overlay = database.parent / ("settings-" + service)
        overlay.mkdir(exist_ok=True)
        (overlay / "kv_steps_settings.py").write_text(SETTINGS % str(database))
        sys.path[:0] = [str(directory), str(ROOT / "services"), str(overlay)]
        settings = "kv_steps_settings"
    os.chdir(directory)
    os.environ["DJANGO_SETTINGS_MODULE"] = settings
    import django

    django.setup()


def migrate(arguments):
    from django.core.management import call_command

    call_command("migrate", "--noinput", verbosity=0)
    return {"migrated": True}


def finance_failed_fact(arguments):
    """A created sandbox payment settled as failed: the outcome and its fact commit together (no ledger needed)."""
    payment, fact = create_failed_fact()
    return {"payment_id": str(payment.id), "fact_id": str(fact.id)}


def create_failed_fact():
    from django.utils import timezone
    from service import payments
    from service.models import Payment, PaymentFact

    payment = Payment.objects.create(
        order_id=uuid.uuid4(), buyer_id=uuid.uuid4(), event_id=uuid.uuid4(), organizer_id=uuid.uuid4(),
        currency="USD", amount_minor=100, organizer_payable_minor=90, platform_fee_minor=10,
        fee_policy_id=uuid.uuid4(), pricing_snapshot_hash="ab" * 32, expires_at=timezone.now() + timedelta(minutes=10))
    payments.settle(payment.id, "failed", reason_code="sandbox_declined")
    fact = PaymentFact.objects.get(payment=payment)
    return payment, fact


def finance_transaction_probe(arguments):
    """Show the same PostgreSQL rollback and commit boundary for the outcome and its outbox fact."""
    from unittest.mock import patch

    from django.db import IntegrityError, connection
    from django.utils import timezone
    from service import payments
    from service.models import Payment, PaymentFact

    def payment():
        return Payment.objects.create(
            order_id=uuid.uuid4(), buyer_id=uuid.uuid4(), event_id=uuid.uuid4(), organizer_id=uuid.uuid4(),
            currency="USD", amount_minor=100, organizer_payable_minor=90, platform_fee_minor=10,
            fee_policy_id=uuid.uuid4(), pricing_snapshot_hash="ab" * 32,
            expires_at=timezone.now() + timedelta(minutes=10))

    rolled = payment()
    rollback_error = None
    try:
        with patch("service.payments.PaymentFact.objects.create", side_effect=IntegrityError("outbox insert refused")):
            payments.settle(rolled.id, "failed", reason_code="sandbox_declined")
    except IntegrityError as error:
        rollback_error = type(error).__name__
    rolled.refresh_from_db()
    rolled_facts = PaymentFact.objects.filter(payment=rolled).count()

    committed = payment()
    payments.settle(committed.id, "failed", reason_code="sandbox_declined")
    committed.refresh_from_db()
    committed_fact = PaymentFact.objects.get(payment=committed)
    return {
        "vendor": connection.vendor,
        "rollback": {"error": rollback_error, "payment_state": rolled.state, "facts": rolled_facts},
        "commit": {"payment_id": str(committed.id), "fact_id": str(committed_fact.id),
                   "payment_state": committed.state,
                   "facts": PaymentFact.objects.filter(payment=committed).count()},
    }


def finance_dispatch(arguments):
    from service import fact_publisher
    from service.broker import build_app
    from service.models import PaymentFact

    errors = []
    try:
        sent = fact_publisher.dispatch(build_app(), 100)
    except Exception as error:  # noqa: BLE001 - reported by type only
        sent, errors = 0, [type(error).__name__]
    return {"sent": sent, "errors": errors,
            "unpublished": PaymentFact.objects.filter(published_at__isnull=True).count()}


def finance_dispatch_crash_after_publish(arguments):
    """End this process after RabbitMQ accepted the publish but before Finance commits published_at."""
    from unittest.mock import patch

    from django.db.models.query import QuerySet
    from service import fact_publisher
    from service.broker import build_app
    from service.models import PaymentFact

    update = QuerySet.update

    def interrupted(queryset, **kwargs):
        if queryset.model is PaymentFact and "published_at" in kwargs:
            os._exit(86)
        return update(queryset, **kwargs)

    with patch.object(QuerySet, "update", interrupted):
        fact_publisher.dispatch(build_app(), 100)


def finance_dispatch_lost_confirmation(arguments):
    """Report an unconfirmed publish even though the real broker accepted it, leaving a durable outbox retry."""
    from service import fact_publisher
    from service.broker import build_app
    from service.models import PaymentFact

    app = build_app()
    send_task = app.send_task

    def accepted_but_unconfirmed(*args, **kwargs):
        send_task(*args, **kwargs)
        raise TimeoutError("publisher confirmation unavailable")

    app.send_task = accepted_but_unconfirmed
    errors = []
    try:
        sent = fact_publisher.dispatch(app, 100)
    except Exception as error:  # noqa: BLE001 - reported by type only
        sent, errors = 0, [type(error).__name__]
    finally:
        app.close()
    return {"sent": sent, "errors": errors,
            "unpublished": PaymentFact.objects.filter(published_at__isnull=True).count()}


def finance_state(arguments):
    from django.db import connection
    from service.models import PaymentFact

    rows = PaymentFact.objects.order_by("occurred_at", "id")
    return {
        "vendor": connection.vendor,
        "facts": [{"id": str(row.id), "published": row.published_at is not None} for row in rows],
        "unpublished": rows.filter(published_at__isnull=True).count(),
    }


def finance_reset(arguments):
    """Mark every fact unpublished again, as if each broker confirm had been lost before the commit."""
    from service.models import PaymentFact

    return {"reset": PaymentFact.objects.update(published_at=None)}


def events_worker(arguments):
    """Run the real worker entry point with a test-only single-process Celery pool."""
    from service.domain_worker import app
    from staging_runtime.roles import run_celery

    app.conf.worker_pool = "solo"
    run_celery("service.domain_worker:app", "kolovibe.events")
    return {}


def events_state(arguments):
    from django.db import connection
    from service.models import FinanceFact, Ticket

    return {"vendor": connection.vendor,
            "facts": sorted([str(row.event_id), row.event_type, row.outcome]
                            for row in FinanceFact.objects.all()), "tickets": Ticket.objects.count()}


def events_inbox_transaction_probe(arguments):
    """A failed consumer transaction must remove the inbox insert; the retry commits it once."""
    from unittest.mock import patch

    from django.db import connection
    import service.api  # noqa: F401 - register the operation modules before ticketing imports finance_facts
    from service import finance_facts
    from service.models import FinanceFact

    args = arguments["args"]
    before = FinanceFact.objects.filter(event_id=args[0]).count()
    error = None
    try:
        with patch("service.finance_facts._failed", side_effect=RuntimeError("interrupted before consumer commit")):
            finance_facts.receive(*args)
    except RuntimeError as raised:
        error = type(raised).__name__
    after_rollback = FinanceFact.objects.filter(event_id=args[0]).count()
    applied = finance_facts.receive(*args)
    duplicate = finance_facts.receive(*args)
    return {
        "vendor": connection.vendor, "error": error, "before": before, "after_rollback": after_rollback,
        "after_commit": FinanceFact.objects.filter(event_id=args[0]).count(),
        "outcomes": [applied, duplicate],
    }


STEPS = {("finance", "migrate"): migrate, ("finance", "failed_fact"): finance_failed_fact,
         ("finance", "transaction_probe"): finance_transaction_probe,
         ("finance", "dispatch"): finance_dispatch, ("finance", "reset"): finance_reset,
         ("finance", "dispatch_crash_after_publish"): finance_dispatch_crash_after_publish,
         ("finance", "dispatch_lost_confirmation"): finance_dispatch_lost_confirmation,
         ("finance", "state"): finance_state,
         ("events", "migrate"): migrate, ("events", "worker"): events_worker, ("events", "state"): events_state,
         ("events", "inbox_transaction_probe"): events_inbox_transaction_probe}


def main():
    service, step, arguments = sys.argv[1], sys.argv[2], json.loads(sys.argv[3] if len(sys.argv) > 3 else "{}")
    if (service, step) not in STEPS:
        raise SystemExit("unknown step")
    setup(service)
    print("RESULT " + json.dumps(STEPS[(service, step)](arguments)), flush=True)


if __name__ == "__main__":
    main()
