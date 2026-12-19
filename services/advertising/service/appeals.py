"""One appeal per rejected creative version, and an independent administrator decision (AD-R-023).

Both operations are routed by the Gateway behind the closed Advertising flags (audit BE-03). They retain the immutable version, create an
append-only appeal decision and never enable live delivery.
"""
from django.db import transaction

from . import authz, campaigns, creatives, policy, security_audit
from .api import Result, operation
from .errors import conflict, invalid, not_found
from .models import (Campaign, Creative, CreativeAppeal, CreativeAppealDecision, CreativeReviewDecision,
                    CreativeVersion)
from .validation import choice, code_text, parse, uuid_text, version

CUSTOMER = authz.CUSTOMER
OWNER = (authz.OWNER,)
V = CreativeVersion.State
APPEAL_COMMAND = {**creatives.VERSION, "version": (version, True), "reason_code": (code_text, True)}
APPEAL_DECISION = {"version_id": (uuid_text, True), "outcome": (choice("approve", "reject"), True),
                   "reason_code": (code_text, True), "policy_version": (code_text, True),
                   "version": (version, True)}


def _require_latest(creative, row):
    if creatives.latest(creative, lock=True).pk != row.pk:
        raise conflict("newer_version_exists", "Only the latest creative version may be appealed")


@operation("creative_appeal", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=OWNER)
def creative_appeal(ctx, data):
    fields = parse(data, APPEAL_COMMAND)
    if fields["reason_code"] not in policy.vocabulary("creative_review_reason_codes"):
        raise invalid()
    with transaction.atomic():
        advertiser = authz.lock_advertiser(fields["advertiser_id"])
        authz.require_member(ctx.actor_id, advertiser.id, OWNER)
        campaign = campaigns.find(advertiser, fields["campaign_id"], lock=True)
        creatives._open(campaign)
        creative = creatives._creative(campaign, fields["creative_id"], lock=True)
        row = creative.versions.select_for_update().filter(pk=fields["version_id"]).first()
        if row is None:
            raise not_found()
        _require_latest(creative, row)
        if row.version != fields["version"]:
            raise conflict("stale_version", "The version changed; reload and retry")
        if CreativeAppeal.objects.filter(creative_version=row).exists():
            raise conflict("already_appealed", "This creative version already has an appeal")
        if row.state != V.REJECTED:
            raise conflict("state_conflict", "Only a rejected creative version can be appealed")
        row.state = V.APPEALED
        row.version += 1
        row.save(update_fields=["state", "version"])
        CreativeAppeal.objects.create(creative_version=row, requested_by_account_id=ctx.actor_id,
                                      reason_code=fields["reason_code"])
        security_audit.record("advertising.creative_appeal_filed", ctx.actor_id, "advertiser", advertiser.id)
    return Result(202, creatives.version_view(row))


@operation("creative_appeal_decide", roles=authz.ADMINISTRATOR, mfa=True, verified_email=True, idempotent=True,
           budget="review")
def creative_appeal_decide(ctx, data):
    fields = parse(data, APPEAL_DECISION)
    if fields["reason_code"] not in policy.vocabulary("creative_review_reason_codes"):
        raise invalid()
    if fields["policy_version"] != policy.policy_version("creative_review_policy_version"):
        raise conflict("policy_version_mismatch", "The review policy changed; reload and retry")
    with transaction.atomic():
        appeal = CreativeAppeal.objects.select_related(
            "creative_version__creative__campaign__advertiser").filter(
                creative_version_id=fields["version_id"], state=CreativeAppeal.State.PENDING).first()
        if appeal is None:
            raise not_found()
        row = appeal.creative_version
        campaign_id = row.creative.campaign_id
        advertiser_id = row.creative.campaign.advertiser_id
        if authz.ever_member(ctx.actor_id, advertiser_id):
            raise not_found()
        advertiser = authz.lock_advertiser(advertiser_id)
        campaign = Campaign.objects.select_for_update().get(pk=campaign_id)
        creative = Creative.objects.select_for_update().get(pk=row.creative_id)
        row = CreativeVersion.objects.select_for_update().get(pk=row.pk)
        if row.state != V.APPEALED or row.version != fields["version"]:
            raise conflict("stale_version", "The appeal changed; reload and retry")
        original = CreativeReviewDecision.objects.filter(
            creative_version=row, outcome="reject").order_by("-decided_at", "-id").first()
        if original is None or original.decided_by_account_id == ctx.actor_id:
            raise conflict("separation_of_duties", "Another administrator must decide this appeal")
        if fields["outcome"] == "approve":
            _require_latest(creative, row)
            if campaign.state not in creatives.CREATIVE_OPEN:
                raise conflict("campaign_closed", "The creative's campaign is closed")
            campaigns.verified(advertiser)
            creatives.recheck(row)
            for earlier in row.creative.versions.select_for_update().filter(state=V.APPROVED).exclude(pk=row.pk):
                earlier.state = V.SUPERSEDED
                earlier.version += 1
                earlier.save(update_fields=["state", "version"])
        row.state = V.APPROVED if fields["outcome"] == "approve" else V.REJECTED
        row.version += 1
        row.save(update_fields=["state", "version"])
        appeal.state = (CreativeAppeal.State.APPROVED
                        if fields["outcome"] == "approve" else CreativeAppeal.State.REJECTED)
        appeal.save(update_fields=["state"])
        CreativeAppealDecision.objects.create(
            appeal=appeal, decided_by_account_id=ctx.actor_id, outcome=fields["outcome"],
            reason_code=fields["reason_code"], policy_version=fields["policy_version"])
        security_audit.record("advertising.creative_appeal_decided", ctx.actor_id, "advertiser", advertiser.id)
    return Result(202, creatives.version_view(row))
