"""Recompute every book's hash chain, balances and projections; exit non-zero on any problem (INV-21)."""
from django.core.management.base import BaseCommand, CommandError

from service.verify import verify_all


class Command(BaseCommand):
    help = "Verify the Finance ledger from its stored rows. Prints ids only, never amounts."

    def handle(self, *args, **options):
        results = verify_all()
        failed = {book: problems for book, problems in results.items() if problems}
        for book, problems in failed.items():
            for code, subject in problems:
                self.stderr.write(f"{book} {code} {subject}")
        if failed:
            raise CommandError(f"Ledger verification failed for {len(failed)} of {len(results)} books")
        self.stdout.write(f"Ledger verified: {len(results)} books")
