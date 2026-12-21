"""Send a batch of Advertising privacy replies (erasure confirmations and export deliveries) to Identity over RabbitMQ.

The outbox dispatcher of the erasure-only worker (owner decision of 21 December 2026, E-09). It publishes only the two
reply types (service/events.dispatch_one selects nothing else), on the same broker connection rules as the worker
(service/broker.py: local, or deployed with the `privacy_erasure` capability). Prints a count only, never a body.
"""
from django.core.management.base import BaseCommand, CommandError

from ...events import dispatch_one


class Command(BaseCommand):
    help = "Dispatch a batch of Advertising privacy replies from the outbox to Identity (E-09)."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **options):
        limit = options["limit"]
        if not 1 <= limit <= 1000:
            raise CommandError("Use a batch limit from 1 to 1000")
        from ...broker import build_app

        app = build_app("kolovibe.advertising", "kolovibe-advertising")
        sent = 0
        while sent < limit and dispatch_one(app):
            sent += 1
        self.stdout.write(f"Dispatched {sent} advertising privacy replies")
