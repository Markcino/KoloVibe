"""Send a batch of Points privacy replies (erasure confirmations and export parts) to Identity over RabbitMQ.

E-09c (local retest, 21 December 2026): Points recorded its replies (service/privacy.py) but no process sent them, so
an approved deletion or access export waited on Points for ever. Its outbox holds only those two reply types
(service/events.record_reply); dispatch_one signs them for Identity's domain-v1 route. Prints a count only, never a body.
"""
from django.core.management.base import BaseCommand, CommandError

from ...events import dispatch_one


class Command(BaseCommand):
    help = "Dispatch a batch of Points privacy replies from the outbox to Identity (E-09)."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **options):
        limit = options["limit"]
        if not 1 <= limit <= 1000:
            raise CommandError("Use a batch limit from 1 to 1000")
        from ...celery_app import app

        sent = 0
        while sent < limit and dispatch_one(app):
            sent += 1
        self.stdout.write(f"Dispatched {sent} points privacy replies")
