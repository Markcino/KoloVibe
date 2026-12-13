"""E2c: event cancellation by the organizer, and event suspension, restoration and cancellation by staff.

Every action here is a step-up operation (DOC-205 x-operation-policy.step_up, Decision G). Until Identity issues
Events proofs, the Gateway attests none and each one fails closed with 403 step_up_required. All four need the
event's current `version` and a reason code from the reviewed policy file: DR-EV-26 for the organizer's
cancellation, DR-EV-13 (`enforcement_reason_codes`) for staff. Each action is recorded append-only.

- Organizer cancel: owner only. An event in review must be withdrawn first. A suspended event can be cancelled
  only by staff, so a team cannot use cancellation to end a suspension.
- Staff suspend: an approved or published event. Staff who are or were members of the organizer cannot act on it.
- Staff restore: a different person from the one who suspended. It returns the event to `published` only when it
  was published, the organizer is still verified and the start is still in the future; otherwise to `approved`.
- Staff cancel: any event that is not already cancelled or completed.

Cancelling an event, by the team or by staff, revokes its issued tickets and creates, for every paid order, one
automatic full refund including the fee in the same transaction (DEC-P2-27 O2; service/refunds.py). It is idempotent
(one cancellation refund per order, a database rule) and it never settles money: Finance does, from its own records.
"""
from django.db import transaction
from django.utils import timezone

from . import authz, discovery, policy, refunds, security_audit, step_up
from .api import Result, operation
from .drafts import ORGANIZER, _event, _event_view, _latest
from .errors import conflict, invalid, not_found
from .models import Event, EventEnforcement, EventRevision, Organizer
from .validation import code_text, instant, parse, uuid_text, version

E, R, A, SIDE = Event.State, EventRevision.State, EventEnforcement.Action, EventEnforcement.Side
COMMAND = {"event_id": (uuid_text, True), "version": (version, True), "reason_code": (code_text, True)}
TEAM_CANCELLABLE = {E.DRAFT, E.CHANGES_REQUESTED, E.APPROVED, E.PUBLISHED, E.UNPUBLISHED}
FINAL = {E.CANCELLED, E.COMPLETED}
STAFF_FROM = {A.SUSPEND: {E.APPROVED, E.PUBLISHED}, A.RESTORE: {E.SUSPENDED}}
KINDS = {(SIDE.TEAM, A.CANCEL): "events.event_cancelled", (SIDE.STAFF, A.CANCEL): "events.event_cancelled_by_staff",
         (SIDE.STAFF, A.SUSPEND): "events.event_suspended", (SIDE.STAFF, A.RESTORE): "events.event_restored"}


def _apply(ctx, event, organizer, side, action, reason_code, target):
    before = event.state
    event.state = target
    event.version += 1
    event.save(update_fields=["state", "version"])
    if target == E.CANCELLED:  # a cancelled event leaves the review queue; its open revision is never decided
        event.revisions.filter(state__in=(R.SUBMITTED, R.CLAIMED)).update(state=R.SUPERSEDED,
                                                                          claimed_by_account_id=None)
    discovery.refresh(event)  # only a restore to published keeps a public listing
    if target == E.CANCELLED:
        refunds.refund_cancelled_event(event, ctx.actor_id, timezone.now())
    EventEnforcement.objects.create(event=event, action=action, side=side, actor_account_id=ctx.actor_id,
                                    reason_code=reason_code, from_state=before, to_state=target)
    security_audit.record(KINDS[side, action], ctx.actor_id, "organizer", organizer.id)
    return Result(202, _event_view(event))


def _check_version(event, fields):
    if event.version != fields["version"]:
        raise conflict("stale_version", "The event changed; reload and retry")


