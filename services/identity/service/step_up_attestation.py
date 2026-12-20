"""SEC-02 (ADR-SEC-002): Identity-signed step-up attestations for the services that act on a consumed proof.

When the Gateway consumes a step-up proof for an attested purpose, Identity signs what it verified, with Ed25519, and
the Gateway relays the signature unchanged. The consuming service verifies it with Identity's public key, so a forged
or altered attestation needs Identity's private key: the Gateway's outbound HMAC key alone is no longer enough.

Signed bytes: the canonical JSON (event_signing.canonical) of
    {"v": 1, "type": "identity.step_up_attestation", "key_id", "issued_at", "account_id", "purpose", "audience",
     "resource_id", "action_digest", "role", "mfa_verified"}
where every field except v and type is what Identity itself read from the consumed proof and the live session.
On the wire the consume answer gains "attestation": {"v", "key_id", "issued_at", "role", "mfa_verified",
"signature"}; the other answer fields are the existing step-up proof format, unchanged.

The key is a file supplied by deployment, never Git, and is not the event signing key (purpose separation,
ADR-SEC-001): `KOLOVIBE_STEP_UP_SIGNING_KEY_FILE` holds {"key_id", "private_key"} (base64 of the 32-byte Ed25519 seed),
the same format as the event signing key. Without it Identity signs nothing, and a service that requires attestations
then refuses every attested write (fail closed).
"""
import base64
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from .event_signing import KEY_ID, _b64decode, canonical

VERSION = 1
TYPE = "identity.step_up_attestation"
KEY_FILE = "KOLOVIBE_STEP_UP_SIGNING_KEY_FILE"
# Purposes whose consumer verifies Identity's signature today. Business, Events, Advertising and the replay purposes
# are follow-up work in ADR-SEC-002.
ATTESTED_PURPOSES = frozenset({"finance.grant_change_request", "finance.grant_change_decision",
                               "finance.period_close_request", "finance.period_close_approval"})


class AttestationUnavailable(RuntimeError):
    """The signing key is configured but cannot be used: answer 503 before consuming anything."""


def signing_key():
    """(key_id, private key), or None when no key is configured."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    path = os.environ.get(KEY_FILE)
    if not path:
        return None
    try:
        data = json.loads(Path(path).read_text())
        if (not isinstance(data, dict) or set(data) != {"key_id", "private_key"}
                or not isinstance(data["key_id"], str) or not KEY_ID.fullmatch(data["key_id"])):
            raise ValueError
        return data["key_id"], Ed25519PrivateKey.from_private_bytes(_b64decode(data["private_key"], 32))
    except (OSError, ValueError, TypeError, UnicodeError):
        raise AttestationUnavailable("Step-up signing key is invalid") from None


def signed_bytes(claims):
    return canonical({"v": VERSION, "type": TYPE, **claims})


def attest(key, *, account_id, purpose, audience, resource_id, action_digest, role, mfa_verified, now=None):
    key_id, private = key
    issued_at = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
    claims = {"key_id": key_id, "issued_at": issued_at, "account_id": account_id, "purpose": purpose,
              "audience": audience, "resource_id": resource_id, "action_digest": action_digest, "role": role,
              "mfa_verified": mfa_verified}
    signature = private.sign(signed_bytes(claims))
    return {"v": VERSION, "key_id": key_id, "issued_at": issued_at, "role": role, "mfa_verified": mfa_verified,
            "signature": base64.urlsafe_b64encode(signature).decode("ascii").rstrip("=")}
