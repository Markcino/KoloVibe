"""E2b: publication review, publish and unpublish (DOC-205 event lifecycle; DR-EV-14; EV-R-016).

Every event is reviewed before it can be published. The team submits the event's draft revision; a reviewer with an
`event_review` grant covering the organizer claims it and decides it. Approval lets the team publish; a request for
changes or a rejection sends the event back to the team, whose next edit starts a new revision. A decided revision is
never edited.

Reviewer independence matches organizer verification: a reviewer without a covering grant, a current or past member
of the organizer, and the person who submitted the revision all see a 404. A decision needs the reviewer's own claim,
the revision's current version and the current review policy version. The team's revision views never name the reviewer
who holds a claim. The reason codes and the policy version come
only from the reviewed policy file (DR-EV-14) and fail closed.

Publishing needs a verified organizer that is not restricted, an approved latest revision and a start still in the
future. Unpublishing returns the event to `approved` (the DOC-205 operation transition) and is open to the team in
any organizer state, because taking an event down is always allowed. Publishing writes the public listing and
unpublishing removes it (discovery.py).

Not built here: edits to an approved or published event, claim expiry (needs a DR-EV-14 time limit), cancellation,
suspension and restoration (step-up, a later slice).
"""
from django.db import transaction
from django.utils import timezone

from . import authz, discovery, limits, policy, security_audit
from .api import Result, operation
from .drafts import (
    EDITABLE,
    ORGANIZER,
    _event,
    _event_view,
    _latest,
    _revision_view,
    _writable,
    revalidate,
)
from .errors import ApiError, conflict, invalid, not_found
from .models import Event, EventReviewDecision, EventRevision, Organizer
from .present import page
from .validation import PAGE, choice, code_text, page_params, parse, uuid_text, version

CUSTOMER, STAFF, TEAM = authz.CUSTOMER, authz.STAFF, authz.OWNER_OR_MANAGER
E, R = Event.State, EventRevision.State
GRANT = "event_review"
EVENT = {**ORGANIZER, "event_id": (uuid_text, True)}
COMMAND = {"version": (version, True), "reason_code": (code_text, False)}  # DOC-205 P2StateCommand
REVISION = {"revision_id": (uuid_text, True)}
ASSIGNMENT = {"assignment": (choice("me", "unclaimed"), False)}
OPEN = (R.SUBMITTED, R.CLAIMED)
# DOC-205 P2ReviewDecision outcomes that apply to an event revision: (revision state, event state).
OUTCOMES = {"approve": (R.APPROVED, E.APPROVED), "changes_requested": (R.CHANGES_REQUESTED, E.CHANGES_REQUESTED),
            "reject": (R.REJECTED, E.DRAFT)}


def _bump(row, **changes):
    for name, value in changes.items():
        setattr(row, name, value)
    row.version += 1
    row.save(update_fields=[*changes, "version"])


def _team_command(ctx, data, *, writable=True):
    """Lock the organizer, the event and its latest revision for a team state command at the current version."""
    fields = parse(data, {**EVENT, **COMMAND})
    organizer = authz.lock_organizer(fields["organizer_id"])
    authz.require_member(ctx.actor_id, organizer.id, TEAM)
    if writable:
        _writable(organizer)
    event = _event(organizer, fields["event_id"], lock=True)
    if event.version != fields["version"]:
        raise conflict("stale_version", "The event changed; reload and retry")
    revision = event.revisions.select_for_update().order_by("-number").first()
    return organizer, event, revision


def _state_conflict(message):
    return conflict("state_conflict", message)


# ---- organizer team -------------------------------------------------------------------------------------------------
@operation("event_submit", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=TEAM)
def event_submit(ctx, data):
    """Send the draft revision to review after checking it again against today's policy and clock."""
    with transaction.atomic():
        organizer, event, revision = _team_command(ctx, data)
        if event.state not in EDITABLE or revision.state != R.DRAFT:
            raise _state_conflict("Only a draft revision can be submitted")
        revalidate(organizer, revision.candidate)
        _bump(revision, state=R.SUBMITTED, submitted_by_account_id=ctx.actor_id)
        _bump(event, state=E.IN_REVIEW)
        security_audit.record("events.event_submitted", ctx.actor_id, "organizer", organizer.id)
    return Result(202, _event_view(event, revision))


@operation("event_withdraw", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=TEAM)
def event_withdraw(ctx, data):
    """Take a revision out of review before it is decided; it becomes an editable draft again."""
    with transaction.atomic():
        organizer, event, revision = _team_command(ctx, data)
        if event.state != E.IN_REVIEW or revision.state not in OPEN:
            raise _state_conflict("Only a revision in review can be withdrawn")
        _bump(revision, state=R.DRAFT, claimed_by_account_id=None)
        _bump(event, state=E.DRAFT)
        security_audit.record("events.event_withdrawn", ctx.actor_id, "organizer", organizer.id)
    return Result(202, _event_view(event, revision))


@operation("event_publish", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=TEAM)
def event_publish(ctx, data):
    with transaction.atomic():
        organizer, event, revision = _team_command(ctx, data)
        if event.state != E.APPROVED or revision.state != R.APPROVED:
            raise _state_conflict("Only an approved event can be published")
        if organizer.state != Organizer.State.VERIFIED:
            raise conflict("organizer_not_verified", "Only a verified organizer in good standing can publish")
        revalidate(organizer, revision.candidate)
        _bump(event, state=E.PUBLISHED)
        discovery.refresh(event, revision)
        security_audit.record("events.event_published", ctx.actor_id, "organizer", organizer.id)
    return Result(202, _event_view(event, revision))


