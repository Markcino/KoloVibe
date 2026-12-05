"""Reconcile one day of sandbox provider outcomes. No scheduler or external provider is configured."""
from datetime import date
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from service import payment_providers, payments, policy


class Command(BaseCommand):
    help = "Sandbox only: record a deterministic daily payment reconciliation."

    def add_arguments(self, parser):
        parser.add_argument("day", type=date.fromisoformat)
        parser.add_argument("statement_file", type=Path)

    def handle(self, *args, day, statement_file, **options):
        try:
            run = payments.reconcile_daily(
                payment_providers.sandbox_provider(), day, statement_file.read_bytes())
        except (OSError, ValueError, policy.PolicyUnavailable) as error:
            raise CommandError(getattr(error, "code", str(error))) from None
        states = {}
        for state in ("matching", "unmatched", "exception"):
            states[state] = run.records.filter(state=state).count()
        self.stdout.write(
            f"{run.id} {run.reconciliation_date} revision {run.revision} matching {states['matching']} "
            f"unmatched {states['unmatched']} exception {states['exception']}"
        )
