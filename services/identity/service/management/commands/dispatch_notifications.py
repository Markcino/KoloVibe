from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError

from service import completion_notice, notification_providers, notifications


class Command(BaseCommand):
    help = "Hand a bounded batch of due notification deliveries to the configured providers (FP-NT NT-R-012)"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)
        parser.add_argument("--purge", action="store_true", help="Also remove inbox items past the inbox window")

    def handle(self, *args, **options):
        if not 1 <= options["limit"] <= 1000:
            raise CommandError("Notification batch must be between 1 and 1000")
        try:
            providers = notification_providers.configured()
            counts = notifications.dispatch_due(providers, options["limit"])
            for state, count in completion_notice.dispatch_due(providers, options["limit"]).items():
                counts[f"completion_{state}"] = counts.get(f"completion_{state}", 0) + count
            removed = notifications.purge_expired() if options["purge"] else 0
        except DatabaseError:
            raise CommandError("Notification database unavailable") from None
        summary = " ".join(f"{state}={count}" for state, count in sorted(counts.items())) or "none due"
        self.stdout.write(f"Notification batch: {summary}; purged={removed}")
