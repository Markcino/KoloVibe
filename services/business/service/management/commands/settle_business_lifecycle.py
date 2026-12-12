"""DEC-P2-27 O9: complete ownership transfers whose cancellation window ended, lapse unanswered offers, and report
(with --purge-inquiries, delete) the inquiries of businesses closed longer than the retention window."""
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError

from service import lifecycle


class Command(BaseCommand):
    help = "Settle due ownership transfers and purge inquiries of long-closed businesses"

    def add_arguments(self, parser):
        parser.add_argument("--purge-inquiries", action="store_true",
                            help="delete due inquiries instead of only listing the businesses they belong to")

    def handle(self, *args, **options):
        try:
            counts = lifecycle.settle_due()
            purged = lifecycle.purge_closed_inquiries(apply=options["purge_inquiries"])
        except DatabaseError:
            raise CommandError("Business database unavailable") from None
        summary = " ".join(f"{state}={count}" for state, count in sorted(counts.items())) or "none due"
        verb = "purged" if options["purge_inquiries"] else "due_for_purge"
        self.stdout.write(f"Transfers: {summary}; inquiries {verb}={len(purged)}")
