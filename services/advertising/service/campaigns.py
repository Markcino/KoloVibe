"""AD E3: campaign drafts and the team side of the campaign lifecycle (AD-R-007, 010 to 016; DOC-205 campaign).

Owners and managers of a **verified** advertiser create, edit and submit campaigns; analysts read them; only an owner
cancels. The client sends requests, never a state. Every change locks the advertiser, then the campaign, checks the
caller's membership again, needs the campaign's current version and writes its history and audit evidence in the
same transaction.

The policy values come from the reviewed policy file and fail closed (policy.py): budget currencies and bounds
(DR-AD-21), the lead time before the start and the longest flight (DR-AD-23) and the approved placements (DR-AD-30).
Two structural rules need no policy: a campaign cannot start in the past and must end after it starts.

Delivery stays closed (flags.py). An approved campaign stays `approved`: nothing schedules or activates it, nothing
spends or reserves its budget, and no ad event exists. Budget limits may be changed without opening a delivery path;
pause and resume remain held back.
"""
import re
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from . import authz, limits, policy, security_audit, step_up
from .api import Result, operation
from .errors import conflict, invalid, not_found
from .models import Advertiser, Campaign, CampaignBudgetChange, CampaignStateEvent, CreativeVersion
from .present import page
from .validation import PAGE, clean_text, code_text, instant, page_params, parse, uuid_text, version

CUSTOMER, TEAM, OWNER = authz.CUSTOMER, authz.OWNER_OR_MANAGER, (authz.OWNER,)
S, R, A = Campaign.State, Campaign.Review, Advertiser.State
ADVERTISER = {"advertiser_id": (uuid_text, True)}
CAMPAIGN = {**ADVERTISER, "campaign_id": (uuid_text, True)}
AMOUNT = re.compile(r"(0|[1-9][0-9]{0,17})(?:\.([0-9]{1,8}))?")  # DOC-205 P2Money.amount, bounded
CANCELLABLE = (S.DRAFT, S.APPROVED)  # DOC-205: draft -> cancelled, approved -> cancelled
# States in which the campaign still exists for delivery or review: the advertiser cannot close around them.
OPEN = (S.IN_REVIEW, S.APPROVED, S.SCHEDULED, S.ACTIVE, S.PAUSED, S.SUSPENDED)
SERVABLE_VERSION = (CreativeVersion.State.SUBMITTED, CreativeVersion.State.APPROVED)


def _money(value):
    """DOC-205 P2Money -> (currency, minor units), exact and inside the DR-AD-21 bounds for that currency."""
    if not isinstance(value, dict) or set(value) != {"amount", "currency"}:
        raise invalid()
    currencies = policy.campaign_currencies()
    currency, amount = value["currency"], value["amount"]
    if currency not in currencies or not isinstance(amount, str):
        raise invalid()
    exponent, minimum, maximum = currencies[currency]
    match = AMOUNT.fullmatch(amount)
    if match is None or len(match.group(2) or "") > exponent:
        raise invalid()  # extra decimals are refused, never rounded
    minor = int(match.group(1)) * 10 ** exponent + int((match.group(2) or "").ljust(exponent, "0") or "0")
    if not minimum <= minor <= maximum:
        raise conflict("budget_out_of_bounds", "The budget is outside the allowed range")
    return currency, minor


def money_view(minor, currency):
    found = policy.campaign_currencies().get(currency)
    if found is None:  # a currency withdrawn from policy cannot be shown
        raise policy.unavailable()
    exponent = found[0]
    whole, fraction = divmod(minor, 10 ** exponent)
    return {"amount": f"{whole}.{fraction:0{exponent}d}" if exponent else str(whole), "currency": currency}


FIELDS = {"name": (lambda v: clean_text(v, 1, 160), True), "starts_at": (instant, True), "ends_at": (instant, True),
          "placement_id": (uuid_text, True), "budget": (lambda v: v, True)}


def check_schedule(starts, ends, *, submitting=False, in_flight=False):
    """Structural rules always; the DR-AD-23 flight limit always; the lead time when the campaign goes to review."""
    now = timezone.now()
    if not starts < ends:
        raise conflict("schedule_invalid", "The campaign must end after it starts")
    if (not in_flight and starts <= now) or (in_flight and (starts > now or ends <= now)):
        raise conflict("schedule_invalid", "The campaign must start in the future and end after it starts")
    if ends - starts > timedelta(days=policy.value("campaign_max_flight_days")):
        raise conflict("schedule_invalid", "The campaign runs longer than allowed")
    if submitting and starts < now + timedelta(hours=policy.count("campaign_min_start_lead_hours")):
        raise conflict("schedule_invalid", "The campaign starts too soon")


def check_placement(placement_id):
    if str(placement_id) not in policy.approved_placements():
        raise conflict("placement_not_approved", "The placement is not approved")


def _validated(fields):
    currency, minor = _money(fields["budget"])
    check_schedule(fields["starts_at"], fields["ends_at"])
    check_placement(fields["placement_id"])
    return {"name": fields["name"], "starts_at": fields["starts_at"], "ends_at": fields["ends_at"],
            "placement_id": fields["placement_id"], "budget_currency": currency, "budget_total_minor": minor}


