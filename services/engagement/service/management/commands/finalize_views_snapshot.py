from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from ...views_snapshots import SnapshotRefused, finalize


class Command(BaseCommand):
    help = "Finalize one ended calendar month (UTC) of qualified views per creator for Finance (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument("--period", required=True, help="YYYY-MM, a month that has ended")

    def handle(self, *args, **options):
        if not settings.LOCAL_POINTS_ENABLED:
            raise CommandError("Qualified views are recorded only where local points are enabled")
        try:
            snapshot, created = finalize(options["period"])
        except SnapshotRefused as refusal:
            raise CommandError(f"Snapshot refused: {refusal.code}") from None
        state = "finalized" if created else "already finalized"
        self.stdout.write(f"{snapshot.period} {state}: snapshot {snapshot.snapshot_id}, {snapshot.row_count} creators")
