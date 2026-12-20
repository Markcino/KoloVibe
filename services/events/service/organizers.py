"""E1a: organizer registration, profile, team, invitations and closure (EV-R-001, 002, 005, 006).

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
from .errors import ApiError, conflict, invalid, not_found
from .models import Organizer, OrganizerInvitation
from .present import invitation_receipt, member_view, organizer_view, page
from .validation import PAGE, choice, clean_text, code_text, instant, page_params, parse, uuid_text, version

CUSTOMER = authz.CUSTOMER
OWNER, MANAGER, CHECKIN = authz.OWNER, authz.MANAGER, authz.CHECKIN
State = Organizer.State
PROFILE = {"display_name": (lambda v: clean_text(v, 1, 160), True),
           "description": (lambda v: clean_text(v, 0, 3000, multiline=True), False)}
ORGANIZER = {"organizer_id": (uuid_text, True)}


def _digest(code):
    return hmac.new(settings.SECRET_KEY.encode(), ("organizer-invite:" + code).encode(), hashlib.sha256).hexdigest()


def _refuse_if(organizer, *states):
    if organizer.state in states:
        raise conflict("organizer_" + organizer.state, "The organizer's state does not allow this")


def _pending_invitations(organizer, now):
    return organizer.invitations.filter(redeemed_at__isnull=True, revoked_at__isnull=True, expires_at__gt=now)


@operation("organizer_register", roles=CUSTOMER, verified_email=True, idempotent=True, budget="register")
def organizer_register(ctx, data):
    fields = parse(data, PROFILE)
    limit = policy.value("max_open_organizers_per_account")
    with transaction.atomic():
        # EV-R-001 / DR-EV-10: only an administrator's organizer_registration grant entitles registration.
        if not authz.has_grant(ctx.actor_id, "organizer_registration"):
            raise ApiError(403, "Organizer registration needs an administrator grant", "registration_grant_required")
        open_count = Organizer.objects.filter(created_by_account_id=ctx.actor_id).exclude(state=State.CLOSED).count()
        if open_count >= limit:
            raise conflict("organizer_limit", "Organizer limit reached")
        organizer = Organizer.objects.create(created_by_account_id=ctx.actor_id, **fields)
        authz.grant_membership(organizer, ctx.actor_id, OWNER, ctx.actor_id)
        security_audit.record("events.organizer_registered", ctx.actor_id, "organizer", organizer.id)
        security_audit.record("events.membership_granted", ctx.actor_id, "organizer", organizer.id)
    return Result(202, organizer_view(organizer, OWNER))


@operation("organizer_list_mine", roles=CUSTOMER, budget="read")
def organizer_list_mine(ctx, data):
    cursor, limit = page_params(parse(data, PAGE), limits.PAGE_SIZE)
    query = authz.memberships_of(ctx.actor_id).order_by("id")
    if cursor is not None:
        query = query.filter(id__gt=cursor)
    rows = list(query[:limit + 1])
    body = page(rows, limit, lambda m: organizer_view(m.organizer, m.role))
    return Result(200, body)


@operation("organizer_get", roles=CUSTOMER, budget="read", member_roles=authz.OWNER_OR_MANAGER)
def organizer_get(ctx, data):
    fields = parse(data, ORGANIZER)
    organizer, membership = authz.require_member(ctx.actor_id, fields["organizer_id"], authz.OWNER_OR_MANAGER)
    return Result(200, organizer_view(organizer, membership.role))


@operation("organizer_update", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=authz.OWNER_OR_MANAGER)
def organizer_update(ctx, data):
    fields = parse(data, {**ORGANIZER, **PROFILE})
    with transaction.atomic():
        organizer = authz.lock_organizer(fields["organizer_id"])
        _, membership = authz.require_member(ctx.actor_id, organizer.id, authz.OWNER_OR_MANAGER)
        _refuse_if(organizer, State.CLOSED, State.SUSPENDED)
        organizer.display_name = fields["display_name"]
        organizer.description = fields.get("description", organizer.description)
        organizer.version += 1
        organizer.save(update_fields=["display_name", "description", "version"])
        security_audit.record("events.organizer_updated", ctx.actor_id, "organizer", organizer.id)
    return Result(200, organizer_view(organizer, membership.role))


@operation("organizer_dashboard", roles=CUSTOMER, budget="read", member_roles=authz.OWNER_OR_MANAGER)
def organizer_dashboard(ctx, data):
    """Counts this slice can state truthfully. Event, sales and refund counts arrive with their slices."""
    fields = parse(data, ORGANIZER)
    organizer, _ = authz.require_member(ctx.actor_id, fields["organizer_id"], authz.OWNER_OR_MANAGER)
    now = timezone.now()
    members = authz.members_of(organizer)
    counts = {f"members_{role}": members.filter(role=role).count() for role in authz.ANY}
    counts["invitations_pending"] = _pending_invitations(organizer, now).count()
    return Result(200, {"as_of": now.isoformat(), "counts": counts})


@operation("member_list", roles=CUSTOMER, budget="read", member_roles=authz.OWNER_OR_MANAGER)
def member_list(ctx, data):
    fields = parse(data, {**ORGANIZER, **PAGE})
    cursor, limit = page_params(fields, limits.PAGE_SIZE)
    organizer, _ = authz.require_member(ctx.actor_id, fields["organizer_id"], authz.OWNER_OR_MANAGER)
    query = authz.members_of(organizer).order_by("id")
    if cursor is not None:
        query = query.filter(id__gt=cursor)
    return Result(200, page(list(query[:limit + 1]), limit, member_view))


@operation("invitation_create", roles=CUSTOMER, idempotent=True, budget="invite", member_roles=(OWNER,),
           secret_once=True)
def invitation_create(ctx, data):
    fields = parse(data, {**ORGANIZER, "role": (choice(MANAGER, CHECKIN), True), "expires_at": (instant, False)})
    ttl = policy.invitation_ttl()
    max_members = policy.value("max_active_members_per_organizer")
    max_pending = policy.value("max_pending_invitations_per_organizer")
    now = timezone.now()
    expires_at = fields.get("expires_at", now + ttl)
    if not now < expires_at <= now + ttl:
        raise invalid()
    with transaction.atomic():
        organizer = authz.lock_organizer(fields["organizer_id"])
        authz.require_member(ctx.actor_id, organizer.id, (OWNER,))
        _refuse_if(organizer, State.CLOSED, State.SUSPENDED)
        pending = _pending_invitations(organizer, now).count()
        if pending >= max_pending or pending + authz.members_of(organizer).count() >= max_members:
            raise conflict("team_limit", "Team limit reached")
        code = secrets.token_urlsafe(32)
        invitation = OrganizerInvitation.objects.create(
            organizer=organizer, role=fields["role"], code_digest=_digest(code),
            created_by_account_id=ctx.actor_id, expires_at=expires_at)
        security_audit.record("events.invitation_created", ctx.actor_id, "organizer", organizer.id)
    # The code is returned once and is never stored or replayed; a lost code needs a new invitation.
    return Result(202, invitation_receipt(invitation), secret={"code": code})


@operation("invitation_revoke", roles=CUSTOMER, idempotent=True, member_roles=(OWNER,))
def invitation_revoke(ctx, data):
    fields = parse(data, {**ORGANIZER, "invitation_id": (uuid_text, True)})
    with transaction.atomic():
        organizer, _ = authz.require_member(ctx.actor_id, fields["organizer_id"], (OWNER,))
        invitation = organizer.invitations.select_for_update().filter(pk=fields["invitation_id"]).first()
        if invitation is None:
            raise not_found()
        if invitation.redeemed_at is not None:
            raise conflict("invitation_redeemed", "Invitation already redeemed")
        if invitation.revoked_at is None:
            invitation.revoked_at = timezone.now()
            invitation.save(update_fields=["revoked_at"])
            security_audit.record("events.invitation_revoked", ctx.actor_id, "organizer", organizer.id)
    return Result(204, None)


@operation("invitation_redeem", roles=CUSTOMER, verified_email=True, idempotent=True, budget="redeem")
def invitation_redeem(ctx, data):
    # The optional display name is the member's own choice of what their team sees (no Identity profile read).
    fields = parse(data, {"code": (lambda v: clean_text(v, 1, 256), True),
                          "display_name": (lambda v: clean_text(v, 1, 80), False)})
    now = timezone.now()
    with transaction.atomic():
        invitation = OrganizerInvitation.objects.select_for_update().filter(code_digest=_digest(fields["code"])).first()
        # One answer for unknown, used, revoked and expired codes: nothing is learned by guessing.
        if invitation is None or invitation.redeemed_at or invitation.revoked_at or invitation.expires_at <= now:
            raise ApiError(404, "Invitation unavailable", "invitation_unavailable")
        organizer = authz.lock_organizer(invitation.organizer_id)
        if organizer.state in (State.CLOSED, State.SUSPENDED):
            raise ApiError(404, "Invitation unavailable", "invitation_unavailable")
        if authz.is_member(ctx.actor_id, organizer.id):
            raise conflict("already_member", "Already a member of this organizer")
        if authz.members_of(organizer).count() >= policy.value("max_active_members_per_organizer"):
            raise conflict("team_limit", "Team limit reached")
        membership = authz.grant_membership(organizer, ctx.actor_id, invitation.role, invitation.created_by_account_id)
        if fields.get("display_name"):
            membership.display_name = fields["display_name"]
            membership.save(update_fields=["display_name"])
        invitation.redeemed_by_account_id, invitation.redeemed_at = ctx.actor_id, now
        invitation.save(update_fields=["redeemed_by_account_id", "redeemed_at"])
        security_audit.record("events.invitation_redeemed", ctx.actor_id, "organizer", organizer.id)
        security_audit.record("events.membership_granted", ctx.actor_id, "organizer", organizer.id)
    return Result(202, member_view(membership))


def _target(organizer, member_id):
    target = authz.members_of(organizer).select_for_update().filter(pk=member_id).first()
    if target is None:
        raise not_found()
    return target


def _keep_an_owner(organizer, target):
    if target.role == OWNER and authz.members_of(organizer).filter(role=OWNER).count() <= 1:
        raise conflict("last_owner", "An organizer must keep at least one owner")


@operation("member_update", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=(OWNER,))
def member_update(ctx, data):
    fields = parse(data, {**ORGANIZER, "member_id": (uuid_text, True),
                          "role": (choice(OWNER, MANAGER, CHECKIN), True), "version": (version, True)})
    authz.require_member(ctx.actor_id, fields["organizer_id"], (OWNER,))
    step_up.require(ctx, "p2_patch_organizers_id_members_member", fields["organizer_id"], data)
    with transaction.atomic():
        organizer = authz.lock_organizer(fields["organizer_id"])
        _refuse_if(organizer, State.CLOSED)
        target = _target(organizer, fields["member_id"])
        if target.version != fields["version"]:
            raise conflict("stale_version", "The member changed; reload and retry")
        if target.role != fields["role"]:
            if fields["role"] != OWNER:
                _keep_an_owner(organizer, target)
            target.role = fields["role"]
            target.version += 1
            target.save(update_fields=["role", "version"])
            security_audit.record("events.membership_role_changed", ctx.actor_id, "organizer", organizer.id)
    return Result(200, member_view(target))


@operation("member_remove", roles=CUSTOMER, idempotent=True, member_roles=(OWNER,))
def member_remove(ctx, data):
    fields = parse(data, {**ORGANIZER, "member_id": (uuid_text, True)})
    authz.require_member(ctx.actor_id, fields["organizer_id"], (OWNER,))
    step_up.require(ctx, "p2_delete_organizers_id_members_member", fields["organizer_id"], data)
    with transaction.atomic():
        organizer = authz.lock_organizer(fields["organizer_id"])
        target = _target(organizer, fields["member_id"])
        _keep_an_owner(organizer, target)
        authz.remove_membership(target)
        security_audit.record("events.membership_removed", ctx.actor_id, "organizer", organizer.id)
    return Result(204, None)


@operation("organizer_close", roles=CUSTOMER, idempotent=True, member_roles=(OWNER,))
def organizer_close(ctx, data):
    """Owner closes the organizer. A suspended organizer cannot close itself out of enforcement (EV-R-007).

    No sales, orders or refunds exist before slices E4 to E5; when they do, closure must also refuse open ones.
    """
    fields = parse(data, {**ORGANIZER, "version": (version, True), "reason_code": (code_text, False)})
    authz.require_member(ctx.actor_id, fields["organizer_id"], (OWNER,))
    step_up.require(ctx, "p2_post_organizers_id_close", fields["organizer_id"], data)
    now = timezone.now()
    with transaction.atomic():
        organizer = authz.lock_organizer(fields["organizer_id"])
        _refuse_if(organizer, State.CLOSED, State.SUSPENDED)
        if organizer.version != fields["version"]:
            raise conflict("stale_version", "The organizer changed; reload and retry")
        _pending_invitations(organizer, now).update(revoked_at=now)
        organizer.state, organizer.closed_at = State.CLOSED, now
        organizer.version += 1
        organizer.save(update_fields=["state", "closed_at", "version"])
        security_audit.record("events.organizer_closed", ctx.actor_id, "organizer", organizer.id)
    return Result(202, organizer_view(organizer, OWNER))