def revalidate(campaign, *, submitting=True, in_flight=False):
    """Check a stored campaign against today's policy and clock (submission and approval)."""
    exponent, minimum, maximum = policy.campaign_currencies().get(campaign.budget_currency) or (None, None, None)
    if exponent is None or not minimum <= campaign.budget_total_minor <= maximum:
        raise conflict("budget_out_of_bounds", "The budget is outside the allowed range")
    check_schedule(campaign.starts_at, campaign.ends_at, submitting=submitting, in_flight=in_flight)
    check_placement(campaign.placement_id)


def campaign_view(campaign):
    """DOC-205 P2CampaignView: no reviewer identity, no spend (nothing is spent while delivery is closed)."""
    return {"id": str(campaign.id), "state": campaign.state, "version": campaign.version, "name": campaign.name,
            "starts_at": campaign.starts_at.isoformat(), "ends_at": campaign.ends_at.isoformat(),
            "placement_id": str(campaign.placement_id),
            "budget": money_view(campaign.budget_total_minor, campaign.budget_currency),
            "review_state": campaign.review_state,
            "creative_ids": [str(pk) for pk in campaign.creatives.order_by("created_at", "id")
                             .values_list("id", flat=True)[:limits.MAX_CREATIVES_PER_CAMPAIGN]]}


def writable(advertiser):
    if advertiser.state in (A.CLOSED, A.SUSPENDED):
        raise conflict("advertiser_" + advertiser.state, "The advertiser's state does not allow this")


def verified(advertiser):
    """AD-R-007: only a verified advertiser in good standing prepares, submits or has a campaign approved."""
    writable(advertiser)
    if advertiser.state != A.VERIFIED:
        raise conflict("advertiser_not_verified", "Only a verified advertiser can do this")


def find(advertiser, campaign_id, *, lock=False):
    """A campaign of this advertiser; another advertiser's campaign looks exactly like an unknown one."""
    query = advertiser.campaigns.filter(pk=campaign_id)
    if lock:
        query = query.select_for_update()
    campaign = query.first()
    if campaign is None:
        raise not_found()
    return campaign


def move(campaign, actor_id, to_state, why="", **changes):
    """Change state (and any review fields), bump the version and append the history row."""
    before = campaign.state
    campaign.state = to_state
    for name, value in changes.items():
        setattr(campaign, name, value)
    campaign.version += 1
    campaign.save(update_fields=["state", *changes, "version"])
    if before != to_state:
        CampaignStateEvent.objects.create(campaign=campaign, from_state=before, to_state=to_state,
                                          actor_account_id=actor_id, reason_code=why)


def _command(ctx, data, roles, extra=None):
    """Lock the advertiser and the campaign for a team command at the campaign's current version."""
    fields = parse(data, {**CAMPAIGN, "version": (version, True), **(extra or {})})
    advertiser = authz.lock_advertiser(fields["advertiser_id"])
    authz.require_member(ctx.actor_id, advertiser.id, roles)
    campaign = find(advertiser, fields["campaign_id"], lock=True)
    if campaign.version != fields["version"]:
        raise conflict("stale_version", "The campaign changed; reload and retry")
    return fields, advertiser, campaign


# ---- reads ----------------------------------------------------------------------------------------------------------
@operation("campaign_list", roles=CUSTOMER, budget="read", member_roles=authz.ANY)
def campaign_list(ctx, data):
    fields = parse(data, {**ADVERTISER, **PAGE})
    cursor, limit = page_params(fields, limits.PAGE_SIZE)
    advertiser, _ = authz.require_member(ctx.actor_id, fields["advertiser_id"], authz.ANY)
    query = advertiser.campaigns.order_by("id")
    if cursor is not None:
        query = query.filter(id__gt=cursor)
    return Result(200, page(list(query[:limit + 1]), limit, campaign_view))


@operation("campaign_get", roles=CUSTOMER, budget="read", member_roles=authz.ANY)
def campaign_get(ctx, data):
    fields = parse(data, CAMPAIGN)
    advertiser, _ = authz.require_member(ctx.actor_id, fields["advertiser_id"], authz.ANY)
    return Result(200, campaign_view(find(advertiser, fields["campaign_id"])))


# ---- team commands --------------------------------------------------------------------------------------------------
@operation("campaign_create", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=TEAM)
def campaign_create(ctx, data):
    fields = parse(data, {**ADVERTISER, **FIELDS})
    values = _validated(fields)
    with transaction.atomic():
        advertiser = authz.lock_advertiser(fields["advertiser_id"])
        authz.require_member(ctx.actor_id, advertiser.id, TEAM)
        verified(advertiser)
        if advertiser.campaigns.filter(state=S.DRAFT).count() >= limits.MAX_DRAFT_CAMPAIGNS_PER_ADVERTISER:
            raise conflict("draft_limit", "Draft campaign limit reached")
        campaign = Campaign.objects.create(advertiser=advertiser, created_by_account_id=ctx.actor_id, **values)
        CampaignStateEvent.objects.create(campaign=campaign, from_state="", to_state=S.DRAFT,
                                          actor_account_id=ctx.actor_id)
        security_audit.record("advertising.campaign_created", ctx.actor_id, "advertiser", advertiser.id)
    return Result(202, campaign_view(campaign))


