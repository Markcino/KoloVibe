"""The sandbox payment simulator: settle one created payment as succeeded or failed (E5b; DEC-P2-24).

There is no real provider. This command is the only way a payment settles, and it can only touch sandbox payments
(the database allows no other provider). It prints ids and states only, never amounts.
"""
from uuid import UUID

from django.core.management.base import BaseCommand, CommandError

from service import payments, policy
from service.models import Payment


class Command(BaseCommand):
    help = "Sandbox only: settle a created payment as succeeded or failed."

    def add_arguments(self, parser):
        parser.add_argument("payment_id", type=UUID)
        parser.add_argument("outcome", choices=("succeeded", "failed"))
        parser.add_argument("--reason-code", default="sandbox_declined")

    def handle(self, *args, payment_id, outcome, reason_code, **options):
        try:
            payment = payments.settle(payment_id, outcome, reason_code=reason_code)
        except Payment.DoesNotExist:
            raise CommandError("No such payment") from None
        except ValueError as error:  # ledger refusals and a malformed reason code
            raise CommandError(getattr(error, "code", "invalid_outcome")) from None
        except policy.PolicyUnavailable as error:
            raise CommandError(f"policy_unavailable {error}") from None
        self.stdout.write(f"{payment.id} {payment.state} version {payment.version}")
