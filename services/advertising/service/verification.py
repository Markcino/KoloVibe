"""Advertiser verification: a reviewer case with a reason code (the domain's verification requirement).

The mechanism follows DOC-205. The policy values do not come from code: accepted evidence kinds, the reason-code
vocabulary, the policy version a reviewer cites and the number of submissions are read from the reviewed policy
file (policy.py names the owner decision), and each operation that needs one answers 503 policy_unavailable when it
is absent. Evidence is structured text; no file is accepted until the owner decides on uploads.

Reviewers need a review grant that covers the advertiser, MFA and a verified email. A reviewer who is or was a member
of the advertiser, or who submitted the case, cannot see it: such a case looks exactly like an unknown one (404). A
decision needs the reviewer's own claim and the case's current version.

This module is kept identical in every membership-scoped domain service (scripts/test_domain_service_drift.py).
"""
from django.db import transaction
from django.utils import timezone

from . import authz, limits, policy, security_audit
from .api import Result, operation
from .errors import ApiError, conflict, invalid, not_found
from .models import Advertiser, VerificationCase, VerificationDecision, VerificationEvidence
from .present import case_view, page, verification_view
from .validation import PAGE, choice, clean_text, code_text, page_params, parse, uuid_text, version

CUSTOMER, STAFF, OWNER = authz.CUSTOMER, authz.STAFF, authz.OWNER
C, S = VerificationCase.State, Advertiser.State
GRANT = "advertiser_review"  # this domain's review grant
ORGANIZER = {"advertiser_id": (uuid_text, True)}
CASE = {"case_id": (uuid_text, True)}
ASSIGNMENT = {"assignment": (choice("me", "unclaimed"), False)}
# DOC-205 P2ReviewDecision outcomes that apply to a verification case, and where each one leads.
OUTCOMES = {"approve": C.APPROVED, "reject": C.REJECTED, "changes_requested": C.INFORMATION_REQUESTED}


def _evidence(value):
    """1 to 20 items of {kind, reference}; each kind must be one the reviewed policy accepts."""
    if not isinstance(value, list) or not 1 <= len(value) <= limits.MAX_EVIDENCE_ITEMS:
        raise invalid()
    return [parse(item, {"kind": (code_text, True), "reference": (lambda v: clean_text(v, 1, 1000), True)})
            for item in value]


def _accepted(items):
    kinds = policy.vocabulary("verification_evidence_kinds")
    if any(item["kind"] not in kinds for item in items):
        raise conflict("evidence_kind_not_accepted", "An evidence kind is not accepted by the verification policy")


def _attach(case, items):
    VerificationEvidence.objects.bulk_create([VerificationEvidence(case=case, **item) for item in items])


def _latest(advertiser):
    return advertiser.verification_cases.order_by("-submitted_at", "-id").first()


def _sync(advertiser, case):
    """Mirror the case on the advertiser. Approval verifies a pending advertiser; enforcement states are kept."""
    advertiser.verification_state = case.state
    if case.state == C.APPROVED and advertiser.state == S.PENDING_VERIFICATION:
        advertiser.state = S.VERIFIED
    advertiser.version += 1
    advertiser.save(update_fields=["verification_state", "state", "version"])


def _bump(case, **changes):
    for name, value in changes.items():
        setattr(case, name, value)
    case.version += 1
    case.save(update_fields=[*changes, "version"])


@operation("verification_get", roles=CUSTOMER, budget="read", member_roles=authz.OWNER_OR_MANAGER)
def verification_get(ctx, data):
    fields = parse(data, ORGANIZER)
    advertiser, _ = authz.require_member(ctx.actor_id, fields["advertiser_id"], authz.OWNER_OR_MANAGER)
    case = _latest(advertiser)
    if case is None:
        raise ApiError(404, "No verification has been submitted", "verification_not_found")
    return Result(200, verification_view(case))


