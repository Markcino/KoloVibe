"""Compute sandbox invoice lines (DEC-P2-30 P3). Facts only: nothing is charged, published or posted to Finance."""
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError

from service import billing
from service.errors import ApiError


class Command(BaseCommand):
    help = "Count newly billable valid impressions into sandbox invoice lines (no money moves)"

    def handle(self, *args, **options):
        try:
            lines = billing.compute_lines()
        except ApiError:
            raise CommandError("Advertising pricing policy is not configured") from None
        except DatabaseError:
            raise CommandError("Advertising database unavailable") from None
        self.stdout.write(f"Sandbox invoice lines computed: {len(lines)}")
