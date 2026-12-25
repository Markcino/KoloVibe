"""E-18 test helper: requests only queue Identity email, so a test runs the mail dispatcher before reading it."""
from django.conf import settings
from django.core import mail

from service import outbound_mail


def outbox():
    """Deliver every due queued email once (as the `identity`/`dispatch-mail` job would), then return the outbox."""
    if settings.EMAIL_HOST and settings.DEFAULT_FROM_EMAIL:
        outbound_mail.dispatch_due(1000)
    return mail.outbox
