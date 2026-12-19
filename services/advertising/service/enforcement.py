"""Advertiser suspension and restoration by staff (AD-R-007; DR-AD-14).

Moderator or administrator, MFA, verified email and step-up bound to the action (DOC-205), attested by the Gateway
(audit BE-04); without a proof both operations fail closed with 403 step_up_required. Reason codes come only from the reviewed
policy file. Separation of duties: the person who restores is never the one who restricted or suspended
(DOC-205 advertiser lifecycle). Suspension never cancels anything by itself: campaigns and delivery belong to later
slices. The DR-AD-14 recommendation is that suspension pauses delivery while billing facts for impressions
already delivered stay valid.
"""
from django.db import transaction

from . import authz, policy, security_audit, step_up
from .api import Result, operation
from .errors import conflict, invalid
from .models import Advertiser, AdvertiserEnforcement
from .present import advertiser_view
from .validation import code_text, parse, uuid_text, version

S, A = Advertiser.State, AdvertiserEnforcement.Action
COMMAND = {"advertiser_id": (uuid_text, True), "version": (version, True), "reason_code": (code_text, True)}
# action -> the advertiser states it may start from; restore's target depends on the verification outcome.
FROM = {
    A.SUSPEND: {S.PENDING_VERIFICATION, S.VERIFIED, S.RESTRICTED},
    A.RESTORE: {S.RESTRICTED, S.SUSPENDED},
}
KINDS = {A.SUSPEND: "advertising.advertiser_suspended",
         A.RESTORE: "advertising.advertiser_restored"}


def _target(action, advertiser):
    if action == A.SUSPEND:
        return S.SUSPENDED
    return S.VERIFIED if advertiser.verification_state == "approved" else S.PENDING_VERIFICATION


def _enforce(ctx, data, action, purpose):
    fields = parse(data, COMMAND)
    if fields["reason_code"] not in policy.vocabulary("enforcement_reason_codes"):
        raise invalid()
    step_up.require(ctx, purpose, fields["advertiser_id"], data)
    with transaction.atomic():
        advertiser = authz.lock_advertiser(fields["advertiser_id"])
        if authz.ever_member(ctx.actor_id, advertiser.id):  # staff never act on an advertiser they belonged to
            raise conflict("reviewer_conflict", "You are or were a member of this advertiser")
        if advertiser.state not in FROM[action]:
            raise conflict("state_conflict", "The advertiser's state does not allow this")
        if advertiser.version != fields["version"]:
            raise conflict("stale_version", "The advertiser changed; reload and retry")
        if action == A.RESTORE:
            last = advertiser.enforcement.exclude(action=A.RESTORE).order_by("-created_at", "-id").first()
            if last is not None and last.actor_account_id == ctx.actor_id:
                raise conflict("separation_of_duties", "Another staff member must restore this advertiser")
        before, after = advertiser.state, _target(action, advertiser)
        advertiser.state = after
        advertiser.version += 1
        advertiser.save(update_fields=["state", "version"])
        AdvertiserEnforcement.objects.create(advertiser=advertiser, action=action, actor_account_id=ctx.actor_id,
                                            reason_code=fields["reason_code"], from_state=before, to_state=after)
        security_audit.record(KINDS[action], ctx.actor_id, "advertiser", advertiser.id)
    return Result(202, advertiser_view(advertiser, None))


@operation("advertiser_suspend", roles=authz.STAFF, mfa=True, verified_email=True, idempotent=True, budget="admin")
def advertiser_suspend(ctx, data):
    return _enforce(ctx, data, A.SUSPEND, "p2_post_admin_advertisers_id_suspend")


@operation("advertiser_restore", roles=authz.STAFF, mfa=True, verified_email=True, idempotent=True, budget="admin")
def advertiser_restore(ctx, data):
    return _enforce(ctx, data, A.RESTORE, "p2_post_admin_advertisers_id_restore")
