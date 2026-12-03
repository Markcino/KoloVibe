"""AD E1: advertiser registration, profile, team, invitations and closure (AD-R-001, 002, 005, 006).

Every state change and its audit evidence commit in one transaction. Policy values come from policy.py and fail
closed. Step-up operations (member role change and removal, closure) fail closed until Identity issues proofs.
"""
import hashlib
import hmac
import secrets

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import authz, limits, policy, security_audit, step_up
from .api import Result, operation
from .campaigns import OPEN as OPEN_CAMPAIGNS
from .errors import ApiError, conflict, invalid, not_found
from .models import Advertiser, AdvertiserInvitation
from .present import invitation_receipt, member_view, advertiser_view, page
from .validation import PAGE, choice, clean_text, code_text, instant, page_params, parse, uuid_text, version

CUSTOMER = authz.CUSTOMER
OWNER, MANAGER, ANALYST = authz.OWNER, authz.MANAGER, authz.ANALYST
State = Advertiser.State
PROFILE = {"display_name": (lambda v: clean_text(v, 1, 160), True),
           "description": (lambda v: clean_text(v, 0, 3000, multiline=True), False)}
ADVERTISER = {"advertiser_id": (uuid_text, True)}


def _digest(code):
    return hmac.new(settings.SECRET_KEY.encode(), ("advertiser-invite:" + code).encode(), hashlib.sha256).hexdigest()


def _refuse_if(advertiser, *states):
    if advertiser.state in states:
        raise conflict("advertiser_" + advertiser.state, "The advertiser's state does not allow this")


def _pending_invitations(advertiser, now):
    return advertiser.invitations.filter(redeemed_at__isnull=True, revoked_at__isnull=True, expires_at__gt=now)


@operation("advertiser_register", roles=CUSTOMER, verified_email=True, idempotent=True, budget="register")
def advertiser_register(ctx, data):
    fields = parse(data, PROFILE)
    limit = policy.value("max_open_advertisers_per_account")
    with transaction.atomic():
        # AD-R-001: only an administrator's advertiser_registration grant entitles registration.
        if not authz.has_grant(ctx.actor_id, "advertiser_registration"):
            raise ApiError(403, "Advertiser registration needs an administrator grant", "registration_grant_required")
        if authz.holds_reviewer_grant(ctx.actor_id):
            raise conflict("reviewer_conflict", "Reviewers cannot hold advertiser memberships")
        open_count = Advertiser.objects.filter(created_by_account_id=ctx.actor_id).exclude(state=State.CLOSED).count()
        if open_count >= limit:
            raise conflict("advertiser_limit", "Advertiser limit reached")
        advertiser = Advertiser.objects.create(created_by_account_id=ctx.actor_id, **fields)
        authz.grant_membership(advertiser, ctx.actor_id, OWNER, ctx.actor_id)
        security_audit.record("advertising.advertiser_registered", ctx.actor_id, "advertiser", advertiser.id)
        security_audit.record("advertising.membership_granted", ctx.actor_id, "advertiser", advertiser.id)
    return Result(202, advertiser_view(advertiser, OWNER))


@operation("advertiser_list_mine", roles=CUSTOMER, budget="read")
def advertiser_list_mine(ctx, data):
    cursor, limit = page_params(parse(data, PAGE), limits.PAGE_SIZE)
    query = authz.memberships_of(ctx.actor_id).order_by("id")
    if cursor is not None:
        query = query.filter(id__gt=cursor)
    rows = list(query[:limit + 1])
    body = page(rows, limit, lambda m: advertiser_view(m.advertiser, m.role))
    return Result(200, body)


@operation("advertiser_get", roles=CUSTOMER, budget="read", member_roles=authz.ANY)
def advertiser_get(ctx, data):
    fields = parse(data, ADVERTISER)
    advertiser, membership = authz.require_member(ctx.actor_id, fields["advertiser_id"], authz.ANY)
    return Result(200, advertiser_view(advertiser, membership.role))


@operation("advertiser_update", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=authz.OWNER_OR_MANAGER)
def advertiser_update(ctx, data):
    fields = parse(data, {**ADVERTISER, **PROFILE})
    with transaction.atomic():
        advertiser = authz.lock_advertiser(fields["advertiser_id"])
        _, membership = authz.require_member(ctx.actor_id, advertiser.id, authz.OWNER_OR_MANAGER)
        _refuse_if(advertiser, State.CLOSED, State.SUSPENDED)
        advertiser.display_name = fields["display_name"]
        advertiser.description = fields.get("description", advertiser.description)
        advertiser.version += 1
        advertiser.save(update_fields=["display_name", "description", "version"])
        security_audit.record("advertising.advertiser_updated", ctx.actor_id, "advertiser", advertiser.id)
    return Result(200, advertiser_view(advertiser, membership.role))