@operation("verification_submit", roles=CUSTOMER, idempotent=True, budget="verification", member_roles=(OWNER,))
def verification_submit(ctx, data):
    """Start a case. A later submission (after a rejection) must name the latest case's version."""
    fields = parse(data, {**ORGANIZER, "evidence": (_evidence, True), "version": (version, False)})
    _accepted(fields["evidence"])
    allowed = policy.value("max_verification_submissions")
    with transaction.atomic():
        advertiser = authz.lock_advertiser(fields["advertiser_id"])
        authz.require_member(ctx.actor_id, advertiser.id, (OWNER,))
        if advertiser.state in (S.CLOSED, S.SUSPENDED):
            raise conflict("advertiser_" + advertiser.state, "The advertiser's state does not allow this")
        latest = _latest(advertiser)
        if latest is not None:
            if latest.state in VerificationCase.OPEN:
                raise conflict("verification_open", "A verification case is already open")
            if latest.state == C.APPROVED:
                raise conflict("already_verified", "The advertiser is already verified")
            if fields.get("version") != latest.version:
                raise conflict("stale_version", "The verification changed; reload and retry")
        if advertiser.verification_cases.count() >= allowed:
            raise conflict("submission_limit", "No further verification submissions are allowed")
        case = VerificationCase.objects.create(advertiser=advertiser, submitted_by_account_id=ctx.actor_id)
        _attach(case, fields["evidence"])
        _sync(advertiser, case)
        security_audit.record("advertising.verification_submitted", ctx.actor_id, "advertiser", advertiser.id)
    return Result(202, verification_view(case))


@operation("verification_respond", roles=CUSTOMER, idempotent=True, budget="verification", member_roles=(OWNER,))
def verification_respond(ctx, data):
    """Answer a reviewer's request for information: add evidence and return the case to the queue."""
    fields = parse(data, {**ORGANIZER, "evidence": (_evidence, True), "version": (version, True)})
    _accepted(fields["evidence"])
    with transaction.atomic():
        advertiser = authz.lock_advertiser(fields["advertiser_id"])
        authz.require_member(ctx.actor_id, advertiser.id, (OWNER,))
        if advertiser.state in (S.CLOSED, S.SUSPENDED):
            raise conflict("advertiser_" + advertiser.state, "The advertiser's state does not allow this")
        case = advertiser.verification_cases.select_for_update().filter(state=C.INFORMATION_REQUESTED).first()
        if case is None:
            raise conflict("no_open_request", "No request for information is open")
        if case.version != fields["version"]:
            raise conflict("stale_version", "The verification changed; reload and retry")
        _attach(case, fields["evidence"])
        _bump(case, state=C.SUBMITTED, claimed_by_account_id=None)
        _sync(advertiser, case)
        security_audit.record("advertising.verification_responded", ctx.actor_id, "advertiser", advertiser.id)
    return Result(202, verification_view(case))


# ---- reviewers ------------------------------------------------------------------------------------------------------
def _reviewable(ctx, case_id, *, lock=False):
    query = VerificationCase.objects.filter(pk=case_id)
    if lock:
        query = query.select_for_update()
    case = query.first()
    if case is None or not authz.may_review(ctx.actor_id, GRANT, case.advertiser_id, case.submitted_by_account_id):
        raise not_found()
    return case


def _assigned(ctx, case, assignment):
    if assignment == "me":
        return case.claimed_by_account_id == ctx.actor_id
    if assignment == "unclaimed":
        return case.claimed_by_account_id is None
    return True


