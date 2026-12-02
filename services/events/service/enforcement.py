"""E1b: organizer restriction, suspension and restoration by staff (EV-R-007; DR-EV-13).

Moderator or administrator, MFA, verified email and step-up bound to the action (DOC-205). Until Identity issues
Events proofs these three operations fail closed with 403 step_up_required. Reason codes come only from the reviewed
policy file. Separation of duties: the person who restores is never the one who restricted or suspended
(DOC-205 organizer lifecycle). Suspension never cancels anything by itself: tickets, sales and refunds belong to
later slices, and cancellation is always a separate, explicit decision (DR-EV-13 recommendation).
"""
from django.db import transaction

from . import authz, policy, security_audit, step_up
from .api import Result, operation
from .errors import conflict, invalid
from .models import Organizer, OrganizerEnforcement
from .present import organizer_view
from .validation import code_text, parse, uuid_text, version

S, A = Organizer.State, OrganizerEnforcement.Action
COMMAND = {"organizer_id": (uuid_text, True), "version": (version, True), "reason_code": (code_text, True)}
# action -> the organizer states it may start from; restore's target depends on the verification outcome.
FROM = {
    A.RESTRICT: {S.PENDING_VERIFICATION, S.VERIFIED},
    A.SUSPEND: {S.PENDING_VERIFICATION, S.VERIFIED, S.RESTRICTED},
    A.RESTORE: {S.RESTRICTED, S.SUSPENDED},
}
KINDS = {A.RESTRICT: "events.organizer_restricted", A.SUSPEND: "events.organizer_suspended",
         A.RESTORE: "events.organizer_restored"}


def _target(action, organizer):
    if action == A.RESTRICT:
        return S.RESTRICTED
    if action == A.SUSPEND:
        return S.SUSPENDED
    return S.VERIFIED if organizer.verification_state == "approved" else S.PENDING_VERIFICATION


def _enforce(ctx, data, action, purpose):
    fields = parse(data, COMMAND)
    if fields["reason_code"] not in policy.vocabulary("enforcement_reason_codes"):
        raise invalid()
    step_up.require(ctx, purpose, fields["organizer_id"], data)
    with transaction.atomic():
        organizer = authz.lock_organizer(fields["organizer_id"])
        if authz.ever_member(ctx.actor_id, organizer.id):  # staff never act on an organizer they belonged to
            raise conflict("reviewer_conflict", "You are or were a member of this organizer")
        if organizer.state not in FROM[action]:
            raise conflict("state_conflict", "The organizer's state does not allow this")
        if organizer.version != fields["version"]:
            raise conflict("stale_version", "The organizer changed; reload and retry")
        if action == A.RESTORE:
            last = organizer.enforcement.exclude(action=A.RESTORE).order_by("-created_at", "-id").first()
            if last is not None and last.actor_account_id == ctx.actor_id:
                raise conflict("separation_of_duties", "Another staff member must restore this organizer")
        before, after = organizer.state, _target(action, organizer)
        organizer.state = after
        organizer.version += 1
        organizer.save(update_fields=["state", "version"])
        OrganizerEnforcement.objects.create(organizer=organizer, action=action, actor_account_id=ctx.actor_id,
                                            reason_code=fields["reason_code"], from_state=before, to_state=after)
        security_audit.record(KINDS[action], ctx.actor_id, "organizer", organizer.id)
    return Result(202, organizer_view(organizer, None))


@operation("organizer_restrict", roles=authz.STAFF, mfa=True, verified_email=True, idempotent=True, budget="admin")
def organizer_restrict(ctx, data):
    return _enforce(ctx, data, A.RESTRICT, "p2_post_admin_organizers_id_restrict")


@operation("organizer_suspend", roles=authz.STAFF, mfa=True, verified_email=True, idempotent=True, budget="admin")
def organizer_suspend(ctx, data):
    return _enforce(ctx, data, A.SUSPEND, "p2_post_admin_organizers_id_suspend")


@operation("organizer_restore", roles=authz.STAFF, mfa=True, verified_email=True, idempotent=True, budget="admin")
def organizer_restore(ctx, data):
    return _enforce(ctx, data, A.RESTORE, "p2_post_admin_organizers_id_restore")