# ---- organizer team -------------------------------------------------------------------------------------------------
@operation("event_cancel", roles=authz.CUSTOMER, idempotent=True, budget="edit", member_roles=(authz.OWNER,))
def event_cancel(ctx, data):
    fields = parse(data, {**ORGANIZER, **COMMAND})
    if fields["reason_code"] not in policy.vocabulary("event_cancellation_reason_codes"):
        raise invalid()
    step_up.require(ctx, "p2_post_organizers_id_events_event_cancel", fields["event_id"], data)
    with transaction.atomic():
        organizer = authz.lock_organizer(fields["organizer_id"])
        authz.require_member(ctx.actor_id, organizer.id, (authz.OWNER,))
        if organizer.state == Organizer.State.CLOSED:
            raise conflict("organizer_closed", "The organizer's state does not allow this")
        event = _event(organizer, fields["event_id"], lock=True)
        _check_version(event, fields)
        if event.state == E.IN_REVIEW:
            raise conflict("state_conflict", "Withdraw the event from review before cancelling it")
        if event.state not in TEAM_CANCELLABLE:
            raise conflict("state_conflict", "The event's state does not allow cancellation")
        return _apply(ctx, event, organizer, SIDE.TEAM, A.CANCEL, fields["reason_code"], E.CANCELLED)


# ---- staff ----------------------------------------------------------------------------------------------------------
def _restored_state(event, organizer):
    """Back to published only if it was published and still may be; otherwise approved (re-publish is the team's)."""
    last = event.enforcement.filter(action=A.SUSPEND).order_by("-created_at", "-id").first()
    if last is None or last.from_state != E.PUBLISHED or organizer.state != Organizer.State.VERIFIED:
        return E.APPROVED
    if instant(_latest(event).candidate["starts_at"]) <= timezone.now():
        return E.APPROVED
    return E.PUBLISHED


def _staff(ctx, data, action, purpose):
    fields = parse(data, COMMAND)
    if fields["reason_code"] not in policy.vocabulary("enforcement_reason_codes"):
        raise invalid()
    step_up.require(ctx, purpose, fields["event_id"], data)
    with transaction.atomic():
        found = Event.objects.filter(pk=fields["event_id"]).values_list("organizer_id", flat=True).first()
        if found is None:
            raise not_found()
        organizer = authz.lock_organizer(found)
        event = Event.objects.select_for_update().get(pk=fields["event_id"])
        if authz.ever_member(ctx.actor_id, organizer.id):  # staff never act on an organizer they belonged to
            raise conflict("reviewer_conflict", "You are or were a member of this organizer")
        _check_version(event, fields)
        if action == A.CANCEL:
            if event.state in FINAL:
                raise conflict("state_conflict", "The event is already cancelled or completed")
            target = E.CANCELLED
        else:
            if event.state not in STAFF_FROM[action]:
                raise conflict("state_conflict", "The event's state does not allow this")
            if action == A.RESTORE:
                last = event.enforcement.filter(action=A.SUSPEND).order_by("-created_at", "-id").first()
                if last is not None and last.actor_account_id == ctx.actor_id:
                    raise conflict("separation_of_duties", "Another staff member must restore this event")
                target = _restored_state(event, organizer)
            else:
                target = E.SUSPENDED
        return _apply(ctx, event, organizer, SIDE.STAFF, action, fields["reason_code"], target)


@operation("event_suspend", roles=authz.STAFF, mfa=True, verified_email=True, idempotent=True, budget="admin")
def event_suspend(ctx, data):
    return _staff(ctx, data, A.SUSPEND, "p2_post_admin_events_id_suspend")


@operation("event_restore", roles=authz.STAFF, mfa=True, verified_email=True, idempotent=True, budget="admin")
def event_restore(ctx, data):
    return _staff(ctx, data, A.RESTORE, "p2_post_admin_events_id_restore")


@operation("event_staff_cancel", roles=authz.STAFF, mfa=True, verified_email=True, idempotent=True, budget="admin")
def event_staff_cancel(ctx, data):
    return _staff(ctx, data, A.CANCEL, "p2_post_admin_events_id_cancel")