@operation("member_list", roles=CUSTOMER, budget="read", member_roles=authz.OWNER_OR_MANAGER)
def member_list(ctx, data):
    fields = parse(data, {**ADVERTISER, **PAGE})
    cursor, limit = page_params(fields, limits.PAGE_SIZE)
    advertiser, _ = authz.require_member(ctx.actor_id, fields["advertiser_id"], authz.OWNER_OR_MANAGER)
    query = authz.members_of(advertiser).order_by("id")
    if cursor is not None:
        query = query.filter(id__gt=cursor)
    return Result(200, page(list(query[:limit + 1]), limit, member_view))


@operation("invitation_create", roles=CUSTOMER, idempotent=True, budget="invite", member_roles=(OWNER,),
           secret_once=True)
def invitation_create(ctx, data):
    fields = parse(data, {**ADVERTISER, "role": (choice(MANAGER, ANALYST), True), "expires_at": (instant, False)})
    ttl = policy.invitation_ttl()
    max_members = policy.value("max_active_members_per_advertiser")
    max_pending = policy.value("max_pending_invitations_per_advertiser")
    now = timezone.now()
    expires_at = fields.get("expires_at", now + ttl)
    if not now < expires_at <= now + ttl:
        raise invalid()
    with transaction.atomic():
        advertiser = authz.lock_advertiser(fields["advertiser_id"])
        authz.require_member(ctx.actor_id, advertiser.id, (OWNER,))
        _refuse_if(advertiser, State.CLOSED, State.SUSPENDED)
        pending = _pending_invitations(advertiser, now).count()
        if pending >= max_pending or pending + authz.members_of(advertiser).count() >= max_members:
            raise conflict("team_limit", "Team limit reached")
        code = secrets.token_urlsafe(32)
        invitation = AdvertiserInvitation.objects.create(
            advertiser=advertiser, role=fields["role"], code_digest=_digest(code),
            created_by_account_id=ctx.actor_id, expires_at=expires_at)
        security_audit.record("advertising.invitation_created", ctx.actor_id, "advertiser", advertiser.id)
    # The code is returned once and is never stored or replayed; a lost code needs a new invitation.
    return Result(202, invitation_receipt(invitation), secret={"code": code})


@operation("invitation_revoke", roles=CUSTOMER, idempotent=True, member_roles=(OWNER,))
def invitation_revoke(ctx, data):
    fields = parse(data, {**ADVERTISER, "invitation_id": (uuid_text, True)})
    with transaction.atomic():
        advertiser, _ = authz.require_member(ctx.actor_id, fields["advertiser_id"], (OWNER,))
        invitation = advertiser.invitations.select_for_update().filter(pk=fields["invitation_id"]).first()
        if invitation is None:
            raise not_found()
        if invitation.redeemed_at is not None:
            raise conflict("invitation_redeemed", "Invitation already redeemed")
        if invitation.revoked_at is None:
            invitation.revoked_at = timezone.now()
            invitation.save(update_fields=["revoked_at"])
            security_audit.record("advertising.invitation_revoked", ctx.actor_id, "advertiser", advertiser.id)
    return Result(204, None)


@operation("invitation_redeem", roles=CUSTOMER, verified_email=True, idempotent=True, budget="redeem")
def invitation_redeem(ctx, data):
    fields = parse(data, {"code": (lambda v: clean_text(v, 1, 256), True)})
    now = timezone.now()
    with transaction.atomic():
        invitation = AdvertiserInvitation.objects.select_for_update().filter(code_digest=_digest(fields["code"])).first()
        # One answer for unknown, used, revoked and expired codes: nothing is learned by guessing.
        if invitation is None or invitation.redeemed_at or invitation.revoked_at or invitation.expires_at <= now:
            raise ApiError(404, "Invitation unavailable", "invitation_unavailable")
        advertiser = authz.lock_advertiser(invitation.advertiser_id)
        if advertiser.state in (State.CLOSED, State.SUSPENDED):
            raise ApiError(404, "Invitation unavailable", "invitation_unavailable")
        if authz.holds_reviewer_grant(ctx.actor_id):
            raise conflict("reviewer_conflict", "Reviewers cannot hold advertiser memberships")
        if authz.is_member(ctx.actor_id, advertiser.id):
            raise conflict("already_member", "Already a member of this advertiser")
        if authz.members_of(advertiser).count() >= policy.value("max_active_members_per_advertiser"):
            raise conflict("team_limit", "Team limit reached")
        membership = authz.grant_membership(advertiser, ctx.actor_id, invitation.role, invitation.created_by_account_id)
        invitation.redeemed_by_account_id, invitation.redeemed_at = ctx.actor_id, now
        invitation.save(update_fields=["redeemed_by_account_id", "redeemed_at"])
        security_audit.record("advertising.invitation_redeemed", ctx.actor_id, "advertiser", advertiser.id)
        security_audit.record("advertising.membership_granted", ctx.actor_id, "advertiser", advertiser.id)
    return Result(202, member_view(membership))


