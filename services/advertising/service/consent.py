"""Server-side advertising consent gate (DEC-P2-27 O5; DR-AD-07, DR-AD-40 option A).

Consent is opt-in per purpose and off by default: `ads_delivery` before any sponsored item is chosen, and
`ads_measurement` before an impression or click report is accepted. A person without the purpose sees no sponsored
item, and withdrawal takes effect on the next request because the state is read for every request, never cached.

Identity is the consent authority (GD-06; DOC-205 `x-governance.consent-authority`). `READER` asks Identity's
purpose-limited read (`POST /internal/consents/advertising`) over the signed, TLS-verified internal client: one
account, one advertising purpose, and only `granted` and the wording revision come back. Nothing in a request, an
environment variable or the policy file can stand in for it, and the client's own claim of consent is never evidence.

A reader is a callable `(account_id, purpose) -> {"granted": bool, "version": int | None}`. Any other answer, and any
error it raises (Identity unreachable, no peer configured, a refused or malformed answer), counts as not granted
(fail closed): DR-AD-07, no ad decision and no measurement report without a positive answer from Identity.
"""
import json

from .internal_client import signed_internal_request

PURPOSES = ("ads_delivery", "ads_measurement")
DELIVERY, MEASUREMENT = PURPOSES

IDENTITY_PATH = "/internal/consents/advertising"
MAX_ANSWER = 1024


def identity_reader(account_id, purpose):
    """Identity's answer for one account and purpose, checked exactly; raises on anything unexpected."""
    payload = json.dumps({"account_id": str(account_id), "purpose": purpose}, separators=(",", ":")).encode()
    with signed_internal_request("identity", IDENTITY_PATH, method="POST", payload=payload) as response:
        status = response.status
        raw = response.read(MAX_ANSWER + 1)
    if status != 200 or len(raw) > MAX_ANSWER:
        raise ValueError("Unexpected consent answer")
    answer = json.loads(raw)
    if (not isinstance(answer, dict) or set(answer) != {"account_id", "purpose", "granted", "version"}
            or answer["account_id"] != str(account_id) or answer["purpose"] != purpose
            or type(answer["granted"]) is not bool
            or not (answer["version"] is None or (type(answer["version"]) is int and answer["version"] >= 1))):
        raise ValueError("Unexpected consent answer")
    return {"granted": answer["granted"], "version": answer["version"]}


# The Identity purpose-consent reader (see the module docstring).
READER = identity_reader


def granted(account_id, purpose, version=None):
    """True only when the consent authority says this account granted this purpose (at `version`, when given)."""
    if purpose not in PURPOSES:
        raise ValueError("Unknown consent purpose")
    reader = READER
    if reader is None:
        return False
    try:
        state = reader(account_id, purpose)
    except Exception:  # noqa: BLE001 - an unavailable or failing authority is "not granted", never an error leak
        return False
    if not isinstance(state, dict) or state.get("granted") is not True:
        return False
    if version is not None and state.get("version") != version:
        return False  # the person saw an older wording: ask again rather than infer consent
    return True
