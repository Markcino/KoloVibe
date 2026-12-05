"""Reconcile one day of sandbox provider outcomes. No scheduler or external provider is configured."""
from datetime import date

from django.core.management.base import BaseCommand, CommandError

from service import payment_providers, payments, policy


class Command(BaseCommand):
    help = "Sandbox only: record a deterministic daily payment reconciliation."

    def add_arguments(self, parser):
        parser.add_argument("day", type=date.fromisoformat)

    def handle(self, *args, day, **options):
        try:
            run = payments.reconcile_daily(payment_providers.sandbox_provider(), day)
        except (ValueError, policy.PolicyUnavailable) as error:
            raise CommandError(getattr(error, "code", str(error))) from None
        states = {}
        for state in ("matching", "unmatched", "exception"):
            states[state] = run.records.filter(state=state).count()
        self.stdout.write(
            f"{run.id} {run.reconciliation_date} matching {states['matching']} "
            f"unmatched {states['unmatched']} exception {states['exception']}"
        )
