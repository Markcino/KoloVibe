"""Signed domain-v1 messages for the RabbitMQ event routes (DEC-P2-21 item 4, catalogue `transport.security`).

One identical copy lives in every service that publishes or consumes events (scripts/test_event_signing.py keeps them
equal), like the service-identity and delivery-policy code.

Wire form. A signed message keeps the legacy positional arguments and adds a fourth, so queues, bindings, broker
grants and the dead-letter policy are unchanged:

    [event_id, event_type, payload, {"v": 1, "producer", "audience", "key_id", "issued_at", "signature"}]

The producer signs, with Ed25519, the canonical JSON of {v, id, type, producer, audience, key_id, issued_at,
body_digest}, where body_digest is the SHA-256 of the canonical payload. The signature therefore covers the event id,
its type, the payload, who sent it, which single service it is for and when. A consumer accepts it only when:

- the producer is one this consumer allows for that event type (the payload's own fields are never trusted for this);
- the audience is the consumer itself, so a message for one service cannot be replayed to another;
- the key id is in the consumer's trust file for that producer (two keys may overlap during a rotation);
- the signature verifies, and issued_at is not more than 5 minutes in the future.

Replay of the same event id is stopped by each consumer's inbox, in the same transaction as the effect.

Ed25519 rather than a shared HMAC key: one producer fans out to several consumers (Identity to five services), and
with a public key a consumer can verify but never forge a message from that producer.

Compatibility (bounded dual acceptance). `KOLOVIBE_EVENT_PUBLISH_MODE` is `legacy` (the default, unchanged behaviour)
or `signed`. A consumer always accepts a valid signed message, and accepts an unsigned (legacy) one only for the event
types listed in `KOLOVIBE_LEGACY_EVENT_TYPES`, by default the legacy types it handled before this change. Cut-over is
per route: switch the producer to `signed`, confirm delivery, then remove the type from the consumer's list (or set it
to `none`); the list's removal is recorded per route in the catalogue. Removing the default list from code is the last
step, once every route is cut over.

Keys are files supplied by deployment, never Git: `KOLOVIBE_EVENT_SIGNING_KEY_FILE` holds this producer's
{"key_id", "private_key"} (base64 of the 32-byte Ed25519 seed); `KOLOVIBE_EVENT_TRUST_FILE` holds
{producer: {key_id: public_key}} (base64 of the 32-byte public key). Local development may pass the same JSON in
`KOLOVIBE_EVENT_SIGNING_KEY` and `KOLOVIBE_EVENT_TRUST`.
"""
import base64
import hashlib
import json
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

VERSION = 1
PUBLISH_MODES = ("legacy", "signed")
MAX_CLOCK_SKEW = timedelta(minutes=5)
NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")
KEY_ID = re.compile(r"[A-Za-z0-9_.-]{1,64}")
EVENT_TYPE = re.compile(r"[a-z][a-z0-9_.]{0,99}")
SIGNATURE_FIELDS = {"v", "producer", "audience", "key_id", "issued_at", "signature"}


class UnverifiedEvent(ValueError):
    """Terminal: the message is not provably from an allowed producer for this consumer. Never retried."""


def _b64decode(value, length):
    if not isinstance(value, str):
        raise ValueError("Invalid key encoding")
    raw = base64.b64decode(value.encode("ascii") + b"=" * (-len(value) % 4), altchars=b"-_", validate=False)
    if len(raw) != length:
        raise ValueError("Invalid key length")
    return raw


def _json_source(file_variable, inline_variable):
    path = os.environ.get(file_variable)
    if path:
        return json.loads(Path(path).read_text())
    if os.environ.get("KOLOVIBE_ENV") == "local" and os.environ.get(inline_variable):
        return json.loads(os.environ[inline_variable])
    return None


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")


def body_digest(payload):
    return hashlib.sha256(canonical(payload)).hexdigest()


def _signed_bytes(event_id, event_type, payload, header):
    return canonical({"v": header["v"], "id": event_id, "type": event_type, "producer": header["producer"],
                      "audience": header["audience"], "key_id": header["key_id"], "issued_at": header["issued_at"],
                      "body_digest": body_digest(payload)})


def publish_mode():
    mode = os.environ.get("KOLOVIBE_EVENT_PUBLISH_MODE", "legacy")
    if mode not in PUBLISH_MODES:
        raise RuntimeError("KOLOVIBE_EVENT_PUBLISH_MODE must be legacy or signed")
    return mode


