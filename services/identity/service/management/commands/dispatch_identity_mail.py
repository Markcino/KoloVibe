from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError

from service import outbound_mail


class Command(BaseCommand):
    help = ("Send a bounded batch of queued Identity emails (verification and reset codes, registration notices, "
            "moderator invitations) with bounded retries (E-18). Prints counts only.")

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **options):
        if not 1 <= options["limit"] <= 1000:
            raise CommandError("Use a batch limit from 1 to 1000")
        try:
            counts = outbound_mail.dispatch_due(options["limit"])
        except RuntimeError as error:
            raise CommandError(str(error)) from None
        except DatabaseError:
            raise CommandError("Identity database unavailable") from None
        summary = " ".join(f"{state}={count}" for state, count in sorted(counts.items())) or "none due"
        self.stdout.write(f"Identity mail batch: {summary}")
