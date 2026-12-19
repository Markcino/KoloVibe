"""Send a batch of committed payment facts from the Finance outbox to Events over RabbitMQ (issue 383).

Prints a count only, never a fact body. A fact that fails its integrity check stops the batch and is reported by id.
"""
from django.core.management.base import BaseCommand, CommandError

from ... import fact_publisher


class Command(BaseCommand):
    help = "Dispatch a batch of payment and refund facts from the Finance outbox to Events."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **options):
        limit = options["limit"]
        if not 1 <= limit <= 1000:
            raise CommandError("Use a batch limit from 1 to 1000")
        from ...broker import build_app

        try:
            sent = fact_publisher.dispatch(build_app(), limit)
        except fact_publisher.UnpublishableFact as error:
            raise CommandError(str(error)) from None
        self.stdout.write(f"Dispatched {sent} payment and refund facts")
