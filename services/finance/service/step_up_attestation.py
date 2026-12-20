"""SEC-02 (ADR-SEC-002): verify Identity's signature on the step-up attestation the Gateway relays.

Identity signs what it verified when the proof was consumed (services/identity/service/step_up_attestation.py): the
account, purpose, audience, resource, action digest, the session's live role and MFA state, and when. Finance
recomputes the signed bytes from the envelope fields it is about to act on, with its own name as the audience, and
verifies them with Identity's public key. A Gateway that holds only its outbound HMAC key cannot forge or alter it.

Trust is a file supplied by deployment, never Git, in the event trust format: `KOLOVIBE_STEP_UP_TRUST_FILE` holds
{"identity": {key_id: public_key}} (base64 of the 32-byte Ed25519 public key); two keys may overlap during a rotation.

An attestation is required whenever the trust file is configured and in every deployed profile (settings
FINANCE_STEP_UP_ATTESTATION_REQUIRED); with neither, in local development only, a proof without one keeps the existing
Gateway-attested behaviour. A present attestation is always verified, never ignored.
"""
import base64
import binascii
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from django.conf import settings

from .event_signing import _b64decode, canonical

VERSION = 1
TYPE = "identity.step_up_attestation"
AUDIENCE = "finance"
TRUST_FILE = "KOLOVIBE_STEP_UP_TRUST_FILE"
FIELDS = {"v", "key_id", "issued_at", "role", "mfa_verified", "signature"}
# Engineering security defaults, not policy: Identity's proof lifetime (step_up.PROOF_SECONDS) bounds the age, and a
# small allowance covers clock skew between hosts.
MAX_AGE = timedelta(seconds=300)
MAX_SKEW = timedelta(seconds=60)


class Unattested(ValueError):
    """The step-up is not provably Identity's: refuse as step_up_required."""


def required():
    return bool(getattr(settings, "FINANCE_STEP_UP_ATTESTATION_REQUIRED", True))


def _public_key(key_id):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    path = os.environ.get(TRUST_FILE)
    if not path:
        raise Unattested("No step-up trust configuration")
    try:
        keys = json.loads(Path(path).read_text()).get("identity")
        if not isinstance(keys, dict) or not isinstance(keys.get(key_id), str):
            raise Unattested("Unknown Identity key")
        return Ed25519PublicKey.from_public_bytes(_b64decode(keys[key_id], 32))
    except (OSError, ValueError, TypeError, AttributeError, UnicodeError) as error:
        if isinstance(error, Unattested):
            raise
        raise Unattested("Invalid step-up trust configuration") from None


def verify(attestation, step_up, *, role, mfa_verified, now=None):
    """Raise Unattested unless Identity signed exactly this step-up for Finance, for this role and MFA state."""
    from cryptography.exceptions import InvalidSignature

    if attestation is None:
        if required():
            raise Unattested("Identity attestation required")
        return
    if (not isinstance(attestation, dict) or set(attestation) != FIELDS or attestation["v"] != VERSION
            or not all(isinstance(attestation[name], str) for name in ("key_id", "issued_at", "role", "signature"))
            or type(attestation["mfa_verified"]) is not bool):
        raise Unattested("Malformed attestation")
    if attestation["role"] != role or attestation["mfa_verified"] is not True or mfa_verified is not True:
        raise Unattested("Attested role or MFA state differs")
    try:
        issued = datetime.fromisoformat(attestation["issued_at"])
        if issued.tzinfo is None:
            raise ValueError
    except ValueError:
        raise Unattested("Invalid attestation time") from None
    now = now or datetime.now(timezone.utc)
    if not now - MAX_AGE <= issued <= now + MAX_SKEW:
        raise Unattested("Attestation expired")
    claims = {"v": VERSION, "type": TYPE, "key_id": attestation["key_id"], "issued_at": attestation["issued_at"],
              "account_id": step_up["account_id"], "purpose": step_up["purpose"], "audience": AUDIENCE,
              "resource_id": step_up["resource_id"], "action_digest": step_up["action_digest"],
              "role": attestation["role"], "mfa_verified": attestation["mfa_verified"]}
    try:
        signature = base64.urlsafe_b64decode(attestation["signature"] + "=" * (-len(attestation["signature"]) % 4))
        _public_key(attestation["key_id"]).verify(signature, canonical(claims))
    except (InvalidSignature, ValueError, binascii.Error):
        raise Unattested("Invalid attestation signature") from None
