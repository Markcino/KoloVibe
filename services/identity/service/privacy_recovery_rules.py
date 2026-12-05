"""Pure eligibility and transition planning for owner privacy-request recovery.

The caller must authenticate the owner and load the request/account state under the appropriate transaction and
locks. This module only compares supplied state and returns a plan; it performs no database writes, session changes,
audit writes, notification delivery, or erasure dispatch.

The plan changes only the request to the existing withdrawn state. It does not establish that the account was disabled
by this request or that current account restrictions permit reactivation; it is not an account-reactivation plan or
an end-to-end recovery implementation.
"""
from dataclasses import dataclass
from uuid import UUID

from . import privacy_lifecycle_policy
from .models import PrivacyRequest


@dataclass(frozen=True)
class RecoveryDecision:
    allowed: bool
    reason: str = ""
    request_status: str | None = None
    decline_code: str | None = None


def _account_uuid(value):
    try:
        return UUID(str(value))
    except (TypeError, ValueError, AttributeError):
        return None


def plan_owner_recovery(*, authenticated_account_id, request_account_id, request_kind, request_status,
                        decline_code, request_id, deactivation_request_id, request_created_at,
                        lifecycle_policy_id, lifecycle_started_at,
                        now, policy=None):
    """Return a deterministic withdrawal-state eligibility plan without applying it.

    Only an authenticated owner may withdraw a deletion request still awaiting review. A request already withdrawn,
    approved/processing, completed, or otherwise closed is refused. Processing is intentionally excluded because the
    existing schema means erasure jobs may already have started. This result never authorizes account reactivation.
    The caller must not expose internal denial reasons and must audit attempts when wired to an endpoint.
    """
    authenticated_owner = _account_uuid(authenticated_account_id)
    request_owner = _account_uuid(request_account_id)
    if authenticated_owner is None or request_owner is None or authenticated_owner != request_owner:
        return RecoveryDecision(False, reason="owner_mismatch")

    if request_kind != PrivacyRequest.Kind.DELETION:
        return RecoveryDecision(False, reason="not_a_deletion_request")

    if (request_status == PrivacyRequest.Status.DECLINED
            and decline_code == PrivacyRequest.Decline.WITHDRAWN):
        return RecoveryDecision(False, reason="recovery_replayed")

    if request_status not in (PrivacyRequest.Status.RECEIVED, PrivacyRequest.Status.IN_REVIEW):
        return RecoveryDecision(False, reason="request_not_recoverable")
    if lifecycle_started_at is None or not lifecycle_policy_id:
        return RecoveryDecision(False, reason="lifecycle_not_started")
    if (_account_uuid(request_id) is None
            or _account_uuid(deactivation_request_id) != _account_uuid(request_id)):
        return RecoveryDecision(False, reason="deactivation_provenance_mismatch")

    try:
        effective_policy = privacy_lifecycle_policy.require_lifecycle(policy)
        if lifecycle_policy_id != effective_policy.policy_id:
            return RecoveryDecision(False, reason="policy_revision_mismatch")
        privacy_lifecycle_policy.require_recovery(request_created_at, now, policy)
    except privacy_lifecycle_policy.InvalidRecoveryTime:
        return RecoveryDecision(False, reason="invalid_request_time")
    except (privacy_lifecycle_policy.PolicyRefused, privacy_lifecycle_policy.InvalidPolicy):
        return RecoveryDecision(False, reason="policy_refused")

    return RecoveryDecision(
        True,
        request_status=PrivacyRequest.Status.DECLINED,
        decline_code=PrivacyRequest.Decline.WITHDRAWN,
    )
