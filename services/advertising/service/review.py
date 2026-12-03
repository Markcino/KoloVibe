"""AD E3: staff review of campaigns and creative versions (AD-R-007, 012, 023; DR-AD-24, 25; AC-AD-021, 051).

Moderator or administrator, MFA, verified email and an `ad_review` grant covering the advertiser (DOC-205). Reviewer
independence matches advertiser verification: a reviewer without a covering grant, a current or past member of the
advertiser, and the person who submitted the item all see a 404, exactly as for an unknown id. A decision needs the
reviewer's own claim, the item's current version, a reason code from the reviewed vocabulary and the current review
policy version; the vocabularies carry the prohibited categories and both fail closed (policy.py). Decisions are
append-only and every queue read, case read, claim and decision is audited with ids only.

Outcomes. A creative version becomes `approved`, `changes_requested` or `rejected`; approving it supersedes the
creative's earlier approved version. A campaign becomes `approved` or `rejected`, or returns to `draft` with
`review_state` `changes_requested` (AD-G-5). Approval needs a verified advertiser, an approved creative version and
the campaign or version to still meet today's policy; an approved campaign stays `approved` while delivery is closed.

Not built yet: appeal (one per rejected version, decided by an administrator who did not reject it), creative and
campaign suspension, and claim expiry (needs a DR-AD-25 time limit).
"""
from django.db import transaction
from django.utils import timezone

from . import authz, campaigns, creatives, limits, policy, security_audit
from .api import Result, operation
from .errors import ApiError, conflict, invalid, not_found
from .models import Campaign, CampaignReviewDecision, CreativeReviewDecision, CreativeVersion
from .present import page
from .validation import PAGE, choice, code_text, page_params, parse, uuid_text, version

STAFF = authz.STAFF
GRANT = "ad_review"
S, R, V = Campaign.State, Campaign.Review, CreativeVersion.State
ASSIGNMENT = {"assignment": (choice("me", "unclaimed"), False)}
COMMAND = {"version": (version, True), "reason_code": (code_text, False)}  # DOC-205 P2StateCommand
DECISION = {"outcome": (choice("approve", "reject", "changes_requested"), True), "reason_code": (code_text, True),
            "policy_version": (code_text, True), "version": (version, True)}  # DOC-205 P2ReviewDecision subset
CAMPAIGN_OUTCOMES = {"approve": (S.APPROVED, R.APPROVED), "changes_requested": (S.DRAFT, R.CHANGES_REQUESTED),
                     "reject": (S.REJECTED, R.REJECTED)}
CREATIVE_OUTCOMES = {"approve": V.APPROVED, "changes_requested": V.CHANGES_REQUESTED, "reject": V.REJECTED}
CAMPAIGN_OPEN = (R.SUBMITTED, R.CLAIMED)


def _require_scope(ctx):
    everything, scopes = authz.review_scope(ctx.actor_id, GRANT)
    if not everything and not scopes:
        raise ApiError(403, "An ad review grant is required", "review_grant_required")
    return everything, scopes


def _queue(ctx, fields, query, advertiser_path, kind):
    everything, scopes = _require_scope(ctx)
    cursor, limit = page_params(fields, limits.PAGE_SIZE)
    query = query.exclude(submitted_by_account_id=ctx.actor_id).exclude(
        **{advertiser_path + "__memberships__account_id": ctx.actor_id}).order_by("id")
    if not everything:
        query = query.filter(**{advertiser_path + "_id__in": scopes})
    if fields.get("assignment") == "me":
        query = query.filter(claimed_by_account_id=ctx.actor_id)
    elif fields.get("assignment") == "unclaimed":
        query = query.filter(claimed_by_account_id__isnull=True)
    if cursor is not None:
        query = query.filter(id__gt=cursor)
    rows = list(query.distinct()[:limit + 1])
    with transaction.atomic():
        security_audit.record(kind, ctx.actor_id, "account", ctx.actor_id)
    return rows, limit


def _assigned(ctx, row, assignment):
    if assignment == "me":
        return row.claimed_by_account_id == ctx.actor_id
    if assignment == "unclaimed":
        return row.claimed_by_account_id is None
    return True


def _decision(fields, vocabulary, policy_version):
    if fields["reason_code"] not in policy.vocabulary(vocabulary):
        raise invalid()
    if fields["policy_version"] != policy.policy_version(policy_version):
        raise conflict("policy_version_mismatch", "The review policy changed; reload and retry")


def _decidable(ctx, row, fields):
    if row.claimed_by_account_id != ctx.actor_id:
        raise conflict("claim_required", "Claim the item before deciding it")
    if row.version != fields["version"]:
        raise conflict("stale_version", "The item changed; reload and retry")


