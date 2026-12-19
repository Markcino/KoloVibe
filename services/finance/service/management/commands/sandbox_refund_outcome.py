"""The sandbox refund simulator: settle or fail one created refund (issue 319 slice B).

There is no real provider. This command is the only way a refund reaches an outcome, and it can only touch sandbox
refunds. It prints ids and states only, never amounts.
"""
from uuid import UUID

from django.core.management.base import BaseCommand, CommandError

from service import policy, refunds
from service.models import Refund


class Command(BaseCommand):
    help = "Sandbox only: settle a created refund, or fail it with a failure class."

    def add_arguments(self, parser):
        parser.add_argument("refund_id", type=UUID)
        parser.add_argument("outcome", choices=("settled", "failed"))
        parser.add_argument("--failure-class", default="sandbox_declined")

    def handle(self, *args, refund_id, outcome, failure_class, **options):
        try:
            refund = refunds.settle(refund_id, outcome, failure_class=failure_class)
        except Refund.DoesNotExist:
            raise CommandError("No such refund") from None
        except ValueError as error:  # ledger refusals and a malformed failure class
            raise CommandError(getattr(error, "code", "invalid_outcome")) from None
        except policy.PolicyUnavailable as error:
            raise CommandError(f"policy_unavailable {error}") from None
        self.stdout.write(f"{refund.id} {refund.state} version {refund.version}")
