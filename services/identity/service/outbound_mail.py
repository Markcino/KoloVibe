"""E-18: Identity's transactional email is queued in the request and delivered by a separate dispatcher.

Before this, registration, verification resends, password reset, the existing-address notice and moderator
invitations called SMTP inside the HTTP request. A slow mail server (5.3 s in the local retest of 25 December 2026)
outlasted the Gateway's 5-second upstream timeout, so the app reported "Identity unavailable" for an account that had
been created and an email that had been sent.

Now the request only calls `queue`, inside the same transaction as the code, notice or invitation row, so the email
exists exactly when that row commits. `dispatch_due` (the `dispatch_identity_mail` command, run by the
`identity`/`dispatch-mail` worker role) sends a bounded batch:

- Each row is locked with SKIP LOCKED while it is sent, so two dispatchers never send the same row.
- A transient failure (connection, timeout, 4xx reply) is retried with the shared bounded backoff of
  `delivery_policy` (at most MAX_DELIVERY_ATTEMPTS tries). A permanent refusal (5xx reply, refused recipient) fails at
  once. An email whose code has expired is never sent.
- Delivery is at least once: a crash after the mail server accepted the message, before the commit, sends it again.
- Nothing is logged but the kind, the error class and the attempt number: never an address, a subject or a body.

The body can hold a one-time code, so it is stored encrypted with a key derived (HKDF-SHA256, a purpose-specific info
string) from the service's own Django secret key, which every Identity process already holds. Rotating that key with
SECRET_KEY_FALLBACKS keeps queued rows readable; a row no key can read fails without being sent.
"""
import base64
import logging
import smtplib
from datetime import timedelta

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from .delivery_policy import MAX_DELIVERY_ATTEMPTS, backoff_delay
from .models import OutboundEmail

logger = logging.getLogger(__name__)
Kind, State = OutboundEmail.Kind, OutboundEmail.State
KEY_INFO = b"kolovibe.identity.outbound-mail.v1"
# A newer code of the same kind makes the older one unusable, so its queued email is withdrawn rather than sent.
SUPERSEDING_KINDS = frozenset({Kind.VERIFICATION, Kind.RESET_CODE})
FINISHED_FIELDS = ["state", "reason", "attempts", "next_attempt_at", "finished_at", "address", "encrypted_body"]


def _fernet(secret):
    raw = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=KEY_INFO).derive(secret.encode())
    return Fernet(base64.urlsafe_b64encode(raw))


def _cipher():
    keys = [settings.SECRET_KEY, *getattr(settings, "SECRET_KEY_FALLBACKS", ())]
    return MultiFernet([_fernet(key) for key in keys])


def queue(kind, address, subject, body, expires_at, account=None, now=None):
    """Queue one email inside the caller's transaction. Sends nothing and never contacts the mail server."""
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("An outbound email is queued only inside the transaction that creates its reason")
    now = now or timezone.now()
    if account is not None and kind in SUPERSEDING_KINDS:
        older = list(OutboundEmail.objects.select_for_update(skip_locked=True)
                     .filter(account=account, kind=kind, state=State.QUEUED).values_list("id", flat=True))
        # A row locked right now is being sent by the dispatcher; it is left to finish rather than waited for.
        OutboundEmail.objects.filter(pk__in=older, state=State.QUEUED).update(
            state=State.SUPERSEDED, reason="superseded", finished_at=now, address="", encrypted_body="")
    return OutboundEmail.objects.create(
        kind=kind, account=account, address=address, subject=subject,
        encrypted_body=_cipher().encrypt(body.encode()).decode(), next_attempt_at=now, expires_at=expires_at,
        created_at=now)


def withdraw(kind, address, now=None):
    """Withdraw queued emails of one kind to one address (a revoked invitation). A row being sent is left alone."""
    now = now or timezone.now()
    with transaction.atomic():
        queued = list(OutboundEmail.objects.select_for_update(skip_locked=True)
                      .filter(kind=kind, address=address, state=State.QUEUED).values_list("id", flat=True))
        return OutboundEmail.objects.filter(pk__in=queued, state=State.QUEUED).update(
            state=State.SUPERSEDED, reason="withdrawn", finished_at=now, address="", encrypted_body="")


def _close(item, state, now, reason=""):
    item.state, item.reason, item.finished_at, item.address, item.encrypted_body = state, reason, now, "", ""


def _permanent(error):
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        return True
    return isinstance(error, smtplib.SMTPResponseException) and 500 <= int(error.smtp_code) < 600


def _deliver(item, now):
    try:
        body = _cipher().decrypt(item.encrypted_body.encode()).decode()
    except (InvalidToken, UnicodeError):
        _close(item, State.FAILED, now, "unreadable")
        return
    try:
        accepted = send_mail(item.subject, body, settings.DEFAULT_FROM_EMAIL, [item.address], fail_silently=False)
        error = None if accepted else RuntimeError("not accepted")
    except (smtplib.SMTPException, OSError) as failure:
        error = failure
    if error is None:
        _close(item, State.SENT, now)
        return
    logger.warning("Identity email delivery failed kind=%s type=%s attempt=%d", item.kind, type(error).__name__,
                   item.attempts)
    if _permanent(error):
        _close(item, State.FAILED, now, "refused")
    elif item.attempts >= MAX_DELIVERY_ATTEMPTS:
        _close(item, State.FAILED, now, "provider_unavailable")
    else:
        item.reason = "provider_unavailable"
        item.next_attempt_at = now + timedelta(seconds=backoff_delay(item.attempts))


def dispatch_due(limit=100, now=None):
    """Send a bounded batch of due emails. Returns counts by resulting state (queued means a retry is scheduled)."""
    if not isinstance(limit, int) or not 1 <= limit <= 1000:
        raise ValueError("Invalid mail batch")
    if not settings.EMAIL_HOST or not settings.DEFAULT_FROM_EMAIL:
        raise RuntimeError("Identity email needs the configured sender")
    due_at = now or timezone.now()
    due = list(OutboundEmail.objects.filter(state=State.QUEUED, next_attempt_at__lte=due_at)
               .order_by("next_attempt_at", "id").values_list("id", flat=True)[:limit])
    counts = {}
    for ident in due:
        with transaction.atomic():
            item = (OutboundEmail.objects.select_for_update(skip_locked=True)
                    .filter(pk=ident, state=State.QUEUED, next_attempt_at__lte=due_at).first())
            if item is None:
                continue
            current = now or timezone.now()
            if item.expires_at <= current:
                _close(item, State.EXPIRED, current, "expired")
            else:
                item.attempts += 1
                _deliver(item, current)
            item.save(update_fields=FINISHED_FIELDS)
            counts[item.state] = counts.get(item.state, 0) + 1
    return counts


def erase(account):
    """Erasure: remove every email row of the account, queued or finished."""
    OutboundEmail.objects.filter(account=account).delete()
