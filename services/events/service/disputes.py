"""Issue 319: ticket disputes, sandbox only (EV-R-065, EV-R-080 to EV-R-083; DR-EV-28 and DEC-P2-27 O2;
DEC-P2-30 P4).

- Open (DOC-205 p2_post_tickets_id_disputes); the buyer lists their own (p2_get_ticket_disputes, audit BE-05). The buyer disputes one of their own tickets with a reason code from the
  policy's `dispute_reason_codes` (P4: not_admitted, not_as_described, charged_incorrectly, other). Ids and codes only:
  no free text is taken, so nothing personal or abusive can be stored here. One open dispute per ticket (a database
  rule); a refunded ticket is final and cannot be disputed. Anyone else's ticket is 404.
- Review (DOC-205 /admin/disputes). Staff with MFA, a verified email and a `dispute_review` grant covering the
  organizer, never a current or past member of it and never the buyer; anyone else sees 404 (403 on the queue with no
  grant at all). Claim, then decide with an outcome from the policy's `dispute_outcomes` (O2: dismiss, refund,
  reinstate), citing the policy version (P4: events_refunds_2026_12), with step-up on the decision.
- Outcomes. `dismiss` closes it. `refund` opens a `dispute` refund of the ticket's price, waiting for the ordinary
  refund review (service/refunds.py): the dispute reviewer is its requester, so a second person approves the money,
  the threshold applies and Finance alone moves it (sandbox). `reinstate` makes a revoked ticket of a live event valid
  again with a new credential; any earlier credential stays invalid.
- Every step leaves Audit evidence (ids and codes). Events publishes no domain fact for a dispute: no consumer
  exists, and the refund it may open reaches Finance through the existing signed refund request path.
"""
from django.db import transaction
from django.utils import timezone

from . import authz, limits, policy, security_audit, step_up
from .api import Result, operation
from .errors import ApiError, conflict, invalid, not_found
from .models import EventsGrant, Order, RefundRequestTicket, Ticket, TicketDispute
from .present import page
from .refunds import refund_for_dispute
from .tickets import ADMITTING_EVENT
from .validation import PAGE, choice, code_text, page_params, parse, uuid_text, version

DS, TS, OUT = TicketDispute.State, Ticket.State, TicketDispute.Outcome
GRANT = EventsGrant.Kind.DISPUTE_REVIEW
OPEN = (DS.OPEN, DS.INVESTIGATING)
DISPUTABLE = (TS.ISSUED, TS.ADMITTED, TS.REVOKED)


# ---- views ----------------------------------------------------------------------------------------------------------
def own_view(dispute):
    """DOC-205 P2OwnCaseView for the buyer: never a reviewer's identity."""
    return {"id": str(dispute.id), "subject_type": "ticket", "subject_id": str(dispute.ticket_id),
            "state": dispute.state, "reason_code": dispute.reason_code, "outcome": dispute.outcome or None,
            "created_at": dispute.created_at.isoformat(), "version": dispute.version}


def staff_view(dispute):
    """DOC-205 P2CaseView for an entitled reviewer: ids, codes and the target date; never the buyer's identity."""
    return {"id": str(dispute.id), "subject_type": "ticket", "subject_id": str(dispute.ticket_id),
            "state": dispute.state, "reason_code": dispute.reason_code, "version": dispute.version,
            "claimed_by": str(dispute.claimed_by_account_id) if dispute.claimed_by_account_id else None,
            "created_at": dispute.created_at.isoformat(), "due_at": dispute.due_at.isoformat(),
            "outcome": dispute.outcome or None}


