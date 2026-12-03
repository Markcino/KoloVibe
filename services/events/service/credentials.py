"""Signed QR ticket credentials (EV-R-071, EV-R-072; DR-EV-40 recommendation, E6).

A credential is opaque, versioned text that names only identifiers, never a person:

    kvt1.<ticket id>.<event id>.<credential version>.<key id>.<HMAC-SHA256>

The MAC covers the version tag, ticket, event, credential version and key id under a server-held key. Only this
service verifies it, online, and the server always re-checks the ticket row afterwards (DR-EV-40: the credential is a
lookup token, never authority on its own); offline check-in is not built (EV-R-077, DR-EV-42). Raising a ticket's
`credential_version` invalidates every earlier credential for it.

Keys follow the repository's signing-key handling (event_signing.py, internal_client.py): a file supplied by
deployment, never Git, with a key id so that an old and a new key overlap during a rotation. Which keys exist, how
they are generated, stored and rotated is an operations decision that is not recorded yet, so nothing is defaulted:
without a valid key file a credential can be neither shown nor checked, and both answer 503 (fail closed).
"""
import base64
import binascii
import hashlib
import hmac
import re
from uuid import UUID

from django.conf import settings

from .errors import ApiError

VERSION_TAG = "kvt1"
KEY_ID = re.compile(r"[A-Za-z0-9_-]{1,32}")
FORM = re.compile(r"kvt1\.([0-9a-f]{32})\.([0-9a-f]{32})\.([1-9][0-9]{0,8})\.([A-Za-z0-9_-]{1,32})\.([A-Za-z0-9_-]{43})")
MAX_LENGTH = 256  # every well-formed credential is far shorter; DOC-205 allows 4096
MIN_KEY_BYTES = 32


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


def _keys():
    """(active key id, {key id: key bytes}) from the deployment key file, or 503."""
    raw = getattr(settings, "EVENTS_TICKET_CREDENTIAL_KEYS", None)
    if not isinstance(raw, dict) or set(raw) != {"active_key_id", "keys"} or not isinstance(raw["keys"], dict):
        raise unavailable()
    if not 1 <= len(raw["keys"]) <= 4:
        raise unavailable()
    keys = {}
    for key_id, encoded in raw["keys"].items():
        if not isinstance(key_id, str) or not KEY_ID.fullmatch(key_id):
            raise unavailable()
        try:
            key = _decode(encoded)
        except ValueError:
            raise unavailable() from None
        if len(key) < MIN_KEY_BYTES:
            raise unavailable()
        keys[key_id] = key
    if raw["active_key_id"] not in keys:
        raise unavailable()
    return raw["active_key_id"], keys


def _mac(key, ticket_hex, event_hex, credential_version, key_id):
    message = "\n".join((VERSION_TAG, ticket_hex, event_hex, str(credential_version), key_id)).encode()
    digest = hmac.new(key, message, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def issue(ticket):
    """The credential for a ticket's current credential version, signed with the active key."""
    key_id, keys = _keys()
    ticket_hex, event_hex = ticket.id.hex, UUID(str(ticket.event_id)).hex
    mac = _mac(keys[key_id], ticket_hex, event_hex, ticket.credential_version, key_id)
    return ".".join((VERSION_TAG, ticket_hex, event_hex, str(ticket.credential_version), key_id, mac))


def read(text):
    """(ticket id, event id, credential version) for an authentic credential, else None. 503 without keys.

    Anything malformed, signed with an unknown key or with a wrong MAC is None: the caller treats it as `invalid`."""
    _, keys = _keys()
    if not isinstance(text, str) or len(text) > MAX_LENGTH:
        return None
    match = FORM.fullmatch(text)
    if match is None:
        return None
    ticket_hex, event_hex, credential_version, key_id, mac = match.groups()
    key = keys.get(key_id)
    if key is None:
        return None
    if not hmac.compare_digest(_mac(key, ticket_hex, event_hex, int(credential_version), key_id), mac):
        return None
    return UUID(ticket_hex), UUID(event_hex), int(credential_version)
