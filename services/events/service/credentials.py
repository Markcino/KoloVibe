"""Signed QR ticket credentials (EV-R-071, EV-R-072; DR-EV-40 recommendation, E6).

A credential is opaque, versioned text that names only identifiers, never a person:

    kvt1.<ticket id>.<event id>.<credential version>.<key id>.<HMAC-SHA256>

The MAC covers the version tag, ticket, event, credential version and key id under a server-held key. Only this
service verifies it, online, and the server always re-checks the ticket row afterwards (DR-EV-40: the credential is a
lookup token, never authority on its own); offline check-in is not built (EV-R-077, DR-EV-42). Raising a ticket's
`credential_version` invalidates every earlier credential for it.

Keys follow the repository's signing-key handling (event_signing.py, internal_client.py): a file supplied by
deployment, never Git, with a key id so that an old and a new key overlap during a rotation. DEC-P2-27 O3 (DR-EV-44)
decided the lifecycle: the owner generates the keys offline, they are Docker Swarm secrets, they rotate on the
policy's period (`ticket_key_rotation_days`), and a retired key keeps verifying until the policy's number of days
(`ticket_retired_key_verifies_days_after_last_signed_event`) after the end of the last event it signed. The file is

    {"active_key_id": id, "keys": {id: {"secret": base64 of >= 32 random bytes, "activated_at": ISO time,
                                        "retired_at": ISO time (every key but the active one)}}}

Only the active key signs, and only inside its rotation period: once the period has passed, no new credential is
shown until the next key is active (503, fail closed), while credentials already shown keep verifying. A retired key
never signs, and verifies only inside its window, measured from TicketCredentialKeyUse. Without a valid key file or
the lifecycle values a credential can be neither shown nor checked, and both answer 503 (fail closed).
"""
import base64
import binascii
import hashlib
import hmac
import re
from datetime import datetime
from uuid import UUID

from django.conf import settings
from django.utils import timezone

from . import policy
from .errors import ApiError
from .models import TicketCredentialKeyUse

VERSION_TAG = "kvt1"
KEY_ID = re.compile(r"[A-Za-z0-9_-]{1,32}")
FORM = re.compile(r"kvt1\.([0-9a-f]{32})\.([0-9a-f]{32})\.([1-9][0-9]{0,8})\.([A-Za-z0-9_-]{1,32})\.([A-Za-z0-9_-]{43})")
MAX_LENGTH = 256  # every well-formed credential is far shorter; DOC-205 allows 4096
MIN_KEY_BYTES = 32
KEY_FIELDS = {"secret", "activated_at", "retired_at"}


def unavailable():
    return ApiError(503, "Ticket credentials are not configured", "credential_unavailable")


