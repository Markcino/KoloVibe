"""Finance authority: the eight Finance grants as data, held by named administrators (DEC-P2-30 P6; DR-FIN-05,
DR-FIN-06, DR-FIN-07, DR-FIN-41; FIN control model sections 1, 2 and 5).

Authority is a Finance-owned grant, never an Identity role. Every staff action presents a StaffProof: the actor, their
role, their MFA state and the Identity step-up attestation the Gateway relays in its signed envelope (Decision G; the
same shape as the Finance event-replay route, service/producer_replay.py). A proof must be an administrator's, with
MFA, and its step-up must name this exact purpose, resource and command digest, so a proof for one change cannot
authorize another.

A grant change takes two administrators: one requests it and a different one decides it. Neither may be the grant's
subject, and the decision is bound to the request's content digest. Exclusive grants (control model 1.3) are refused
when requested, again when approved, and again at every action (`holds`). An account that is a Finance payee (an
allocation line or a ticket organizer) can hold no grant (control model 1.5). Grants exist only for the sandbox
book environment (DR-FIN-07): no live grant can be created and a sandbox grant never authorizes a live book.

Every request, decision and staff read writes a FinanceAuthorityAudit row in the same transaction. Nothing here
moves money, approves a payout or reads another service's tables.

HTTP path (issues 314 and 317): service/staff_api.py is the one internal endpoint for these functions. Only the
Gateway may call it, behind its closed `finance` capability; the Gateway consumes the person's Identity step-up proof
(`finance.grant_change_request` / `finance.grant_change_decision`, issued and accepted for one action digest only)
and attests it in its signed envelope, and every rule below is still checked here.
"""
import hashlib
import json
from dataclasses import dataclass
from uuid import UUID

from django.db import connection, transaction

from . import policy
from .models import (FinanceAuthorityAudit, FinanceGrant, FinanceGrantChange, FinanceGrantDecision,
                     FinanceGrantRevocation, AllocationLine, Payment)

ADMINISTRATOR = "administrator"
SANDBOX = "sandbox"
REQUEST_PURPOSE = "finance.grant_change_request"
DECISION_PURPOSE = "finance.grant_change_decision"
REASON_MAX = 64

# Control model 1.3, as approved by DEC-P2-30 P6. Each pair may not be held by one account at the same time.
_EXCLUSIVE = {("fin_preparer", "fin_approver"), ("fin_preparer", "fin_releaser"), ("fin_approver", "fin_releaser"),
              ("fin_policy_author", "fin_policy_approver"), ("fin_reconciler", "fin_approver"),
              ("fin_reconciler", "fin_releaser")}
_EXCLUSIVE |= {("fin_auditor", other) for other in policy.AUTHORITY_GRANTS if other != "fin_auditor"}
EXCLUSIVE = frozenset(frozenset(pair) for pair in _EXCLUSIVE)


