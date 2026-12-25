"""Send a batch of Points privacy replies (erasure confirmations and export deliveries) to Identity over RabbitMQ.

The Points reply dispatcher (E-09c, local retest of 21 to 25 December 2026): the Points worker wrote its replies, but
the production stack ran no process that sent them, so no approved deletion or export could finish. It publishes only
the two signed domain-v1 reply types (service/events.dispatch_one with privacy_only), on the Points worker's broker
connection rules (service/celery_app.py: local, or deployed with the `points` capability). Prints a count only.
"""
from django.core.management.base import BaseCommand, CommandError

from ...events import dispatch_one


class Command(BaseCommand):
    help = "Dispatch a batch of Points privacy replies from the outbox to Identity (E-09c)."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **options):
        limit = options["limit"]
        if not 1 <= limit <= 1000:
            raise CommandError("Use a batch limit from 1 to 1000")
        from ...celery_app import app

        sent = 0
        while sent < limit and dispatch_one(app, privacy_only=True):
            sent += 1
        self.stdout.write(f"Dispatched {sent} points privacy replies")