@operation("event_unpublish", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=TEAM)
def event_unpublish(ctx, data):
    with transaction.atomic():
        organizer, event, revision = _team_command(ctx, data, writable=False)
        if event.state != E.PUBLISHED:
            raise _state_conflict("Only a published event can be unpublished")
        _bump(event, state=E.APPROVED)
        discovery.refresh(event)
        security_audit.record("events.event_unpublished", ctx.actor_id, "organizer", organizer.id)
    return Result(202, _event_view(event, revision))


# ---- reviewers ------------------------------------------------------------------------------------------------------
def _staff_view(revision):
    return _revision_view(revision, reviewer=True)


def _reviewable(ctx, revision_id):
    """The revision if the actor may review it; anything else looks exactly like an unknown revision."""
    revision = EventRevision.objects.select_related("event").filter(pk=revision_id).first()
    if revision is None or not authz.may_review(ctx.actor_id, GRANT, revision.event.organizer_id,
                                                revision.submitted_by_account_id):
        raise not_found()
    return revision


def _locked(ctx, revision_id):
    """Re-read under locks in the team's order (organizer, event, revision) and re-check eligibility."""
    found = _reviewable(ctx, revision_id)
    organizer = authz.lock_organizer(found.event.organizer_id)
    event = Event.objects.select_for_update().get(pk=found.event_id)
    revision = EventRevision.objects.select_for_update().get(pk=found.pk)
    if not authz.may_review(ctx.actor_id, GRANT, organizer.id, revision.submitted_by_account_id):
        raise not_found()
    return organizer, event, revision


@operation("event_review_queue", roles=STAFF, mfa=True, verified_email=True, budget="review")
def event_review_queue(ctx, data):
    fields = parse(data, {**PAGE, **ASSIGNMENT})
    cursor, limit = page_params(fields, limits.PAGE_SIZE)
    everything, scopes = authz.review_scope(ctx.actor_id, GRANT)
    if not everything and not scopes:
        raise ApiError(403, "An event review grant is required", "review_grant_required")
    query = EventRevision.objects.filter(state__in=OPEN).exclude(submitted_by_account_id=ctx.actor_id).exclude(
        event__organizer__memberships__account_id=ctx.actor_id).order_by("id")
    if not everything:
        query = query.filter(event__organizer_id__in=scopes)
    if fields.get("assignment") == "me":
        query = query.filter(claimed_by_account_id=ctx.actor_id)
    elif fields.get("assignment") == "unclaimed":
        query = query.filter(claimed_by_account_id__isnull=True)
    if cursor is not None:
        query = query.filter(id__gt=cursor)
    rows = list(query.distinct()[:limit + 1])
    with transaction.atomic():
        security_audit.record("events.event_review_queue_read", ctx.actor_id, "account", ctx.actor_id)
    return Result(200, page(rows, limit, _staff_view))


@operation("event_review_case", roles=STAFF, mfa=True, verified_email=True, budget="review")
def event_review_case(ctx, data):
    fields = parse(data, REVISION)
    revision = _reviewable(ctx, fields["revision_id"])
    if revision.state == R.DRAFT:  # never submitted, or withdrawn: not the reviewers' to read
        raise not_found()
    with transaction.atomic():
        security_audit.record("events.event_review_case_read", ctx.actor_id, "organizer",
                              revision.event.organizer_id)
    return Result(200, _staff_view(revision))


@operation("event_review_claim", roles=STAFF, mfa=True, verified_email=True, idempotent=True, budget="review")
def event_review_claim(ctx, data):
    fields = parse(data, {**REVISION, **COMMAND})
    with transaction.atomic():
        organizer, _, revision = _locked(ctx, fields["revision_id"])
        if revision.state != R.SUBMITTED:
            raise _state_conflict("The revision is not waiting for a reviewer")
        if revision.version != fields["version"]:
            raise conflict("stale_version", "The revision changed; reload and retry")
        _bump(revision, state=R.CLAIMED, claimed_by_account_id=ctx.actor_id)
        security_audit.record("events.event_review_claimed", ctx.actor_id, "organizer", organizer.id)
    return Result(202, _staff_view(revision))


@operation("event_review_decide", roles=STAFF, mfa=True, verified_email=True, idempotent=True, budget="review")
def event_review_decide(ctx, data):
    fields = parse(data, {**REVISION, "outcome": (choice(*OUTCOMES), True), "reason_code": (code_text, True),
                          "policy_version": (code_text, True), "version": (version, True)})
    if fields["reason_code"] not in policy.vocabulary("event_review_reason_codes"):
        raise invalid()
    if fields["policy_version"] != policy.policy_version("event_review_policy_version"):
        raise conflict("policy_version_mismatch", "The review policy changed; reload and retry")
    with transaction.atomic():
        organizer, event, revision = _locked(ctx, fields["revision_id"])
        if revision.state != R.CLAIMED or revision.claimed_by_account_id != ctx.actor_id:
            raise conflict("claim_required", "Claim the revision before deciding it")
        if revision.version != fields["version"]:
            raise conflict("stale_version", "The revision changed; reload and retry")
        if event.state != E.IN_REVIEW or _latest(event).pk != revision.pk:
            raise _state_conflict("The event is no longer in review")
        revision_state, event_state = OUTCOMES[fields["outcome"]]
        _bump(revision, state=revision_state)
        _bump(event, state=event_state)
        EventReviewDecision.objects.create(revision=revision, decided_by_account_id=ctx.actor_id,
                                           outcome=fields["outcome"], reason_code=fields["reason_code"],
                                           policy_version=fields["policy_version"], decided_at=timezone.now())
        security_audit.record("events.event_review_decided", ctx.actor_id, "organizer", organizer.id)
    return Result(202, _staff_view(revision))
