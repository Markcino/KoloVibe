"""Decision G: the one step-up mechanism for sensitive actions anywhere on the platform.

A signed-in person re-enters their password to obtain a proof for one named purpose. The proof is a random token
whose digest is stored with the account, the login session, the purpose, the audience (the one service that may
accept it) and, where the purpose requires it, the resource it was obtained for. It lasts PROOF_SECONDS and can be
consumed once.

Only the Gateway may call Identity. It consumes a proof on behalf of the service a request is routed to, using the
same access token as the request, and attests the verified purpose and resource to that service. A proof therefore
cannot be used by another session, another account, another purpose, another service or another resource, and a
replay is refused. A mismatch does not consume the proof, so a mistaken attempt cannot be used to burn someone
else's proof (an attacker would need the token, the session and the bindings).

Issuance shares the account-wide reauthentication budget, so a password guess costs the same here as anywhere.
Services do not implement their own reauthentication: they declare a purpose here and require the attestation.
"""
import re
import secrets
import uuid
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .accounts import _body, _digest, _error, _locked_account, _reauthenticate_password, _session_for_access
from .models import LoginSession, StepUpProof
from . import step_up_attestation
from .security_audit import record

PROOF_SECONDS = 300
AUDIENCES = ("identity", "business", "finance", "events", "advertising", "creators", "content", "moderation",
             "engagement")

# purpose -> (audience, whether a resource id is required). One line per sensitive action; nothing else is accepted.
PURPOSES = {
    "business.member_remove": ("business", True),
    "business.contact_change": ("business", True),
    "business.close": ("business", True),
    "business.ownership_transfer": ("business", True),
    # FP-NT NT-R-014: an administrator changing a notification template, or enabling a channel. Identity consumes
    # these itself (consume_for_session); no other service may accept them.
    "identity.notification_template": ("identity", False),
    "identity.notification_channel": ("identity", False),
    # Administrator-only, producer-owned replay. Unlike the pre-existing Events purposes below, replay issuance
    # requires the exact action digest at issuance as well as at consumption.
    "engagement.event_replay": ("engagement", True),
    "finance.event_replay": ("finance", True),
}
# Finance staff actions (DEC-P2-30 P6 and P7; issues 314 and 317): the purposes services/finance/service/authority.py
# and periods.py require. Each names its one resource (the grant's subject account, the grant change, or the period)
# and, like replay, is bound to its exact action: the action digest is required at issuance as well as at
# consumption, and only a proof issued for that digest is accepted. The digest is Finance's: the lowercase hex
# SHA-256 of the canonical JSON {"operation": <purpose>, "command": <Finance command>} (sorted keys, separators ","
# and ":", ASCII escaped).
FINANCE_STAFF_PURPOSES = frozenset({"finance.grant_change_request", "finance.grant_change_decision",
                                    "finance.period_close_request", "finance.period_close_approval"})