@operation("campaign_update", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=TEAM)
def campaign_update(ctx, data):
    """Edit a draft, including one returned with a request for changes. Nothing else is editable."""
    raw = parse(data, {**CAMPAIGN, "version": (version, True), **FIELDS})
    values = _validated(raw)
    with transaction.atomic():
        _, advertiser, campaign = _command(ctx, data, TEAM, FIELDS)
        verified(advertiser)
        if campaign.state != S.DRAFT:
            raise conflict("state_conflict", "Only a draft campaign can be edited")
        for name, value in values.items():
            setattr(campaign, name, value)
        campaign.version += 1
        campaign.save(update_fields=[*values, "version"])
        security_audit.record("advertising.campaign_updated", ctx.actor_id, "advertiser", advertiser.id)
    return Result(200, campaign_view(campaign))


@operation("campaign_submit", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=TEAM)
def campaign_submit(ctx, data):
    """Send a draft to review: verified advertiser, today's policy, and a creative version submitted or approved."""
    with transaction.atomic():
        _, advertiser, campaign = _command(ctx, data, TEAM, {"reason_code": (code_text, False)})
        verified(advertiser)
        if campaign.state != S.DRAFT:
            raise conflict("state_conflict", "Only a draft campaign can be submitted")
        revalidate(campaign)
        if not CreativeVersion.objects.filter(creative__campaign=campaign, state__in=SERVABLE_VERSION).exists():
            raise conflict("creative_required", "Submit a creative version before the campaign")
        move(campaign, ctx.actor_id, S.IN_REVIEW, review_state=R.SUBMITTED, submitted_by_account_id=ctx.actor_id,
             claimed_by_account_id=None, reason_code="")
        security_audit.record("advertising.campaign_submitted", ctx.actor_id, "advertiser", advertiser.id)
    return Result(202, campaign_view(campaign))


@operation("campaign_cancel", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=OWNER)
def campaign_cancel(ctx, data):
    """Owner only (DOC-205), from draft or approved. Allowed whatever the advertiser's standing: stopping is safe."""
    with transaction.atomic():
        fields, advertiser, campaign = _command(ctx, data, OWNER, {"reason_code": (code_text, True)})
        if campaign.state not in CANCELLABLE:
            raise conflict("state_conflict", "Only a draft or approved campaign can be cancelled")
        move(campaign, ctx.actor_id, S.CANCELLED, fields["reason_code"])
        security_audit.record("advertising.campaign_cancelled", ctx.actor_id, "advertiser", advertiser.id)
    return Result(202, campaign_view(campaign))


@operation("campaign_budget_change", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=OWNER)
def campaign_budget_change(ctx, data):
    """Change only the configured total limit. A raise is action-bound step-up; lowering needs none.

    Delivery is closed, so there are no current consumption or reservation rows. The lowest permitted change is still
    the configured DR-AD-21 minimum; later delivery work must add its authoritative floor without weakening this
    owner-only command.
    """
    fields = parse(data, {**CAMPAIGN, "version": (version, True), "budget": (lambda value: value, True)})
    currency, minor = _money(fields["budget"])
    with transaction.atomic():
        advertiser = authz.lock_advertiser(fields["advertiser_id"])
        authz.require_member(ctx.actor_id, advertiser.id, OWNER)
        campaign = find(advertiser, fields["campaign_id"], lock=True)
        if campaign.version != fields["version"]:
            raise conflict("stale_version", "The campaign changed; reload and retry")
        verified(advertiser)
        if campaign.state not in (S.DRAFT, S.APPROVED, S.SCHEDULED, S.ACTIVE, S.PAUSED):
            raise conflict("state_conflict", "The campaign's state does not allow a budget change")
        if campaign.budget_currency != currency:
            raise conflict("currency_change_not_allowed", "The campaign currency cannot change")
        if campaign.budget_total_minor == minor:
            raise conflict("budget_unchanged", "The configured budget did not change")
        if minor > campaign.budget_total_minor:
            step_up.require(ctx, "p2_post_advertisers_id_campaigns_campaign_budget",
                            campaign.id, data)
        before = campaign.budget_total_minor
        campaign.budget_total_minor = minor
        campaign.version += 1
        campaign.save(update_fields=["budget_total_minor", "version"])
        CampaignBudgetChange.objects.create(
            campaign=campaign, changed_by_account_id=ctx.actor_id,
            from_currency=campaign.budget_currency, from_minor=before,
            to_currency=currency, to_minor=minor)
        security_audit.record("advertising.campaign_updated", ctx.actor_id, "advertiser", advertiser.id)
    return Result(202, campaign_view(campaign))