@operation("review_queue", roles=STAFF, mfa=True, verified_email=True, budget="review")
def review_queue(ctx, data):
    """Open cases in the reviewer's grant scope. Evidence is read per case, never in bulk (contract gap G-2)."""
    fields = parse(data, {**PAGE, **ASSIGNMENT})
    cursor, limit = page_params(fields, limits.PAGE_SIZE)
    everything, scopes = authz.review_scope(ctx.actor_id, GRANT)
    if not everything and not scopes:
        raise ApiError(403, "An advertiser review grant is required", "review_grant_required")
    query = VerificationCase.objects.filter(state__in=VerificationCase.OPEN).exclude(
        submitted_by_account_id=ctx.actor_id).exclude(
        advertiser__memberships__account_id=ctx.actor_id).order_by("id")
    if not everything:
        query = query.filter(advertiser_id__in=scopes)
    if fields.get("assignment") == "me":
        query = query.filter(claimed_by_account_id=ctx.actor_id)
    elif fields.get("assignment") == "unclaimed":
        query = query.filter(claimed_by_account_id__isnull=True)
    if cursor is not None:
        query = query.filter(id__gt=cursor)
    rows = list(query.distinct()[:limit + 1])
    with transaction.atomic():
        security_audit.record("advertising.verification_queue_read", ctx.actor_id, "account", ctx.actor_id)
    return Result(200, page(rows, limit, lambda case: case_view(case, evidence=False)))


@operation("review_case", roles=STAFF, mfa=True, verified_email=True, budget="review")
def review_case(ctx, data):
    fields = parse(data, {**CASE, **ASSIGNMENT})
    case = _reviewable(ctx, fields["case_id"])
    if not _assigned(ctx, case, fields.get("assignment")):
        raise not_found()
    with transaction.atomic():
        security_audit.record("advertising.verification_case_read", ctx.actor_id, "advertiser", case.advertiser_id)
    return Result(200, case_view(case))


@operation("review_claim", roles=STAFF, mfa=True, verified_email=True, idempotent=True, budget="review")
def review_claim(ctx, data):
    fields = parse(data, {**CASE, "version": (version, True), "reason_code": (code_text, False)})
    with transaction.atomic():
        case = _reviewable(ctx, fields["case_id"], lock=True)
        if case.state != C.SUBMITTED:
            raise conflict("state_conflict", "The case is not waiting for a reviewer")
        if case.version != fields["version"]:
            raise conflict("stale_version", "The case changed; reload and retry")
        advertiser = authz.lock_advertiser(case.advertiser_id)
        _bump(case, state=C.CLAIMED, claimed_by_account_id=ctx.actor_id)
        _sync(advertiser, case)
        security_audit.record("advertising.verification_claimed", ctx.actor_id, "advertiser", advertiser.id)
    return Result(202, case_view(case))


@operation("review_decide", roles=STAFF, mfa=True, verified_email=True, idempotent=True, budget="review")
def review_decide(ctx, data):
    fields = parse(data, {**CASE, "outcome": (choice(*OUTCOMES), True), "reason_code": (code_text, True),
                          "policy_version": (code_text, True), "version": (version, True)})
    if fields["reason_code"] not in policy.vocabulary("verification_reason_codes"):
        raise invalid()
    if fields["policy_version"] != policy.verification_policy_version():
        raise conflict("policy_version_mismatch", "The verification policy changed; reload and retry")
    with transaction.atomic():
        case = _reviewable(ctx, fields["case_id"], lock=True)
        if case.state != C.CLAIMED or case.claimed_by_account_id != ctx.actor_id:
            raise conflict("claim_required", "Claim the case before deciding it")
        if case.version != fields["version"]:
            raise conflict("stale_version", "The case changed; reload and retry")
        advertiser = authz.lock_advertiser(case.advertiser_id)
        target = OUTCOMES[fields["outcome"]]
        now = timezone.now()
        _bump(case, state=target, reason_code=fields["reason_code"],
              decided_at=None if target == C.INFORMATION_REQUESTED else now)
        VerificationDecision.objects.create(case=case, decided_by_account_id=ctx.actor_id, outcome=fields["outcome"],
                                            reason_code=fields["reason_code"],
                                            policy_version=fields["policy_version"], decided_at=now)
        _sync(advertiser, case)
        security_audit.record("advertising.verification_decided", ctx.actor_id, "advertiser", advertiser.id)
    return Result(202, case_view(case))