# ---- campaigns ------------------------------------------------------------------------------------------------------
def _campaign(ctx, campaign_id, *, lock=False):
    """The campaign in review if the actor may review it; anything else looks exactly like an unknown campaign."""
    found = Campaign.objects.filter(pk=campaign_id, state=S.IN_REVIEW, review_state__in=CAMPAIGN_OPEN).first()
    if found is None or not authz.may_review(ctx.actor_id, GRANT, found.advertiser_id, found.submitted_by_account_id):
        raise not_found()
    if not lock:
        return None, found
    advertiser = authz.lock_advertiser(found.advertiser_id)
    campaign = Campaign.objects.select_for_update().get(pk=found.pk)
    if (campaign.state != S.IN_REVIEW or campaign.review_state not in CAMPAIGN_OPEN
            or not authz.may_review(ctx.actor_id, GRANT, advertiser.id, campaign.submitted_by_account_id)):
        raise not_found()
    return advertiser, campaign


@operation("campaign_review_queue", roles=STAFF, mfa=True, verified_email=True, budget="review")
def campaign_review_queue(ctx, data):
    fields = parse(data, {**PAGE, **ASSIGNMENT})
    query = Campaign.objects.filter(state=S.IN_REVIEW, review_state__in=CAMPAIGN_OPEN)
    rows, limit = _queue(ctx, fields, query, "advertiser", "advertising.campaign_review_queue_read")
    return Result(200, page(rows, limit, campaigns.campaign_view))


@operation("campaign_review_case", roles=STAFF, mfa=True, verified_email=True, budget="review")
def campaign_review_case(ctx, data):
    fields = parse(data, {"campaign_id": (uuid_text, True), **ASSIGNMENT})
    _, campaign = _campaign(ctx, fields["campaign_id"])
    if not _assigned(ctx, campaign, fields.get("assignment")):
        raise not_found()
    with transaction.atomic():
        security_audit.record("advertising.campaign_review_case_read", ctx.actor_id, "advertiser",
                              campaign.advertiser_id)
    return Result(200, campaigns.campaign_view(campaign))


@operation("campaign_review_claim", roles=STAFF, mfa=True, verified_email=True, idempotent=True, budget="review")
def campaign_review_claim(ctx, data):
    fields = parse(data, {"campaign_id": (uuid_text, True), **COMMAND})
    with transaction.atomic():
        advertiser, campaign = _campaign(ctx, fields["campaign_id"], lock=True)
        if campaign.review_state != R.SUBMITTED:
            raise conflict("state_conflict", "The campaign is not waiting for a reviewer")
        if campaign.version != fields["version"]:
            raise conflict("stale_version", "The campaign changed; reload and retry")
        campaigns.move(campaign, ctx.actor_id, S.IN_REVIEW, review_state=R.CLAIMED,
                       claimed_by_account_id=ctx.actor_id)
        security_audit.record("advertising.campaign_review_claimed", ctx.actor_id, "advertiser", advertiser.id)
    return Result(202, campaigns.campaign_view(campaign))


@operation("campaign_review_decide", roles=STAFF, mfa=True, verified_email=True, idempotent=True, budget="review")
def campaign_review_decide(ctx, data):
    fields = parse(data, {"campaign_id": (uuid_text, True), **DECISION})
    _decision(fields, "campaign_review_reason_codes", "campaign_review_policy_version")
    with transaction.atomic():
        advertiser, campaign = _campaign(ctx, fields["campaign_id"], lock=True)
        _decidable(ctx, campaign, fields)
        if fields["outcome"] == "approve":
            campaigns.verified(advertiser)  # AD-R-007
            if not CreativeVersion.objects.filter(creative__campaign=campaign, state=V.APPROVED).exists():
                raise conflict("creative_not_approved", "The campaign needs an approved creative version")
            campaigns.revalidate(campaign)
        state, review_state = CAMPAIGN_OUTCOMES[fields["outcome"]]
        campaigns.move(campaign, ctx.actor_id, state, fields["reason_code"], review_state=review_state,
                       reason_code=fields["reason_code"])
        CampaignReviewDecision.objects.create(campaign=campaign, decided_by_account_id=ctx.actor_id,
                                              outcome=fields["outcome"], reason_code=fields["reason_code"],
                                              policy_version=fields["policy_version"], decided_at=timezone.now())
        security_audit.record("advertising.campaign_review_decided", ctx.actor_id, "advertiser", advertiser.id)
    return Result(202, campaigns.campaign_view(campaign))


