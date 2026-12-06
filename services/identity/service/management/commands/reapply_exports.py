import uuid

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ...access_export import reapply
from ...models import PrivacyRequest
from ...security_audit import record


class Command(BaseCommand):
    help = "Re-ask missing access-export participants to assemble current owner-authorized data"

    def add_arguments(self, parser):
        target = parser.add_mutually_exclusive_group(required=True)
        target.add_argument("--request", help="one privacy request id")
        target.add_argument("--all", action="store_true", help="every processing access export")

    def handle(self, *args, **options):
        rows = PrivacyRequest.objects.filter(
            kind=PrivacyRequest.Kind.ACCESS,
            status=PrivacyRequest.Status.PROCESSING,
        ).order_by("created_at", "id")
        if options["request"]:
            try:
                rows = rows.filter(pk=uuid.UUID(options["request"]))
            except ValueError:
                raise CommandError("Use a privacy request id") from None
        requests = sent = 0
        for item_id in rows.values_list("pk", flat=True).iterator():
            with transaction.atomic():
                item = PrivacyRequest.objects.select_for_update().get(pk=item_id)
                count = reapply(item)
                if count:
                    record("account.privacy_export_reapplied", item.account_id)
                    requests, sent = requests + 1, sent + count
        self.stdout.write(
            f"Re-applied {requests} access exports ({sent} service requests); "
            "run the Identity dispatcher next"
        )
