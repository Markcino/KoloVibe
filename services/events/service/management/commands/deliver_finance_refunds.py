"""Deliver approved refund requests to Finance (issue 319 slice B). Prints counts only, never a body or an amount."""
from django.core.management.base import BaseCommand, CommandError

from service.finance_refunds import deliver_due


class Command(BaseCommand):
    help = "Send approved refund requests to Finance; Finance alone computes and settles the money."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=50)

    def handle(self, *args, limit, **options):
        if not 1 <= limit <= 500:
            raise CommandError("Use a batch limit from 1 to 500")
        accepted, refused = deliver_due(limit)
        self.stdout.write(f"Refund requests accepted by Finance: {accepted}; not accepted: {refused}")