PURPOSES.update({purpose: ("finance", True) for purpose in FINANCE_STAFF_PURPOSES})
# Events (DOC-205 x-operation-policy.step_up): the purpose is the operationId, the audience is Events, and the proof is
# also bound to the action. ACTION_BOUND purposes carry an action digest: the lowercase hex SHA-256 of the canonical
# JSON {"operation": <operationId>, "command": <forwarded command, path ids included>} (sorted keys, separators
# "," and ":"). A digest supplied at issuance binds the proof to that one action; the Gateway supplies the digest of
# the command it forwards when it consumes the proof, and a mismatch refuses it without consuming it.
EVENTS_PURPOSES = {
    "p2_patch_organizers_id_members_member": True, "p2_delete_organizers_id_members_member": True,
    "p2_post_organizers_id_close": True, "p2_post_organizers_id_events_event_cancel": True,
    "p2_post_admin_refunds_id_claim": True, "p2_post_admin_refunds_id_decision": True,
    "p2_post_admin_tickets_id_revoke": True,  # issue 320: staff ticket revocation
    "p2_post_admin_disputes_id_decision": True,  # issue 319 slice B / audit BE-05: staff dispute decision
    "p2_post_admin_organizers_id_restrict": True, "p2_post_admin_organizers_id_suspend": True,
    "p2_post_admin_organizers_id_restore": True, "p2_post_admin_events_id_suspend": True,
    "p2_post_admin_events_id_restore": True, "p2_post_admin_events_id_cancel": True,
    "p2_get_admin_event_grants": False, "p2_post_admin_event_grants": False,
    "p2_delete_admin_event_grants_id": True,
}
PURPOSES.update({purpose: ("events", needs_resource) for purpose, needs_resource in EVENTS_PURPOSES.items()})
# Advertising (audit BE-04; DOC-205 x-operation-policy.step_up): the same rules as Events, with the Advertising
# audience. The purpose is the DOC-205 operationId and the resource is the one services/advertising/service requires:
# the advertiser for membership, closure and advertiser enforcement, the campaign for budget, rate and campaign
# enforcement, the grant for a revocation, and none for the grant list and grant creation. The digest is the
# Advertising action digest (services/advertising/service/step_up.py), the same canonical form as Events.
ADVERTISING_PURPOSES = {
    "p2_patch_advertisers_id_members_member": True, "p2_delete_advertisers_id_members_member": True,
    "p2_post_advertisers_id_close": True,
    "p2_post_admin_advertisers_id_suspend": True, "p2_post_admin_advertisers_id_restore": True,
    "p2_post_admin_campaigns_id_suspend": True, "p2_post_admin_campaigns_id_restore": True,
    "p2_post_advertisers_id_campaigns_campaign_budget": True, "p2_post_admin_campaigns_id_rate": True,
    "p2_get_admin_ad_grants": False, "p2_post_admin_ad_grants": False, "p2_delete_admin_ad_grants_id": True,
}
PURPOSES.update({purpose: ("advertising", needs_resource)
                 for purpose, needs_resource in ADVERTISING_PURPOSES.items()})
ACTION_BOUND = frozenset(EVENTS_PURPOSES) | frozenset(ADVERTISING_PURPOSES)
REPLAY_PURPOSES = frozenset({"engagement.event_replay", "finance.event_replay"})
# Purposes whose proof is issued for one action digest and accepted for that digest only.
EXACT_ACTION = REPLAY_PURPOSES | FINANCE_STAFF_PURPOSES

_PURPOSE = re.compile(r"[a-z]+\.[a-z_]{1,48}|p2_[a-z0-9_]{1,60}")
_DIGEST = re.compile(r"[0-9a-f]{64}")


def _proof_digest(raw):
    return _digest("step-up:" + raw)


def _digest_or_none(value, purpose):
    """Replay and Finance staff purposes require an action digest at issuance; existing Events purposes retain their
    optional semantics."""
    if value is None:
        if purpose in EXACT_ACTION:
            raise ValueError
        return None
    if purpose not in ACTION_BOUND | EXACT_ACTION or not isinstance(value, str) or not _DIGEST.fullmatch(value):
        raise ValueError
    return value


def _uuid_or_none(value, required):
    if value is None:
        if required:
            raise ValueError
        return None
    if not required or not isinstance(value, str):
        raise ValueError
    return uuid.UUID(value)


@require_POST
def issue(request):
    try:
        data = _body(request, {"access_token", "current_password", "purpose", "resource_id", "action_digest"})
        token, password, purpose = data["access_token"], data["current_password"], data["purpose"]
        if (not isinstance(token, str) or not isinstance(password, str) or not 1 <= len(password) <= 128
                or not isinstance(purpose, str) or purpose not in PURPOSES):
            raise ValueError
        audience, needs_resource = PURPOSES[purpose]
        resource = _uuid_or_none(data.get("resource_id"), needs_resource)
        action = _digest_or_none(data.get("action_digest"), purpose)
    except (KeyError, ValueError, TypeError, UnicodeError, AttributeError):
        return _error("Step-up failed")
    with transaction.atomic():
        session = _session_for_access(token)
        account = _locked_account(session) if session is not None else None
        if account is None:
            return _error("Invalid session", 401)
        error = _reauthenticate_password(account, password)
        if error is not None:
            return error
        raw = secrets.token_urlsafe(48)
        expires_at = timezone.now() + timedelta(seconds=PROOF_SECONDS)
        StepUpProof.objects.create(digest=_proof_digest(raw), account=account, session=session, purpose=purpose,
                                   audience=audience, resource_id=resource, action_digest=action or "",
                                   expires_at=expires_at)
        record("account.step_up_issued", account.id)
    return JsonResponse({"step_up_token": raw, "purpose": purpose, "expires_at": expires_at.isoformat()})