def _decode(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 256:
        raise ValueError
    padded = value + "=" * (-len(value) % 4)
    try:
        return base64.b64decode(padded.replace("-", "+").replace("_", "/"), validate=True)
    except (binascii.Error, ValueError):
        raise ValueError from None


class Key:
    def __init__(self, secret, activated_at, retired_at):
        self.secret, self.activated_at, self.retired_at = secret, activated_at, retired_at


def _instant(value):
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError
    return parsed


def _key(entry):
    if not isinstance(entry, dict) or not {"secret", "activated_at"} <= set(entry) <= KEY_FIELDS:
        raise ValueError
    secret = _decode(entry["secret"])
    if len(secret) < MIN_KEY_BYTES:
        raise ValueError
    activated_at = _instant(entry["activated_at"])
    retired_at = _instant(entry["retired_at"]) if "retired_at" in entry else None
    if retired_at is not None and retired_at < activated_at:
        raise ValueError
    return Key(secret, activated_at, retired_at)


def _keys(now):
    """(active key id, {key id: Key}) from the deployment key file, or 503.

    Exactly one key is active: it is activated, not retired. Every other key names when it was retired."""
    raw = getattr(settings, "EVENTS_TICKET_CREDENTIAL_KEYS", None)
    if not isinstance(raw, dict) or set(raw) != {"active_key_id", "keys"} or not isinstance(raw["keys"], dict):
        raise unavailable()
    if not 1 <= len(raw["keys"]) <= 4:
        raise unavailable()
    keys = {}
    for key_id, entry in raw["keys"].items():
        if not isinstance(key_id, str) or not KEY_ID.fullmatch(key_id):
            raise unavailable()
        try:
            keys[key_id] = _key(entry)
        except (ValueError, TypeError):
            raise unavailable() from None
    active = keys.get(raw["active_key_id"])
    if active is None or active.retired_at is not None or active.activated_at > now:
        raise unavailable()
    if any(key.retired_at is None or key.retired_at > now for key_id, key in keys.items()
           if key_id != raw["active_key_id"]):
        raise unavailable()
    return raw["active_key_id"], keys


def _mac(key, ticket_hex, event_hex, credential_version, key_id):
    message = "\n".join((VERSION_TAG, ticket_hex, event_hex, str(credential_version), key_id)).encode()
    digest = hmac.new(key, message, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def _record_use(key_id, ends_at, now):
    """Remember that `key_id` signed for an event ending at `ends_at` (the latest such end is kept)."""
    use, created = TicketCredentialKeyUse.objects.select_for_update().get_or_create(
        key_id=key_id, defaults={"first_signed_at": now, "last_signed_at": now, "last_event_ends_at": ends_at})
    if not created:
        use.last_signed_at = max(use.last_signed_at, now)
        use.last_event_ends_at = max(use.last_event_ends_at, ends_at)
        use.save(update_fields=["last_signed_at", "last_event_ends_at"])


def issue(ticket, ends_at, *, now=None):
    """The credential for a ticket's current credential version, signed with the active key; call inside atomic().

    `ends_at` is the end of the ticket's event (approved schedule): the key's verification window after retirement
    is measured from the latest such end it signed for. 503 once the active key is past its rotation period."""
    now = now or timezone.now()
    rotation, _ = policy.ticket_key_lifecycle()
    key_id, keys = _keys(now)
    if now >= keys[key_id].activated_at + rotation:
        raise unavailable()  # rotation overdue: the next key must be activated before anything is signed again
    _record_use(key_id, ends_at, now)
    ticket_hex, event_hex = ticket.id.hex, UUID(str(ticket.event_id)).hex
    mac = _mac(keys[key_id].secret, ticket_hex, event_hex, ticket.credential_version, key_id)
    return ".".join((VERSION_TAG, ticket_hex, event_hex, str(ticket.credential_version), key_id, mac))


def _verifies(key_id, key, now, retired_window):
    if key.retired_at is None:
        return True  # the active key
    use = TicketCredentialKeyUse.objects.filter(key_id=key_id).first()
    return use is not None and now <= use.last_event_ends_at + retired_window


def read(text, *, now=None):
    """(ticket id, event id, credential version) for an authentic credential, else None. 503 without keys.

    Anything malformed, signed with an unknown key, with a wrong MAC, or with a retired key past its window is None:
    the caller treats it as `invalid`."""
    now = now or timezone.now()
    _, retired_window = policy.ticket_key_lifecycle()
    _, keys = _keys(now)
    if not isinstance(text, str) or len(text) > MAX_LENGTH:
        return None
    match = FORM.fullmatch(text)
    if match is None:
        return None
    ticket_hex, event_hex, credential_version, key_id, mac = match.groups()
    key = keys.get(key_id)
    if key is None:
        return None
    if not hmac.compare_digest(_mac(key.secret, ticket_hex, event_hex, int(credential_version), key_id), mac):
        return None
    if not _verifies(key_id, key, now, retired_window):
        return None
    return UUID(ticket_hex), UUID(event_hex), int(credential_version)