def _signing_key():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    data = _json_source("KOLOVIBE_EVENT_SIGNING_KEY_FILE", "KOLOVIBE_EVENT_SIGNING_KEY")
    if not isinstance(data, dict) or set(data) != {"key_id", "private_key"} or not isinstance(data["key_id"], str) \
            or not KEY_ID.fullmatch(data["key_id"]):
        raise RuntimeError("Event signing key is missing or invalid")
    return data["key_id"], Ed25519PrivateKey.from_private_bytes(_b64decode(data["private_key"], 32))


def _trusted(producer, key_id):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    data = _json_source("KOLOVIBE_EVENT_TRUST_FILE", "KOLOVIBE_EVENT_TRUST")
    if not isinstance(data, dict):
        raise UnverifiedEvent("No event trust configuration")
    keys = data.get(producer)
    if not isinstance(keys, dict) or key_id not in keys:
        raise UnverifiedEvent("Unknown producer key")
    try:
        return Ed25519PublicKey.from_public_bytes(_b64decode(keys[key_id], 32))
    except ValueError as error:
        raise UnverifiedEvent("Invalid trusted key") from error


def sign(event_id, event_type, payload, *, producer, audience, now=None):
    """The fourth wire argument for one message to one audience."""
    if not NAME.fullmatch(producer) or not NAME.fullmatch(audience) or not EVENT_TYPE.fullmatch(event_type):
        raise ValueError("Invalid producer, audience or event type")
    event_id = str(uuid.UUID(str(event_id)))
    key_id, key = _signing_key()
    header = {"v": VERSION, "producer": producer, "audience": audience, "key_id": key_id,
              "issued_at": (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()}
    signature = key.sign(_signed_bytes(event_id, event_type, payload, header))
    return {**header, "signature": base64.urlsafe_b64encode(signature).decode("ascii").rstrip("=")}


def wire_args(event_id, event_type, payload, *, producer, audience):
    """Positional task arguments for one outgoing message, legacy or signed per the publish mode."""
    args = [str(event_id), event_type, payload]
    if publish_mode() == "signed":
        args.append(sign(event_id, event_type, payload, producer=producer, audience=audience))
    return args


def legacy_types(default):
    value = os.environ.get("KOLOVIBE_LEGACY_EVENT_TYPES")
    if value is None:
        return frozenset(default)
    if value == "none":
        return frozenset()
    names = value.split(",")
    if any(not EVENT_TYPE.fullmatch(name) for name in names):
        raise RuntimeError("KOLOVIBE_LEGACY_EVENT_TYPES is invalid")
    return frozenset(names)


def verify(event_id, event_type, payload, signature, *, audience, producers, legacy_default=(), now=None):
    """Return the authenticated producer, or None for an unsigned message still accepted on its route; raise
    UnverifiedEvent otherwise. `producers` maps each event type this consumer handles to the producers allowed to send
    it; the key "*" covers any other type."""
    if not isinstance(event_type, str) or not EVENT_TYPE.fullmatch(event_type):
        raise UnverifiedEvent("Invalid event type")
    allowed = producers.get(event_type, producers.get("*", frozenset()))
    if signature is None:
        if event_type in legacy_types(legacy_default):
            return None
        raise UnverifiedEvent("Unsigned event refused on this route")
    if not isinstance(signature, dict) or set(signature) != SIGNATURE_FIELDS or signature["v"] != VERSION:
        raise UnverifiedEvent("Invalid signature envelope")
    producer, key_id = signature["producer"], signature["key_id"]
    if not isinstance(producer, str) or producer not in allowed:
        raise UnverifiedEvent("Producer not allowed for this event type")
    if signature["audience"] != audience:
        raise UnverifiedEvent("Event is for another service")
    if not isinstance(key_id, str) or not KEY_ID.fullmatch(key_id):
        raise UnverifiedEvent("Invalid key id")
    try:
        issued = datetime.fromisoformat(signature["issued_at"])
        if issued.tzinfo is None:
            raise ValueError
        event_id = str(uuid.UUID(str(event_id)))
        raw = base64.urlsafe_b64decode(signature["signature"] + "=" * (-len(signature["signature"]) % 4))
        message = _signed_bytes(event_id, event_type, payload, signature)
    except (TypeError, ValueError, AttributeError) as error:
        raise UnverifiedEvent("Malformed signature envelope") from error
    if issued > (now or datetime.now(timezone.utc)) + MAX_CLOCK_SKEW:
        raise UnverifiedEvent("Event issued in the future")
    from cryptography.exceptions import InvalidSignature

    try:
        _trusted(producer, key_id).verify(raw, message)
    except InvalidSignature as error:
        raise UnverifiedEvent("Invalid event signature") from error
    return producer
