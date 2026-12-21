import sys

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from ...events import DOMAIN_TYPES, PRIVACY_REPLIES, QUALIFIED_VIEW, dispatch_batch, release_parked


class Command(BaseCommand):
    help = "Dispatch a batch from the Engagement outbox to RabbitMQ."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)
        # D-08: an operator action once the cause of a parked event is fixed (for example the signing key mounted).
        parser.add_argument("--release-parked", action="store_true",
                            help="make parked events eligible again, then exit without dispatching")
        parser.add_argument("--event-type", choices=sorted(DOMAIN_TYPES + PRIVACY_REPLIES + (QUALIFIED_VIEW,)),
                            help="with --release-parked: only events of this type")

    def handle(self, *args, **options):
        if options["release_parked"]:
            released = release_parked(options["event_type"])
            self.stdout.write(f"Released {released} parked engagement events")
            return
        if options["event_type"]:
            raise CommandError("--event-type applies only to --release-parked")
        limit = options["limit"]
        if not 1 <= limit <= 1000:
            raise CommandError("Use a batch limit from 1 to 1000")
        from ...celery_app import app

        # Without local points only privacy replies (erasure confirmations and export parts, Decision C) are sent;
        # points events stay in the outbox.
        privacy_only = not settings.LOCAL_POINTS_ENABLED
        # FP-NT: notification facts for Identity are sent only where the `notifications` capability is on.
        notify = settings.ENVIRONMENT == "local" or "notifications" in getattr(settings, "STAGING_CAPABILITIES", ())
        sent, failed, parked = dispatch_batch(app, limit, privacy_only=privacy_only, notify=notify,
                                              log=lambda line: print(line, file=sys.stderr, flush=True))
        self.stdout.write(f"Dispatched {sent} engagement events" + (
            f"; {failed} could not be prepared ({parked} parked)" if failed else ""))
