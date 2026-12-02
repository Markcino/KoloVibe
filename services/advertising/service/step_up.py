"""Step-up for sensitive actions (Decision G; DOC-205 x-operation-policy.step_up).

Identity owns the one step-up mechanism. The Gateway consumes the person's single-use proof at Identity and
attests the verified purpose, resource and action digest in the signed envelope. This module checks that the
attestation names exactly this operation, this resource and this command; anything else is refused, so a proof
for one advertiser, member or command cannot authorize another.

The purpose is the DOC-205 operationId. The action digest is the SHA-256 of the canonical JSON of
{"operation": <operationId>, "command": <the forwarded data, path ids included>}; any version precondition the
contract requires is part of the command, and the handler checks it against current state.

Until Identity issues Advertising proofs, the Gateway attests none, and every step-up operation fails closed here.
"""
import hashlib
import json

from .errors import ApiError


def action_digest(operation_id, command):
    canonical = json.dumps({"operation": operation_id, "command": command}, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def require(ctx, operation_id, resource_id, command):
    expected = {"purpose": operation_id, "resource_id": None if resource_id is None else str(resource_id),
                "action_digest": action_digest(operation_id, command)}
    if ctx.step_up != expected:
        raise ApiError(403, "Step-up authentication is required", "step_up_required")