class AuthorityRefused(PermissionError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class StaffProof:
    """What the Gateway attests for one staff request: never supplied by the client."""
    actor_id: UUID
    role: str
    mfa_verified: bool
    step_up: dict | None = None


def action_digest(purpose, command):
    canonical = json.dumps({"operation": purpose, "command": command}, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=True, allow_nan=False)
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def require_administrator(proof):
    """A named administrator account with MFA. Shared or anonymous actors are never Finance staff."""
    if (not isinstance(proof, StaffProof) or not isinstance(proof.actor_id, UUID) or proof.role != ADMINISTRATOR
            or proof.mfa_verified is not True):
        raise AuthorityRefused("administrator_mfa_required")


def require_step_up(proof, purpose, resource_id, command):
    """The step-up attestation names exactly this account, purpose, resource and command (Decision G)."""
    require_administrator(proof)
    expected = {"account_id": str(proof.actor_id), "purpose": purpose,
                "resource_id": None if resource_id is None else str(resource_id),
                "action_digest": action_digest(purpose, command)}
    if not isinstance(proof.step_up, dict) or proof.step_up != expected:
        raise AuthorityRefused("step_up_required")


def _active(account_id, environment=SANDBOX):
    return set(FinanceGrant.objects.filter(account_id=account_id, environment=environment,
                                           revocation__isnull=True).values_list("grant", flat=True))


def _conflicts(grant, held):
    return sorted(other for other in held if frozenset((grant, other)) in EXCLUSIVE)


def holds(account_id, grant, environment=SANDBOX):
    """True only if the account holds `grant` now and no grant exclusive with it (re-checked at every action)."""
    held = _active(account_id, environment)
    return grant in held and not _conflicts(grant, held)


def require_grant(proof, grant, purpose, resource_id, command, environment=SANDBOX):
    """An MFA administrator under step-up who holds `grant` in this book environment, with no conflicting grant."""
    policy.authority_rules()
    require_step_up(proof, purpose, resource_id, command)
    if environment != SANDBOX or not holds(proof.actor_id, grant, environment):
        raise AuthorityRefused("grant_required")


def _is_payee(account_id):
    """Finance's own record of payees: creator allocation lines and ticket organizers (control model 1.5)."""
    return (AllocationLine.objects.filter(account_id=account_id).exists()
            or Payment.objects.filter(organizer_id=account_id).exists())


def _lock(account_id):
    """Serialize grant changes for one account. SQLite (tests) serializes every write transaction already."""
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", [f"finance-grant:{account_id}"])


def _audit(kind, actor_id, subject_type, subject_id=None, account_id=None, digest=""):
    FinanceAuthorityAudit.objects.create(kind=kind, actor_id=actor_id, subject_type=subject_type,
                                         subject_id=subject_id, account_id=account_id, detail_digest=digest)


def _check_effect(action, account_id, grant, environment):
    held = _active(account_id, environment)
    if action == FinanceGrantChange.Action.GRANT:
        if grant in held:
            raise AuthorityRefused("grant_exists")
        if _conflicts(grant, held):
            raise AuthorityRefused("exclusive_grant_conflict")
        if _is_payee(account_id):
            raise AuthorityRefused("payee_conflict")
    elif grant not in held:
        raise AuthorityRefused("grant_not_held")


def _pending(account_id, grant, environment):
    return FinanceGrantChange.objects.filter(account_id=account_id, grant=grant, environment=environment,
                                             decision__isnull=True).exists()


def request_change(proof, *, action, account_id, grant, reason_code, environment=SANDBOX):
    """The first administrator's request to grant or revoke one Finance grant. It changes nothing on its own."""
    rules = policy.authority_rules()
    try:
        account_id = UUID(str(account_id))
    except ValueError:
        raise AuthorityRefused("invalid_request") from None
    if (action not in FinanceGrantChange.Action.values or grant not in rules["grants"]
            or not isinstance(reason_code, str) or not 1 <= len(reason_code) <= REASON_MAX):
        raise AuthorityRefused("invalid_request")
    if environment != SANDBOX:
        raise AuthorityRefused("book_environment_refused")  # DR-FIN-07: no live grant exists
    command = {"action": action, "account_id": str(account_id), "grant": grant, "environment": environment,
               "reason_code": reason_code}
    require_step_up(proof, REQUEST_PURPOSE, account_id, command)
    if proof.actor_id == account_id:
        raise AuthorityRefused("self_grant")
    digest = action_digest(REQUEST_PURPOSE, command)
    with transaction.atomic():
        _lock(account_id)
        if _pending(account_id, grant, environment):
            raise AuthorityRefused("change_pending")
        _check_effect(action, account_id, grant, environment)
        change = FinanceGrantChange.objects.create(action=action, account_id=account_id, grant=grant,
                                                   environment=environment, reason_code=reason_code,
                                                   requested_by=proof.actor_id, request_digest=digest)
        _audit("grant_change_requested", proof.actor_id, "grant_change", change.id, account_id, digest)
    return change


def decide_change(proof, change_id, *, outcome, request_digest):
    """The second administrator's decision. Approval re-checks every rule and then grants or revokes, once."""
    policy.authority_rules()
    try:
        change_id = UUID(str(change_id))
    except ValueError:
        raise AuthorityRefused("invalid_request") from None
    if outcome not in FinanceGrantDecision.Outcome.values or not isinstance(request_digest, str):
        raise AuthorityRefused("invalid_request")
    command = {"change_id": str(change_id), "outcome": outcome, "request_digest": request_digest}
    require_step_up(proof, DECISION_PURPOSE, change_id, command)
    with transaction.atomic():
        change = FinanceGrantChange.objects.filter(pk=change_id).first()
        if change is None:
            raise AuthorityRefused("change_unknown")
        _lock(change.account_id)
        if FinanceGrantDecision.objects.filter(change=change).exists():
            raise AuthorityRefused("change_decided")
        if change.request_digest != request_digest:
            raise AuthorityRefused("request_changed")  # an approval is bound to the exact content it approves
        if proof.actor_id == change.requested_by:
            raise AuthorityRefused("second_administrator_required")
        if proof.actor_id == change.account_id:
            raise AuthorityRefused("self_grant")
        if outcome == FinanceGrantDecision.Outcome.APPROVED:
            _check_effect(change.action, change.account_id, change.grant, change.environment)
        FinanceGrantDecision.objects.create(change=change, outcome=outcome, requested_by=change.requested_by,
                                            account_id=change.account_id, decided_by=proof.actor_id)
        if outcome == FinanceGrantDecision.Outcome.APPROVED:
            if change.action == FinanceGrantChange.Action.GRANT:
                FinanceGrant.objects.create(account_id=change.account_id, grant=change.grant,
                                            environment=change.environment, change=change)
            else:
                held = FinanceGrant.objects.get(account_id=change.account_id, grant=change.grant,
                                                environment=change.environment, revocation__isnull=True)
                FinanceGrantRevocation.objects.create(grant=held, change=change)
        _audit(f"grant_change_{outcome}", proof.actor_id, "grant_change", change.id, change.account_id,
               change.request_digest)
    return change


def grant_view(grant):
    return {"id": str(grant.id), "account_id": str(grant.account_id), "grant": grant.grant,
            "environment": grant.environment, "granted_at": grant.granted_at.isoformat(),
            "revoked_at": None if not hasattr(grant, "revocation") else grant.revocation.revoked_at.isoformat()}


def change_view(change):
    decision = getattr(change, "decision", None)  # a missing reverse one-to-one is an AttributeError
    return {"id": str(change.id), "action": change.action, "account_id": str(change.account_id), "grant": change.grant,
            "environment": change.environment, "reason_code": change.reason_code,
            "requested_by": str(change.requested_by), "requested_at": change.requested_at.isoformat(),
            "request_digest": change.request_digest,
            "state": "pending" if decision is None else decision.outcome,
            "decided_by": None if decision is None else str(decision.decided_by),
            "decided_at": None if decision is None else decision.decided_at.isoformat()}


def list_pending_changes(proof, *, limit=100):
    """Staff read of the grant changes waiting for a second administrator's decision, oldest first, so that
    administrator sees the exact content and request digest a decision is bound to. Audited; confers nothing."""
    policy.authority_rules()
    require_administrator(proof)
    if type(limit) is not int or not 1 <= limit <= 100:
        raise AuthorityRefused("invalid_request")
    query = FinanceGrantChange.objects.filter(decision__isnull=True).order_by("requested_at", "id")
    with transaction.atomic():
        rows = [change_view(change) for change in query[:limit]]
        _audit("grant_change_list_read", proof.actor_id, "grant_change")
    return rows


def list_grants(proof, *, include_revoked=False, limit=100):
    """Staff read of grants for grant management: an MFA administrator, audited (DOC-205 p2_get_admin_finance_grants).
    A read confers no authority to change anything."""
    policy.authority_rules()
    require_administrator(proof)
    if type(limit) is not int or not 1 <= limit <= 100:
        raise AuthorityRefused("invalid_request")
    query = FinanceGrant.objects.select_related("revocation").order_by("granted_at", "id")
    if not include_revoked:
        query = query.filter(revocation__isnull=True)
    with transaction.atomic():
        rows = [grant_view(grant) for grant in query[:limit]]
        _audit("grant_list_read", proof.actor_id, "grant")
    return rows

