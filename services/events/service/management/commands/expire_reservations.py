"""Expire every reservation whose hold has passed and return its inventory (DOC-205 reservation lifecycle).

Reads and new holds already expire lazily; this sweep keeps inventory honest for events nobody is browsing. It is
safe to run at any time and from several hosts: each hold is ended under the same locks a purchase takes.
"""
from django.core.management.base import BaseCommand

from service.ticketing import expire_due


class Command(BaseCommand):
    help = "Expire lapsed ticket reservations. Prints a count only."

    def handle(self, *args, **options):
        total = 0
        while True:
            ended = expire_due()
            total += ended
            if ended == 0:
                break
        self.stdout.write(f"Expired reservations: {total}")
