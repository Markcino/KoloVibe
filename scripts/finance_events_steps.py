"""Child-process steps for scripts/verify_finance_events_broker.py (issue 383): run Finance's or Events' real code
against its own disposable SQLite database.

Usage: python scripts/finance_events_steps.py <finance|events> <step> '<json arguments>'
The parent supplies KOLOVIBE_STEPS_DATABASE (the SQLite file), the broker URL and the signing environment. Two services
cannot share a process (both are the Python package `service`), which is also how they run in production. Each step
prints one `RESULT <json>` line.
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
    # A settings module that only points the service at the disposable database: everything else is the service's own.
    database = Path(os.environ["KOLOVIBE_STEPS_DATABASE"])
    overlay = database.parent / ("settings-" + service)  # inside the parent's disposable directory
    overlay.mkdir(exist_ok=True)
    (overlay / "kv_steps_settings.py").write_text(SETTINGS % str(database))
    sys.path[:0] = [str(directory), str(ROOT / "services"), str(overlay)]
    os.chdir(directory)
    os.environ["DJANGO_SETTINGS_MODULE"] = "kv_steps_settings"
    import django

    django.setup()


def migrate(arguments):
    from django.core.management import call_command

    call_command("migrate", "--noinput", verbosity=0)
    return {"migrated": True}


def finance_failed_fact(arguments):
    """A created sandbox payment settled as failed: the outcome and its fact commit together (no ledger needed)."""
    from django.utils import timezone
    from service import payments
    from service.models import Payment, PaymentFact

    payment = Payment.objects.create(
        order_id=uuid.uuid4(), buyer_id=uuid.uuid4(), event_id=uuid.uuid4(), organizer_id=uuid.uuid4(),
        currency="USD", amount_minor=100, organizer_payable_minor=90, platform_fee_minor=10,
        fee_policy_id=uuid.uuid4(), pricing_snapshot_hash="ab" * 32, expires_at=timezone.now() + timedelta(minutes=10))
    payments.settle(payment.id, "failed", reason_code="sandbox_declined")
    fact = PaymentFact.objects.get(payment=payment)
    return {"payment_id": str(payment.id), "fact_id": str(fact.id)}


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
    from service.models import FinanceFact, Ticket

    return {"facts": sorted([str(row.event_id), row.event_type, row.outcome]
                            for row in FinanceFact.objects.all()), "tickets": Ticket.objects.count()}


STEPS = {("finance", "migrate"): migrate, ("finance", "failed_fact"): finance_failed_fact,
         ("finance", "dispatch"): finance_dispatch, ("finance", "reset"): finance_reset,
         ("events", "migrate"): migrate, ("events", "worker"): events_worker, ("events", "state"): events_state}


def main():
    service, step, arguments = sys.argv[1], sys.argv[2], json.loads(sys.argv[3] if len(sys.argv) > 3 else "{}")
    if (service, step) not in STEPS:
        raise SystemExit("unknown step")
    setup(service)
    print("RESULT " + json.dumps(STEPS[(service, step)](arguments)), flush=True)


if __name__ == "__main__":
    main()