# ---- the buyer ------------------------------------------------------------------------------------------------------
@operation("ticket_dispute_open", roles=authz.CUSTOMER, idempotent=True, budget="edit")
def ticket_dispute_open(ctx, data):
    """Dispute one of the caller's own tickets."""
    fields = parse(data, {"ticket_id": (uuid_text, True), "reason_code": (code_text, True)})
    if fields["reason_code"] not in policy.vocabulary("dispute_reason_codes"):
        raise invalid()
    target = policy.dispute_target()  # fail closed before anything is written
    policy.dispute_outcomes()
    now = timezone.now()
    with transaction.atomic():
        found = Ticket.objects.filter(pk=fields["ticket_id"], account_id=ctx.actor_id).values_list(
            "order_id", flat=True).first()
        if found is None:
            raise not_found()
        order = Order.objects.select_for_update().filter(pk=found, account_id=ctx.actor_id).first()
        if order is None:
            raise not_found()
        ticket = Ticket.objects.select_for_update().filter(pk=fields["ticket_id"], order=order,
                                                           account_id=ctx.actor_id).first()
        if ticket is None:
            raise not_found()
        if ticket.state not in DISPUTABLE:
            raise conflict("state_conflict", "This ticket cannot be disputed")
        if TicketDispute.objects.filter(ticket=ticket, state__in=OPEN).exists():
            raise conflict("dispute_exists", "A dispute is already open for this ticket")
        dispute = TicketDispute.objects.create(
            ticket=ticket, order=order, event_id=ticket.event_id, organizer_id=order.organizer_id,
            account_id=ctx.actor_id, reason_code=fields["reason_code"], due_at=now + target, created_at=now)
        security_audit.record("events.dispute_opened", ctx.actor_id, "account", ctx.actor_id)
    return Result(202, own_view(dispute))


@operation("ticket_dispute_list", roles=authz.CUSTOMER, budget="read")
def ticket_dispute_list(ctx, data):
    """Audit BE-05 (DOC-205 p2_get_ticket_disputes): the caller's own disputes in id order (cursor pages), as P2OwnCaseView.
    Only disputes the caller opened about their own tickets; never a reviewer's identity."""
    fields = parse(data, PAGE)
    cursor, limit = page_params(fields, limits.PAGE_SIZE)
    query = TicketDispute.objects.filter(account_id=ctx.actor_id).order_by("id")
    if cursor is not None:
        query = query.filter(id__gt=cursor)
    return Result(200, page(list(query[:limit + 1]), limit, own_view))


# ---- staff review ---------------------------------------------------------------------------------------------------
def _reviewable(ctx, dispute_id, *, lock=False):
    """The dispute if the actor may review it; anything else looks exactly like an unknown dispute (404)."""
    query = TicketDispute.objects.filter(pk=dispute_id)
    if lock:
        query = query.select_for_update(of=("self",))
    dispute = query.first()
    if (dispute is None or ctx.actor_id == dispute.account_id
            or not authz.may_review(ctx.actor_id, GRANT, dispute.organizer_id, dispute.account_id)):
        raise not_found()
    return dispute


DISPUTE = {"dispute_id": (uuid_text, True)}


@operation("dispute_review_queue", roles=authz.STAFF, mfa=True, verified_email=True, budget="review")
def dispute_review_queue(ctx, data):
    fields = parse(data, {**PAGE, "assignment": (choice("me", "unclaimed"), False)})
    cursor, limit = page_params(fields, limits.PAGE_SIZE)
    everything, scopes = authz.review_scope(ctx.actor_id, GRANT)
    if not everything and not scopes:
        raise ApiError(403, "A dispute review grant is required", "review_grant_required")
    query = (TicketDispute.objects.filter(state__in=OPEN).exclude(account_id=ctx.actor_id)
             .exclude(organizer__memberships__account_id=ctx.actor_id).order_by("id"))
    if not everything:
        query = query.filter(organizer_id__in=scopes)
    if fields.get("assignment") == "me":
        query = query.filter(claimed_by_account_id=ctx.actor_id)
    elif fields.get("assignment") == "unclaimed":
        query = query.filter(claimed_by_account_id__isnull=True)
    if cursor is not None:
        query = query.filter(id__gt=cursor)
    rows = list(query.distinct()[:limit + 1])
    with transaction.atomic():
        security_audit.record("events.dispute_queue_read", ctx.actor_id, "account", ctx.actor_id)
    return Result(200, page(rows, limit, staff_view))


@operation("dispute_review_case", roles=authz.STAFF, mfa=True, verified_email=True, budget="review")
def dispute_review_case(ctx, data):
    fields = parse(data, DISPUTE)
    dispute = _reviewable(ctx, fields["dispute_id"])
    with transaction.atomic():
        security_audit.record("events.dispute_case_read", ctx.actor_id, "organizer", dispute.organizer_id)
    return Result(200, staff_view(dispute))


