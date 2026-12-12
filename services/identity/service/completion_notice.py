"""#310 / FP-PV-04: the deletion-completion notice.

When an erasure completes, Identity may tell the person once, by email, that their account has been deleted. The
wording is owner-approved copy (GD-12), so nothing here contains it. It comes from a configured copy file
(`KOLOVIBE_DELETION_COMPLETION_COPY_FILE`) that names the decision approving it. With no valid copy file, or with
`completion_notice_delivery_enabled` off in the lifecycle policy, no notice is queued or sent.

The notice is queued in the completing transaction, before de-identification, holding the address it will be sent
to. That copy of the address is the only one left after the erasure, and it is cleared the moment the notice is
sent, fails for good, or is withheld because the approved copy changed or delivery was switched off.
"""
from dataclasses import dataclass
from datetime import timedelta
import json
import logging
import os
from pathlib import Path
import re

from django.db import transaction
from django.utils import timezone

from . import privacy_lifecycle_policy
from .delivery_policy import MAX_DELIVERY_ATTEMPTS, backoff_delay
from .models import ErasureCompletionNotice
from .security_audit import record

logger = logging.getLogger(__name__)
COPY_ENV = "KOLOVIBE_DELETION_COMPLETION_COPY_FILE"
COPY_FIELDS = frozenset({"copy_id", "version", "decision", "subject", "body"})
_ID = re.compile(r"[A-Za-z0-9._-]{1,64}\Z")
_PLACEHOLDER = re.compile(r"\{\{|\}\}|\{[A-Za-z_]+\}|%\(|%s")
State = ErasureCompletionNotice.State


class InvalidCopy(ValueError):
    """The configured completion copy is malformed."""


@dataclass(frozen=True)
class Copy:
    copy_id: str
    version: int
    decision: str
    subject: str
    body: str


def parse_copy(text):
    """A complete copy record: no field defaults, no placeholders, plain text within fixed bounds."""
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        raise InvalidCopy("not valid JSON") from None
    if not isinstance(value, dict) or set(value) != COPY_FIELDS:
        raise InvalidCopy("copy fields do not match the required schema")
    if not isinstance(value["copy_id"], str) or not _ID.fullmatch(value["copy_id"]):
        raise InvalidCopy("copy_id is invalid")
    if type(value["version"]) is not int or value["version"] < 1:
        raise InvalidCopy("version must be a positive integer")
    if not isinstance(value["decision"], str) or not _ID.fullmatch(value["decision"]):
        raise InvalidCopy("decision must name the approving owner decision")
    for field, limit in (("subject", 120), ("body", 4000)):
        text = value[field]
        if not isinstance(text, str) or not text.strip() or len(text) > limit:
            raise InvalidCopy(f"{field} must be non-empty text of at most {limit} characters")
        if _PLACEHOLDER.search(text):
            raise InvalidCopy(f"{field} must not contain placeholders")
    if "\n" in value["subject"] or "\r" in value["subject"]:
        raise InvalidCopy("subject must be one line")
    return Copy(**value)


def approved_copy():
    path = os.environ.get(COPY_ENV, "")
    if not path:
        return None
    try:
        return parse_copy(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, InvalidCopy) as error:
        reason = error.args[0] if isinstance(error, InvalidCopy) else type(error).__name__
        logger.error("Deletion-completion copy refused (%s); no completion notice is sent", reason)
        return None


def enabled_copy(policy=None):
    """The approved copy when delivery is allowed now, else None. Never raises."""
    copy = approved_copy()
    if copy is None:
        return None
    try:
        privacy_lifecycle_policy.require_completion_notice_delivery(policy, copy_configured=True)
    except (privacy_lifecycle_policy.PolicyRefused, privacy_lifecycle_policy.InvalidPolicy):
        return None
    return copy


def queue(item, account, policy=None):
    """Within the completing transaction, before de-identification. Idempotent per request."""
    copy = enabled_copy(policy)
    if copy is None or account.email_verified_at is None or not account.email:
        return None
    notice, created = ErasureCompletionNotice.objects.get_or_create(
        request=item, defaults={"address": account.email, "copy_id": copy.copy_id, "copy_version": copy.version,
                                "next_attempt_at": timezone.now()})
    if created:
        record("account.privacy_completion_notice_queued", item.account_id)
    return notice


def _close(notice, state, now, reason=""):
    notice.state, notice.reason, notice.finished_at, notice.address = state, reason, now, ""


def dispatch_due(providers, limit=100, now=None):
    """Send a bounded batch of due notices. Returns counts by resulting state."""
    counts = {}
    if getattr(providers.email, "name", "null") == "null":
        return counts  # a notice sent once must not be marked sent by the null provider; it stays queued
    due_at = now or timezone.now()
    due = list(ErasureCompletionNotice.objects.filter(state=State.QUEUED, next_attempt_at__lte=due_at)
               .order_by("next_attempt_at", "id").values_list("id", flat=True)[:limit])
    for ident in due:
        with transaction.atomic():
            notice = (ErasureCompletionNotice.objects.select_for_update(skip_locked=True)
                      .filter(pk=ident, state=State.QUEUED, next_attempt_at__lte=due_at).first())
            if notice is None:
                continue
            current = now or timezone.now()
            copy = enabled_copy()
            notice.attempts += 1
            if copy is None:
                _close(notice, State.WITHHELD, current, "delivery_disabled")
            elif (copy.copy_id, copy.version) != (notice.copy_id, notice.copy_version):
                _close(notice, State.WITHHELD, current, "copy_changed")
            else:
                outcome = providers.email.send_message(notice.address, copy.subject, copy.body)
                if outcome == "ok":
                    _close(notice, State.SENT, current)
                elif notice.attempts >= MAX_DELIVERY_ATTEMPTS:
                    _close(notice, State.FAILED, current, "provider_unavailable")
                else:
                    notice.reason = "provider_unavailable"
                    notice.next_attempt_at = current + timedelta(seconds=backoff_delay(notice.attempts))
            notice.save(update_fields=["state", "reason", "attempts", "next_attempt_at", "finished_at", "address"])
            if notice.state != State.QUEUED:
                record(f"account.privacy_completion_notice_{notice.state}", notice.request.account_id)
            counts[notice.state] = counts.get(notice.state, 0) + 1
    return counts
