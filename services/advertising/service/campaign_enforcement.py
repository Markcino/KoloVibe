"""Campaign suspension and restoration by independent staff (AD-R-026, AD-R-050 to 053).

The two action-bound step-up operations are routed by the Gateway behind the closed advertising_admin flag (audit
BE-03), which attests their step-up proof (audit BE-04). They do not schedule work or open delivery. A moderator needs an active `ad_review` or `ad_fraud` grant; an administrator has platform
authority. Past or current advertiser members are always refused. Restoration is by a different actor and rechecks
today's policy, standing and approved creative before returning to the exact prior permitted state.
"""
from django.db import transaction

from . import authz, campaigns, policy, security_audit, step_up
from .api import Result, operation
from .errors import ApiError, conflict, invalid, not_found
from .models import Campaign, CreativeVersion
from .validation import code_text, parse, uuid_text, version

S, V = Campaign.State, CreativeVersion.State
COMMAND = {"campaign_id": (uuid_text, True), "version": (version, True), "reason_code": (code_text, True)}
FROM = (S.APPROVED, S.SCHEDULED, S.ACTIVE, S.PAUSED)


def _authorized(ctx, advertiser_id):
    if ctx.role != "administrator" and not (
            authz.has_grant(ctx.actor_id, "ad_review", advertiser_id)
            or authz.has_grant(ctx.actor_id, "ad_fraud", advertiser_id)):
        raise ApiError(403, "An advertising enforcement grant is required", "review_grant_required")
    if authz.ever_member(ctx.actor_id, advertiser_id):
        raise conflict("reviewer_conflict", "You are or were a member of this advertiser")


def _locked(fields):
    found = Campaign.objects.filter(pk=fields["campaign_id"]).values_list("advertiser_id", flat=True).first()
    if found is None:
        raise not_found()
    advertiser = authz.lock_advertiser(found)
    campaign = Campaign.objects.select_for_update().get(pk=fields["campaign_id"])
    if campaign.version != fields["version"]:
        raise conflict("stale_version", "The campaign changed; reload and retry")
    return advertiser, campaign


def authorize(ctx, data):
    """Re-run campaign scope and staff privilege before idempotency lookup and replay."""
    try:
        campaign_id = uuid_text(data.get("campaign_id"))
    except (TypeError, ValueError):
        return
    advertiser_id = Campaign.objects.filter(pk=campaign_id).values_list("advertiser_id", flat=True).first()
    if advertiser_id is None:
        raise not_found()
    _authorized(ctx, advertiser_id)


def _enforce(ctx, data, action, purpose):
    fields = parse(data, COMMAND)
    if fields["reason_code"] not in policy.vocabulary("enforcement_reason_codes"):
        raise invalid()
    step_up.require(ctx, purpose, fields["campaign_id"], data)
    with transaction.atomic():
        advertiser, campaign = _locked(fields)
        _authorized(ctx, advertiser.id)
        if action == "suspend":
            if campaign.state not in FROM:
                raise conflict("state_conflict", "The campaign's state does not allow suspension")
            target = S.SUSPENDED
        else:
            if campaign.state != S.SUSPENDED:
                raise conflict("state_conflict", "Only a suspended campaign can be restored")
            last = campaign.history.filter(to_state=S.SUSPENDED).order_by("-created_at", "-id").first()
            if last is None or last.from_state not in FROM:
                raise conflict("state_conflict", "The campaign has no restorable state")
            if last.actor_account_id == ctx.actor_id:
                raise conflict("separation_of_duties", "Another staff member must restore this campaign")
            target = last.from_state
            campaigns.verified(advertiser)
            campaigns.revalidate(campaign, submitting=False, in_flight=target in (S.ACTIVE, S.PAUSED))
            if not CreativeVersion.objects.filter(creative__campaign=campaign, state=V.APPROVED).exists():
                raise conflict("creative_not_approved", "The campaign needs an approved creative version")
        campaigns.move(campaign, ctx.actor_id, target, fields["reason_code"])
        kind = "advertising.campaign_suspended" if action == "suspend" else "advertising.campaign_restored"
        security_audit.record(kind, ctx.actor_id, "advertiser", advertiser.id)
    return Result(202, campaigns.campaign_view(campaign))


@operation("campaign_suspend", roles=authz.STAFF, mfa=True, verified_email=True, idempotent=True, budget="admin",
           authorize=authorize)
def campaign_suspend(ctx, data):
    return _enforce(ctx, data, "suspend", "p2_post_admin_campaigns_id_suspend")


@operation("campaign_restore", roles=authz.STAFF, mfa=True, verified_email=True, idempotent=True, budget="admin",
           authorize=authorize)
def campaign_restore(ctx, data):
    return _enforce(ctx, data, "restore", "p2_post_admin_campaigns_id_restore")