@operation("dispute_review_claim", roles=authz.STAFF, mfa=True, verified_email=True, idempotent=True,
           budget="review")
def dispute_review_claim(ctx, data):
    fields = parse(data, {**DISPUTE, "version": (version, True), "reason_code": (code_text, False)})
    with transaction.atomic():
        dispute = _reviewable(ctx, fields["dispute_id"], lock=True)
        if dispute.state != DS.OPEN or dispute.claimed_by_account_id is not None:
            raise conflict("state_conflict", "The dispute is not waiting for a reviewer")
        if dispute.version != fields["version"]:
            raise conflict("stale_version", "The dispute changed; reload and retry")
        dispute.state, dispute.claimed_by_account_id = DS.INVESTIGATING, ctx.actor_id
        dispute.version += 1
        dispute.save(update_fields=["state", "claimed_by_account_id", "version"])
        security_audit.record("events.dispute_claimed", ctx.actor_id, "organizer", dispute.organizer_id)
    return Result(202, staff_view(dispute))


@operation("dispute_review_decide", roles=authz.STAFF, mfa=True, verified_email=True, idempotent=True,
           budget="review")
def dispute_review_decide(ctx, data):
    """Decide a claimed dispute with one of the policy's outcomes (DR-EV-28)."""
    fields = parse(data, {**DISPUTE, "outcome": (choice(*policy.DISPUTE_OUTCOMES), True),
                          "policy_version": (code_text, True), "version": (version, True)})
    if fields["outcome"] not in policy.dispute_outcomes():
        raise invalid()
    if fields["policy_version"] != policy.events_refunds_policy_version():
        raise conflict("policy_version_mismatch", "The dispute policy changed; reload and retry")
    step_up.require(ctx, "p2_post_admin_disputes_id_decision", fields["dispute_id"], data)
    now = timezone.now()
    with transaction.atomic():
        found = _reviewable(ctx, fields["dispute_id"])
        order = Order.objects.select_for_update().select_related("event").get(pk=found.order_id)  # order first
        dispute = _reviewable(ctx, fields["dispute_id"], lock=True)
        if dispute.state != DS.INVESTIGATING or dispute.claimed_by_account_id != ctx.actor_id:
            raise conflict("claim_required", "Claim the dispute before deciding it")
        if dispute.version != fields["version"]:
            raise conflict("stale_version", "The dispute changed; reload and retry")
        ticket = Ticket.objects.select_for_update().get(pk=dispute.ticket_id)
        outcome = fields["outcome"]
        if outcome == OUT.REFUND:
            dispute.refund = refund_for_dispute(order, ticket, dispute.reason_code, ctx.actor_id, now)
        elif outcome == OUT.REINSTATE:
            _reinstate(order, ticket)
        dispute.state = DS.DISMISSED if outcome == OUT.DISMISS else DS.RESOLVED
        dispute.outcome, dispute.policy_version = outcome, fields["policy_version"]
        dispute.decided_by_account_id, dispute.decided_at = ctx.actor_id, now
        dispute.version += 1
        dispute.save()
        security_audit.record("events.dispute_decided", ctx.actor_id, "organizer", dispute.organizer_id)
    return Result(202, staff_view(dispute))


def _reinstate(order, ticket):
    """A revoked, never-admitted ticket of a live event becomes valid again; the new credential version leaves every
    credential shown before the revocation invalid. A ticket a refund names, or of a cancelled, suspended or
    completed event, stays as it is."""
    if ticket.state != TS.REVOKED or ticket.admitted_at is not None:
        raise conflict("state_conflict", "Only a revoked ticket can be reinstated")
    if order.event.state not in ADMITTING_EVENT or order.state not in (Order.State.PAID,
                                                                       Order.State.PARTIALLY_REFUNDED):
        raise conflict("state_conflict", "The event or order does not allow this ticket back")
    if RefundRequestTicket.objects.filter(ticket=ticket, open=True).exists():
        raise conflict("refund_exists", "A refund is open for this ticket")
    ticket.state = TS.ISSUED
    ticket.credential_version += 1
    ticket.version += 1
    ticket.save(update_fields=["state", "credential_version", "version"])
