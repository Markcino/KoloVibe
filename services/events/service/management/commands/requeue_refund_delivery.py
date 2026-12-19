"""Audit BE-06: an operator makes a stopped refund delivery due again, after fixing why Finance refused it.

Prints the refund id and the outcome only, never a body, an amount or a person. Audited (events.refund_delivery_requeued).
"""
from uuid import UUID

from django.core.management.base import BaseCommand, CommandError

from service.finance_refunds import requeue


class Command(BaseCommand):
    help = "Requeue one approved refund whose delivery to Finance stopped after repeated refusals."

    def add_arguments(self, parser):
        parser.add_argument("refund_id")

    def handle(self, *args, refund_id, **options):
        try:
            refund_id = str(UUID(refund_id))
        except ValueError:
            raise CommandError("Give the refund id as a UUID") from None
        if not requeue(refund_id):
            raise CommandError(f"Refund {refund_id} is not an approved refund with a stopped delivery")
        self.stdout.write(f"Refund {refund_id} is due for delivery to Finance again")