def _consume(session, raw, purpose, audience, resource, action):
    """Within a transaction: mark one matching proof used. A proof issued for one action matches only that action."""
    now = timezone.now()
    proofs = StepUpProof.objects.filter(
        digest=_proof_digest(raw), account_id=session.account_id, session=session, purpose=purpose,
        audience=audience, resource_id=resource, used_at__isnull=True, expires_at__gt=now)
    if purpose in EXACT_ACTION:
        proofs = proofs.filter(action_digest=action)
    elif purpose in ACTION_BOUND:
        proofs = proofs.filter(Q(action_digest="") | Q(action_digest=action))
    return proofs.update(used_at=now) == 1


def consume_for_session(session, raw, purpose, resource):
    """Identity's own sensitive actions: consume a proof addressed to Identity within the caller's transaction."""
    if (not isinstance(raw, str) or not 32 <= len(raw) <= 128 or purpose not in PURPOSES
            or PURPOSES[purpose][0] != "identity"):
        return False
    used = _consume(session, raw, purpose, "identity", resource, None)
    record("account.step_up_consumed" if used else "account.step_up_rejected", session.account_id)
    return used


@require_POST
def consume(request):
    try:
        data = _body(request, {"access_token", "step_up_token", "purpose", "audience", "resource_id", "action_digest"})
        token, raw, purpose, audience = data["access_token"], data["step_up_token"], data["purpose"], data["audience"]
        if (not isinstance(token, str) or not isinstance(raw, str) or not 32 <= len(raw) <= 128
                or not isinstance(purpose, str) or not _PURPOSE.fullmatch(purpose)
                or purpose not in PURPOSES or audience != PURPOSES[purpose][0] or audience == "identity"):
            raise ValueError
        resource = _uuid_or_none(data.get("resource_id"), PURPOSES[purpose][1])
        action = _digest_or_none(data.get("action_digest"), purpose)
        if purpose in ACTION_BOUND | EXACT_ACTION and action is None:
            raise ValueError  # the Gateway always attests the action it forwards for an action-bound purpose
    except (KeyError, ValueError, TypeError, UnicodeError, AttributeError):
        return _error("Step-up required", 403)
    key = None
    if purpose in step_up_attestation.ATTESTED_PURPOSES:  # SEC-02: load the key before anything is consumed
        try:
            key = step_up_attestation.signing_key()
        except step_up_attestation.AttestationUnavailable:
            return _error("Step-up unavailable", 503)
    with transaction.atomic():
        session = _session_for_access(token)
        if session is None or not LoginSession.objects.select_for_update().filter(
                pk=session.pk, revoked_at__isnull=True, expires_at__gt=timezone.now()).exists():
            return _error("Invalid session", 401)
        if not _consume(session, raw, purpose, audience, resource, action):
            record("account.step_up_rejected", session.account_id)
            return _error("Step-up required", 403)
        record("account.step_up_consumed", session.account_id)
    answer = {"account_id": str(session.account_id), "purpose": purpose,
              "resource_id": str(resource) if resource else None}
    if purpose in ACTION_BOUND | EXACT_ACTION:
        answer["action_digest"] = action
    if key is not None:
        answer["attestation"] = step_up_attestation.attest(
            key, account_id=answer["account_id"], purpose=purpose, audience=audience,
            resource_id=answer["resource_id"], action_digest=answer.get("action_digest"), role=session.account.role,
            mfa_verified=session.mfa_verified_at is not None)
    return JsonResponse(answer)