def _target(advertiser, member_id):
    target = authz.members_of(advertiser).select_for_update().filter(pk=member_id).first()
    if target is None:
        raise not_found()
    return target


def _keep_an_owner(advertiser, target):
    if target.role == OWNER and authz.members_of(advertiser).filter(role=OWNER).count() <= 1:
        raise conflict("last_owner", "An advertiser must keep at least one owner")


@operation("member_update", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=(OWNER,))
def member_update(ctx, data):
    fields = parse(data, {**ADVERTISER, "member_id": (uuid_text, True),
                          "role": (choice(OWNER, MANAGER, ANALYST), True), "version": (version, True)})
    authz.require_member(ctx.actor_id, fields["advertiser_id"], (OWNER,))
    step_up.require(ctx, "p2_patch_advertisers_id_members_member", fields["advertiser_id"], data)
    with transaction.atomic():
        advertiser = authz.lock_advertiser(fields["advertiser_id"])
        _refuse_if(advertiser, State.CLOSED)
        target = _target(advertiser, fields["member_id"])
        if target.version != fields["version"]:
            raise conflict("stale_version", "The member changed; reload and retry")
        if target.role != fields["role"]:
            if fields["role"] != OWNER:
                _keep_an_owner(advertiser, target)
            target.role = fields["role"]
            target.version += 1
            target.save(update_fields=["role", "version"])
            security_audit.record("advertising.membership_role_changed", ctx.actor_id, "advertiser", advertiser.id)
    return Result(200, member_view(target))


@operation("member_remove", roles=CUSTOMER, idempotent=True, member_roles=(OWNER,))
def member_remove(ctx, data):
    fields = parse(data, {**ADVERTISER, "member_id": (uuid_text, True)})
    authz.require_member(ctx.actor_id, fields["advertiser_id"], (OWNER,))
    step_up.require(ctx, "p2_delete_advertisers_id_members_member", fields["advertiser_id"], data)
    with transaction.atomic():
        advertiser = authz.lock_advertiser(fields["advertiser_id"])
        target = _target(advertiser, fields["member_id"])
        _keep_an_owner(advertiser, target)
        authz.remove_membership(target)
        security_audit.record("advertising.membership_removed", ctx.actor_id, "advertiser", advertiser.id)
    return Result(204, None)


@operation("advertiser_close", roles=CUSTOMER, idempotent=True, member_roles=(OWNER,))
def advertiser_close(ctx, data):
    """Owner closes the advertiser. A suspended advertiser cannot close itself out of enforcement (AD-R-002, 006).

    Closure is refused while any campaign is in review, approved or beyond (OPEN_CAMPAIGNS); drafts may remain.
    Billing does not exist yet; when it does, closure must also refuse open invoices.
    """
    fields = parse(data, {**ADVERTISER, "version": (version, True), "reason_code": (code_text, False)})
    authz.require_member(ctx.actor_id, fields["advertiser_id"], (OWNER,))
    step_up.require(ctx, "p2_post_advertisers_id_close", fields["advertiser_id"], data)
    now = timezone.now()
    with transaction.atomic():
        advertiser = authz.lock_advertiser(fields["advertiser_id"])
        _refuse_if(advertiser, State.CLOSED, State.SUSPENDED)
        if advertiser.version != fields["version"]:
            raise conflict("stale_version", "The advertiser changed; reload and retry")
        if advertiser.campaigns.filter(state__in=OPEN_CAMPAIGNS).exists():
            raise conflict("campaigns_open", "Cancel or finish the advertiser's campaigns first")
        _pending_invitations(advertiser, now).update(revoked_at=now)
        advertiser.state, advertiser.closed_at = State.CLOSED, now
        advertiser.version += 1
        advertiser.save(update_fields=["state", "closed_at", "version"])
        security_audit.record("advertising.advertiser_closed", ctx.actor_id, "advertiser", advertiser.id)
    return Result(202, advertiser_view(advertiser, OWNER))
