"""Finance staff routes (issues 314 and 317; DEC-P2-30 P6 and P7): grants and period close, behind the closed `finance`
capability. All Finance rules live in the Finance service (services/finance/service/staff_api.py, authority.py and
periods.py); the Gateway authenticates, gates, bounds, attests and forwards.

For every operation the Gateway validates the session with Identity (live), requires an administrator whose session
passed MFA and whose email is verified, and binds the actor from the session, never from the request. A write needs an
Idempotency-Key. For a write that carries an X-Step-Up-Token, the Gateway consumes the proof at Identity with the
request's own access token, the Finance purpose, the resource the command names and the action digest of the exact
command it forwards (Finance's digest: SHA-256 of the canonical ASCII JSON {"operation": <purpose>, "command":
<data>}), and attests only what Identity verified, naming the account. A proof for another purpose, resource,
command, session or person is refused before anything is forwarded. A write without a proof is forwarded with none:
Finance then returns its stored answer for a retry with the same key and command, and refuses anything else with
403 step_up_required. Reads take no proof, and a client-sent token on a read is never trusted or forwarded.
"""
import hashlib
import json
from uuid import UUID

from django.views.decorators.cache import never_cache

from .accounts import _bearer, _client_origin, _invoke
from .admin_reads import principal
from .business import STEP_UP_HEADER, _data, _forward
from .responses import error_response as _error

SERVICE = "finance"
# operation -> (write, allowed query parameters). Finance re-checks every field and rule.
OPERATIONS = {
    "staff_grant_list": (False, ("include_revoked", "limit")),
    "staff_grant_change_list": (False, ("limit",)),
    "staff_grant_change_request": (True, ()),
    "staff_grant_change_decide": (True, ()),
    "staff_period_list": (False, ("book_id", "limit")),
    "staff_period_close_request": (True, ()),
    "staff_period_close_approve": (True, ()),
}
# Write operation -> (Identity step-up purpose, the command field that is the proof's resource).
STEP_UP = {
    "staff_grant_change_request": ("finance.grant_change_request", "account_id"),
    "staff_grant_change_decide": ("finance.grant_change_decision", "change_id"),
    "staff_period_close_request": ("finance.period_close_request", "period_id"),
    "staff_period_close_approve": ("finance.period_close_approval", "period_id"),
}


def action_digest(purpose, command):
    """Finance's action digest (services/finance/service/authority.py action_digest)."""
    canonical = json.dumps({"operation": purpose, "command": command}, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=True, allow_nan=False)
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def _canonical_uuid(value):
    if not isinstance(value, str):
        raise ValueError
    parsed = str(UUID(value))
    if parsed != value:
        raise ValueError
    return parsed


def _step_up(request, operation, data, actor_id):
    """None when no proof was sent; the attestation; or a JsonResponse refusal."""
    raw = request.headers.get(STEP_UP_HEADER)
    if raw is None:
        return None
    if not 32 <= len(raw) <= 128:
        return _error("Invalid request", 400)
    purpose, field = STEP_UP[operation]
    try:
        resource = _canonical_uuid(data.get(field))
        digest = action_digest(purpose, data)
    except (ValueError, TypeError):
        return _error("Invalid request", 400)
    token = _bearer(request)
    if token is None:
        return _error("Unauthorized", 401)
    result = _invoke("/internal/auth/step-up/consume", {
        "access_token": token, "step_up_token": raw, "purpose": purpose, "audience": SERVICE,
        "resource_id": resource, "action_digest": digest}, {200})
    if result.status_code != 200:
        if result.status_code in (401, 403):
            return _error("Step-up required", 403) if result.status_code == 403 else result
        return _error("Identity unavailable", 503)
    try:
        payload = json.loads(result.content)
        attestation = payload.pop("attestation", None) if isinstance(payload, dict) else None
        if payload != {"account_id": payload.get("account_id"), "purpose": purpose, "resource_id": resource,
                       "action_digest": digest}:
            raise ValueError
        account = str(UUID(payload["account_id"]))
        if attestation is not None and not _attestation_shape(attestation):
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        return _error("Identity unavailable", 503)
    if account != actor_id:  # the proof must belong to the person making this request
        return _error("Step-up required", 403)
    proof = {"account_id": account, "purpose": purpose, "resource_id": resource, "action_digest": digest}
    if attestation is not None:
        # SEC-02 (ADR-SEC-002): Identity's signature over what it verified, relayed unchanged. Finance verifies it with
        # Identity's public key; the Gateway cannot create or alter it.
        proof["attestation"] = attestation
    return proof


ATTESTATION = {"v", "key_id", "issued_at", "role", "mfa_verified", "signature"}


def _attestation_shape(value):
    """A bounded relay check only; Finance verifies the signature itself."""
    return (isinstance(value, dict) and set(value) == ATTESTATION and value["v"] == 1
            and type(value["mfa_verified"]) is bool
            and all(isinstance(value[name], str) and 0 < len(value[name]) <= 128
                    for name in ("key_id", "issued_at", "role", "signature")))


@never_cache
def finance_endpoint(request, operations, **ids):
    """`operations` maps an HTTP method to the Finance staff operation for this route."""
    operation = operations.get(request.method)
    if operation is None:
        response = _error("Method not allowed", 405)
        response["Allow"] = ", ".join(sorted(operations))
        return response
    write, query = OPERATIONS[operation]
    key = request.headers.get("Idempotency-Key")
    if key is not None and not 16 <= len(key) <= 128:
        return _error("Invalid request", 400)
    actor = principal(request, require_verified_email=True)  # authentication first: no credential, no detail
    if hasattr(actor, "status_code"):
        return actor
    if actor[1] != "administrator":
        return _error("Forbidden", 403)
    if write and key is None:
        return _error("Idempotency-Key required", 400)
    try:
        data = _data(request, query, {name: str(value) for name, value in ids.items()})
    except (ValueError, TypeError, UnicodeError):
        return _error("Invalid request", 400)
    proof = _step_up(request, operation, data, actor[0]) if write else None
    if proof is not None and hasattr(proof, "status_code"):
        return proof
    return _forward(operation, actor[0], actor[1], mfa=True, verified=True, key=key, data=data,
                    origin=_client_origin(request), step_up=proof, service=SERVICE)