# ---- creative versions ----------------------------------------------------------------------------------------------
def _version(ctx, version_id, *, lock=False):
    """A submitted (or decided) version the actor may review; drafts and everything else look unknown."""
    found = CreativeVersion.objects.select_related("creative__campaign").filter(
        pk=version_id, submitted_at__isnull=False).first()
    if found is None or not authz.may_review(ctx.actor_id, GRANT, found.creative.campaign.advertiser_id,
                                             found.submitted_by_account_id):
        raise not_found()
    if not lock:
        return None, found
    advertiser = authz.lock_advertiser(found.creative.campaign.advertiser_id)
    Campaign.objects.select_for_update().filter(pk=found.creative.campaign_id).first()
    row = CreativeVersion.objects.select_for_update().select_related("creative__campaign").get(pk=found.pk)
    if not authz.may_review(ctx.actor_id, GRANT, advertiser.id, row.submitted_by_account_id):
        raise not_found()
    return advertiser, row


def _campaign_open(row):
    """No claim or approval for a version whose campaign is cancelled, rejected, completed or suspended."""
    if row.creative.campaign.state not in creatives.CREATIVE_OPEN:
        raise conflict("campaign_closed", "The creative's campaign is closed")


@operation("creative_review_queue", roles=STAFF, mfa=True, verified_email=True, budget="review")
def creative_review_queue(ctx, data):
    fields = parse(data, {**PAGE, **ASSIGNMENT})
    query = CreativeVersion.objects.filter(state=V.SUBMITTED)
    rows, limit = _queue(ctx, fields, query, "creative__campaign__advertiser", "advertising.creative_review_queue_read")
    return Result(200, page(rows, limit, creatives.version_view))


@operation("creative_review_case", roles=STAFF, mfa=True, verified_email=True, budget="review")
def creative_review_case(ctx, data):
    fields = parse(data, {"version_id": (uuid_text, True), **ASSIGNMENT})
    _, row = _version(ctx, fields["version_id"])
    if not _assigned(ctx, row, fields.get("assignment")):
        raise not_found()
    with transaction.atomic():
        security_audit.record("advertising.creative_review_case_read", ctx.actor_id, "advertiser",
                              row.creative.campaign.advertiser_id)
    return Result(200, creatives.version_view(row))


@operation("creative_review_claim", roles=STAFF, mfa=True, verified_email=True, idempotent=True, budget="review")
def creative_review_claim(ctx, data):
    fields = parse(data, {"version_id": (uuid_text, True), **COMMAND})
    with transaction.atomic():
        advertiser, row = _version(ctx, fields["version_id"], lock=True)
        if row.state != V.SUBMITTED or row.claimed_by_account_id is not None:
            raise conflict("state_conflict", "The version is not waiting for a reviewer")
        if row.version != fields["version"]:
            raise conflict("stale_version", "The version changed; reload and retry")
        _campaign_open(row)
        row.claimed_by_account_id = ctx.actor_id
        row.version += 1
        row.save(update_fields=["claimed_by_account_id", "version"])
        security_audit.record("advertising.creative_review_claimed", ctx.actor_id, "advertiser", advertiser.id)
    return Result(202, creatives.version_view(row))


@operation("creative_review_decide", roles=STAFF, mfa=True, verified_email=True, idempotent=True, budget="review")
def creative_review_decide(ctx, data):
    fields = parse(data, {"version_id": (uuid_text, True), **DECISION})
    _decision(fields, "creative_review_reason_codes", "creative_review_policy_version")
    with transaction.atomic():
        advertiser, row = _version(ctx, fields["version_id"], lock=True)
        if row.state != V.SUBMITTED:
            raise conflict("state_conflict", "The version is not in review")
        _decidable(ctx, row, fields)
        if fields["outcome"] == "approve":  # rejecting or asking for changes stays possible, to close the item
            _campaign_open(row)
            campaigns.verified(advertiser)
            creatives.recheck(row)
            for earlier in row.creative.versions.select_for_update().filter(state=V.APPROVED).exclude(pk=row.pk):
                earlier.state = V.SUPERSEDED
                earlier.version += 1
                earlier.save(update_fields=["state", "version"])
        row.state, row.reason_code = CREATIVE_OUTCOMES[fields["outcome"]], fields["reason_code"]
        row.version += 1
        row.save(update_fields=["state", "reason_code", "version"])
        CreativeReviewDecision.objects.create(creative_version=row, decided_by_account_id=ctx.actor_id,
                                              outcome=fields["outcome"], reason_code=fields["reason_code"],
                                              policy_version=fields["policy_version"], decided_at=timezone.now())
        security_audit.record("advertising.creative_review_decided", ctx.actor_id, "advertiser", advertiser.id)
    return Result(202, creatives.version_view(row))
