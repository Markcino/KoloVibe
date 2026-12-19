"""Issue 319: ticket refunds, sandbox only (EV-R-060 to EV-R-064; DEC-P2-27 O2; DR-EV-25 to DR-EV-27).

Finance is the only monetary authority (DEC-P2-24). Events never posts, reverses or settles money: it decides which
tickets a refund names and whether it may go ahead, asks Finance for it (not built yet: the Finance refund request
route and its delivery are the next slice of issue 319, so an approved refund waits in `approved`), and changes its own
refund, ticket and order state only on Finance's signed `refund.settled` / `refund.failed` facts (finance_facts.py).
- In flight (approved or with Finance), the named tickets neither show a credential nor admit (service/tickets.py).

- Terms (O2). The organizer's owner chooses `no_refund` or `refund_until` for an event, a deadline at least the policy's
  number of hours (24) before the start, and only while the event has no order: nobody's terms change after they
  bought. An event without terms has no rule.
- Buyer request (EV-R-062). One open refund per ticket (EV-R-060), issued tickets only, never above what was paid less
  what is already refunded or pending. Inside the `refund_until` window the rule approves it at once; anything else
  goes to review. The platform fee is never refunded on a buyer request (O2).
- Review (EV-R-063, DR-EV-27). Staff with a `refund_review` grant over the organizer, MFA and step-up on claim and
  decision, never a current or past member of the organizer, never the requester or the buyer. Above the policy's
  threshold (O2: USD 100 / LRD 20,000, starting values) a second, different approver is required.
- Dispute outcome (DR-EV-28; service/disputes.py). A dispute decided `refund` opens a `dispute` refund for the
  disputed ticket, under review here like any other, so the same grant, step-up, separation and threshold apply.
- Organizer cancellation (EV-R-016, EV-R-061, O2). Cancelling an event revokes its issued tickets and creates, for
  every paid order, one automatic full refund including the fee, idempotently (one per order, a database rule).

Every amount here is Events' own figure from the order's frozen pricing snapshot. Finance recomputes the refund from
the same digest-bound snapshot and its own payment record, and the settled fact must match this figure, or the order
moves to exception for reconciliation.
"""
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from . import authz, finance_refunds, limits, policy, security_audit, step_up
from .api import Result, operation
from .discovery import _visible as public_listings
from .drafts import ORGANIZER, _event
from .errors import ApiError, conflict, invalid, not_found
from .models import (Event, EventRefundTerms, EventsGrant, Order, RefundRequest, RefundRequestTicket, Ticket)
from .present import page
from .ticketing import money_view
from .tickets import _schedule
from .validation import PAGE, choice, code_text, instant, page_params, parse, uuid_text, version

OS, RS, TS, K = Order.State, RefundRequest.State, Ticket.State, RefundRequest.Kind
GRANT = EventsGrant.Kind.REFUND_REVIEW
REFUNDABLE_ORDER = (OS.PAID, OS.PARTIALLY_REFUNDED, OS.REFUND_PENDING)
IN_FLIGHT = (RS.APPROVED, RS.PROCESSING)
COUNTED = (RS.UNDER_REVIEW, RS.APPROVED, RS.PROCESSING, RS.REFUNDED)  # what can still become, or is, money back
MAX_TICKETS = 50  # DOC-205 P2RefundRequest.ticket_ids maxItems
CANCELLATION_REASON = "event_cancelled"


# ---- views ----------------------------------------------------------------------------------------------------------
def refund_view(refund):
    """DOC-205 P2RefundView. Ids, state and Events' amount only; never a reviewer's or buyer's identity."""
    body = {"id": str(refund.id), "state": refund.state, "version": refund.version, "order_id": str(refund.order_id),
            "money": money_view(refund.amount_minor, refund.currency), "reason_code": refund.reason_code,
            "created_at": refund.created_at.isoformat(), "kind": refund.kind,
            "ticket_ids": [str(t) for t in refund.items.order_by("id").values_list("ticket_id", flat=True)]}
    if refund.order.payment_id is not None:
        body["payment_id"] = str(refund.order.payment_id)
    return body


def _staff_view(refund):
    body = refund_view(refund)
    body["approvals"] = sum(1 for a in (refund.first_approver_account_id, refund.second_approver_account_id) if a)
    body["approvals_required"] = 2 if _needs_second(refund) else 1
    delivery = finance_refunds.delivery_state(refund)  # audit BE-06: delivery to Finance, for approved refunds
    if delivery is not None:
        body["delivery_state"] = delivery
        if refund.delivery_failure_code:
            body["delivery_failure_code"] = refund.delivery_failure_code
    return body


# ---- arithmetic from the frozen snapshot ---------------------------------------------------------------------------
def _unit_prices(order):
    return {line["ticket_type_id"]: line["unit_price_minor"] for line in order.pricing_snapshot["lines"]}


def _committed(order, exclude=None):
    """Minor units already refunded, approved or waiting for review on this order: never refunded twice."""
    query = RefundRequest.objects.filter(order=order, state__in=COUNTED)
    if exclude is not None:
        query = query.exclude(pk=exclude.pk)
    return query.aggregate(total=Sum("amount_minor"))["total"] or 0


def _fee_refunded(order):
    return RefundRequest.objects.filter(order=order, include_fee=True, state__in=COUNTED).exists()


def _amount(order, tickets, include_fee):
    """(amount the buyer receives, per-ticket unit prices). The fee is returned only with `include_fee`, once per
    order, and only when the buyer paid it on top (an organizer-borne fee was never the buyer's money)."""
    prices = _unit_prices(order)
    units = {}
    for ticket in tickets:
        unit = prices.get(str(ticket.ticket_type_id))
        if unit is None:
            raise ApiError(503, "The order's pricing snapshot is inconsistent", "service_unavailable")
        units[ticket.pk] = unit
    amount = sum(units.values())
    if include_fee and order.fee_bearer == "buyer" and not _fee_refunded(order):
        amount += order.fee_minor
    if amount + _committed(order) > order.total_minor:
        raise conflict("refund_exceeds_payment", "The refund would exceed what was paid")
    return amount, units


def _refundable_states(refund):
    """An unused ticket can be refunded; an admitted one only by a dispute outcome (EVT state machine: "refundable
    only by a dispute outcome, never by the buyer rule")."""
    return (TS.ISSUED, TS.ADMITTED) if refund.kind == K.DISPUTE else (TS.ISSUED,)


def _needs_second(refund):
    return not refund.approved_by_rule and refund.amount_minor > policy.refund_second_approver_above(refund.currency)


def settle_order_state(order):
    """The order's state from its refunds and tickets; an order in exception waits for reconciliation."""
    if order.state == OS.EXCEPTION:
        return
    if RefundRequest.objects.filter(order=order, state__in=IN_FLIGHT).exists():
        target = OS.REFUND_PENDING
    elif not order.tickets.exclude(state=TS.REFUNDED).exists():
        target = OS.REFUNDED
    elif order.tickets.filter(state=TS.REFUNDED).exists():
        target = OS.PARTIALLY_REFUNDED
    else:
        target = OS.PAID
    if order.state != target:
        order.state = target
        order.version += 1
        order.save(update_fields=["state", "version"])


def _close(refund, state, now, **changes):
    refund.state, refund.decided_at = state, refund.decided_at or now
    for name, value in changes.items():
        setattr(refund, name, value)
    refund.version += 1
    refund.save()
    if state in (RS.REJECTED, RS.FAILED):
        refund.items.update(open=False)


# ---- organizer terms ------------------------------------------------------------------------------------------------
def _terms_view(terms):
    return {"event_id": str(terms.event_id), "policy": terms.policy, "version": terms.version,
            "refund_until": terms.refund_until.isoformat() if terms.refund_until else None}


@operation("event_refund_terms_set", roles=authz.CUSTOMER, idempotent=True, budget="edit",
           member_roles=(authz.OWNER,))
def event_refund_terms_set(ctx, data):
    """Choose the event's buyer refund policy (O2). Owner only, before the first order."""
    fields = parse(data, {**ORGANIZER, "event_id": (uuid_text, True),
                          "policy": (choice(*EventRefundTerms.Policy.values), True),
                          "refund_until": (instant, False)})
    minimum = policy.refund_until_minimum()
    if (fields["policy"] == EventRefundTerms.Policy.REFUND_UNTIL) != ("refund_until" in fields):
        raise invalid()
    with transaction.atomic():
        organizer = authz.lock_organizer(fields["organizer_id"])
        authz.require_member(ctx.actor_id, organizer.id, (authz.OWNER,))
        event = _event(organizer, fields["event_id"], lock=True)
        if event.state in (Event.State.CANCELLED, Event.State.COMPLETED, Event.State.SUSPENDED):
            raise conflict("state_conflict", "The event's state does not allow this")
        if Order.objects.filter(event=event).exists():
            raise conflict("refund_terms_locked", "Refund terms cannot change once the event has an order")
        until = fields.get("refund_until")
        if until is not None:
            starts_at = _latest_start(event)
            if until <= timezone.now() or until > starts_at - minimum:
                raise conflict("refund_deadline_invalid",
                               "The refund deadline must be in the future and early enough before the start")
        terms = EventRefundTerms.objects.select_for_update().filter(event=event).first()
        if terms is None:
            terms = EventRefundTerms.objects.create(event=event, policy=fields["policy"], refund_until=until,
                                                    set_by_account_id=ctx.actor_id)
        else:
            terms.policy, terms.refund_until, terms.set_by_account_id = fields["policy"], until, ctx.actor_id
            terms.set_at, terms.version = timezone.now(), terms.version + 1
            terms.save()
        security_audit.record("events.refund_terms_set", ctx.actor_id, "organizer", organizer.id)
    return Result(202, _terms_view(terms))


@operation("event_refund_terms_get", roles=authz.CUSTOMER, budget="read")
def event_refund_terms_get(ctx, data):
    """Audit BE-20 / MB-07 (DOC-205 p2_get_events_id_refund_terms): the refund terms a buyer reads on M-155.

    Readable while the event is publicly listed (anyone who could buy sees the terms they would buy under), or by an
    account holding an order for the event (terms do not change after the first order, so a buyer keeps seeing the
    terms they bought under even after the event stops being listed). Anything else, and an event without terms,
    answers 404 exactly like an unknown event. The view names the event, policy, version and deadline only."""
    fields = parse(data, {"event_id": (uuid_text, True)})
    event_id = fields["event_id"]
    listed = public_listings().filter(event_id=event_id).exists()
    if not listed and not Order.objects.filter(event_id=event_id, account_id=ctx.actor_id).exists():
        raise not_found()
    terms = EventRefundTerms.objects.filter(event_id=event_id).first()
    if terms is None:
        raise not_found()
    return Result(200, _terms_view(terms))


def _latest_start(event):
    """The start from the latest revision (approved or not): a deadline is checked against the start the organizer
    is working with; at request time the approved start decides."""
    revision = event.revisions.order_by("-number").first()
    if revision is None:
        raise not_found()
    return instant(revision.candidate["starts_at"])


def _rule_allows(event, now):
    terms = EventRefundTerms.objects.filter(event=event).first()
    if terms is None or terms.policy != EventRefundTerms.Policy.REFUND_UNTIL:
        return False
    _, starts_at, _ = _schedule(event.id)
    return now <= min(terms.refund_until, starts_at - policy.refund_until_minimum())


# ---- the buyer ------------------------------------------------------------------------------------------------------
def _ticket_ids(value):
    if (not isinstance(value, list) or not 1 <= len(value) <= MAX_TICKETS
            or len(set(map(str, value))) != len(value)):
        raise invalid()
    return [uuid_text(item) for item in value]


@operation("refund_request", roles=authz.CUSTOMER, idempotent=True, budget="edit")
def refund_request(ctx, data):
    """DOC-205 p2_post_orders_id_refund_request: the buyer asks for named tickets of their own order back."""
    fields = parse(data, {"order_id": (uuid_text, True), "ticket_ids": (_ticket_ids, True),
                          "reason_code": (code_text, True)})
    if fields["reason_code"] not in policy.vocabulary("refund_request_reason_codes"):
        raise invalid()
    policy.refund_until_minimum()  # fail closed before anything is written
    now = timezone.now()
    with transaction.atomic():
        order = Order.objects.select_for_update().select_related("event").filter(
            pk=fields["order_id"], account_id=ctx.actor_id).first()
        if order is None:
            raise not_found()
        tickets = list(Ticket.objects.select_for_update().filter(order=order, pk__in=fields["ticket_ids"])
                       .order_by("id"))
        if len(tickets) != len(fields["ticket_ids"]):
            raise not_found()  # every id resolves within this order, or nothing is disclosed
        if order.state not in REFUNDABLE_ORDER or order.event.state == Event.State.CANCELLED:
            raise conflict("state_conflict", "This order cannot be refunded now")
        if any(ticket.state != TS.ISSUED for ticket in tickets):
            raise conflict("ticket_not_refundable", "Only an unused, valid ticket can be refunded")
        if RefundRequestTicket.objects.filter(ticket__in=tickets, open=True).exists():
            raise conflict("refund_exists", "A refund is already open for one of these tickets")
        amount, units = _amount(order, tickets, include_fee=False)
        by_rule = _rule_allows(order.event, now)
        refund = RefundRequest.objects.create(
            order=order, event=order.event, organizer_id=order.organizer_id, account_id=order.account_id,
            requested_by_account_id=ctx.actor_id, kind=K.BUYER_REQUEST,
            state=RS.APPROVED if by_rule else RS.UNDER_REVIEW, reason_code=fields["reason_code"],
            currency=order.currency, amount_minor=amount, approved_by_rule=by_rule,
            decided_at=now if by_rule else None, created_at=now)
        RefundRequestTicket.objects.bulk_create([
            RefundRequestTicket(refund=refund, ticket=t, ticket_type_id=t.ticket_type_id, unit_price_minor=units[t.pk])
            for t in tickets])
        settle_order_state(order)
        security_audit.record("events.refund_requested", ctx.actor_id, "account", ctx.actor_id)
    return Result(202, refund_view(refund))


@operation("refund_get", roles=authz.CUSTOMER, budget="read")
def refund_get(ctx, data):
    fields = parse(data, {"refund_id": (uuid_text, True)})
    refund = RefundRequest.objects.select_related("order").filter(pk=fields["refund_id"],
                                                                  account_id=ctx.actor_id).first()
    if refund is None:
        raise not_found()
    return Result(200, refund_view(refund))


# ---- a dispute decided `refund` (called inside the dispute decision's transaction) -----------------------------------
def refund_for_dispute(order, ticket, reason_code, decided_by, now):
    """Open a `dispute` refund of one ticket's price, waiting for refund review.

    The caller holds the order lock, then the ticket lock. The dispute reviewer is the requester, so they can never
    approve the money themselves; the refund goes through the ordinary review, threshold and Finance path. The fee is
    not included: no owner decision returns it on a dispute. Nothing here moves money."""
    if order.state not in REFUNDABLE_ORDER or order.event.state == Event.State.CANCELLED:
        raise conflict("state_conflict", "This order cannot be refunded now")
    if ticket.state not in (TS.ISSUED, TS.ADMITTED):
        raise conflict("ticket_not_refundable", "Only a valid or admitted ticket can be refunded")
    if RefundRequestTicket.objects.filter(ticket=ticket, open=True).exists():
        raise conflict("refund_exists", "A refund is already open for this ticket")
    amount, units = _amount(order, [ticket], include_fee=False)
    if amount == 0:
        raise conflict("ticket_not_refundable", "Nothing was paid for this ticket")
    refund = RefundRequest.objects.create(
        order=order, event=order.event, organizer_id=order.organizer_id, account_id=order.account_id,
        requested_by_account_id=decided_by, kind=K.DISPUTE, state=RS.UNDER_REVIEW, reason_code=reason_code,
        currency=order.currency, amount_minor=amount, created_at=now)
    RefundRequestTicket.objects.create(refund=refund, ticket=ticket, ticket_type_id=ticket.ticket_type_id,
                                       unit_price_minor=units[ticket.pk])
    return refund


# ---- organizer cancellation (called inside the cancellation's transaction) ------------------------------------------
def refund_cancelled_event(event, actor_id, now):
    """Revoke the event's issued tickets and create one full refund, fee included, for every paid order.

    The caller holds the organizer and event locks. A buyer request still under review is superseded by the full
    refund; one already approved or with Finance continues on its own, and its tickets are left to it. Repeating
    this changes nothing: the database allows one cancellation refund per order."""
    created = 0
    for order in Order.objects.select_for_update().filter(event=event, state__in=REFUNDABLE_ORDER).order_by("id"):
        if RefundRequest.objects.filter(order=order, kind=K.EVENT_CANCELLATION).exists():
            continue
        for pending in RefundRequest.objects.select_for_update().filter(order=order, state=RS.UNDER_REVIEW):
            _close(pending, RS.REJECTED, now, decision_reason_code="superseded_by_event_cancellation")
        tickets = list(Ticket.objects.select_for_update().filter(order=order).exclude(state=TS.REFUNDED)
                       .exclude(refund_items__open=True).order_by("id"))
        for ticket in tickets:
            if ticket.state == TS.ISSUED:
                ticket.state = TS.REVOKED
                ticket.credential_version += 1
                ticket.version += 1
                ticket.save(update_fields=["state", "credential_version", "version"])
        amount, units = _amount(order, tickets, include_fee=True)
        if amount == 0:
            continue
        refund = RefundRequest.objects.create(
            order=order, event=event, organizer_id=order.organizer_id, account_id=order.account_id,
            requested_by_account_id=actor_id, kind=K.EVENT_CANCELLATION, state=RS.APPROVED,
            reason_code=CANCELLATION_REASON, currency=order.currency, amount_minor=amount, include_fee=True,
            approved_by_rule=True, decided_at=now, created_at=now)
        RefundRequestTicket.objects.bulk_create([
            RefundRequestTicket(refund=refund, ticket=t, ticket_type_id=t.ticket_type_id, unit_price_minor=units[t.pk])
            for t in tickets])
        settle_order_state(order)
        created += 1
    return created


# ---- staff review ---------------------------------------------------------------------------------------------------
def _reviewable(ctx, refund_id, *, lock=False):
    """The refund if the actor may review it; anything else looks exactly like an unknown refund (404)."""
    query = RefundRequest.objects.select_related("order").filter(pk=refund_id)
    if lock:
        query = query.select_for_update(of=("self",))
    refund = query.first()
    if (refund is None or ctx.actor_id == refund.account_id
            or not authz.may_review(ctx.actor_id, GRANT, refund.organizer_id, refund.requested_by_account_id)):
        raise not_found()
    return refund


REFUND = {"refund_id": (uuid_text, True)}


@operation("refund_review_queue", roles=authz.STAFF, mfa=True, verified_email=True, budget="review")
def refund_review_queue(ctx, data):
    fields = parse(data, {**PAGE, "delivery": (choice("failed"), False)})
    cursor, limit = page_params(fields, limits.PAGE_SIZE)
    everything, scopes = authz.review_scope(ctx.actor_id, GRANT)
    if not everything and not scopes:
        raise ApiError(403, "A refund review grant is required", "review_grant_required")
    if fields.get("delivery") == "failed":  # audit BE-06: approved refunds whose delivery to Finance stopped
        waiting = Q(state=RS.APPROVED, delivery_failed_at__isnull=False)
    else:
        waiting = Q(state=RS.UNDER_REVIEW)
    query = (RefundRequest.objects.select_related("order").filter(waiting)
             .exclude(requested_by_account_id=ctx.actor_id).exclude(account_id=ctx.actor_id)
             .exclude(organizer__memberships__account_id=ctx.actor_id).order_by("id"))
    if not everything:
        query = query.filter(organizer_id__in=scopes)
    if cursor is not None:
        query = query.filter(id__gt=cursor)
    rows = list(query.distinct()[:limit + 1])
    with transaction.atomic():
        security_audit.record("events.refund_queue_read", ctx.actor_id, "account", ctx.actor_id)
    return Result(200, page(rows, limit, _staff_view))


@operation("refund_review_case", roles=authz.STAFF, mfa=True, verified_email=True, budget="review")
def refund_review_case(ctx, data):
    fields = parse(data, REFUND)
    refund = _reviewable(ctx, fields["refund_id"])
    with transaction.atomic():
        security_audit.record("events.refund_case_read", ctx.actor_id, "organizer", refund.organizer_id)
    return Result(200, _staff_view(refund))


@operation("refund_review_claim", roles=authz.STAFF, mfa=True, verified_email=True, idempotent=True, budget="review")
def refund_review_claim(ctx, data):
    fields = parse(data, {**REFUND, "version": (version, True), "reason_code": (code_text, False)})
    step_up.require(ctx, "p2_post_admin_refunds_id_claim", fields["refund_id"], data)
    with transaction.atomic():
        refund = _reviewable(ctx, fields["refund_id"], lock=True)
        if refund.state != RS.UNDER_REVIEW or refund.claimed_by_account_id is not None:
            raise conflict("state_conflict", "The refund is not waiting for a reviewer")
        if refund.version != fields["version"]:
            raise conflict("stale_version", "The refund changed; reload and retry")
        if refund.first_approver_account_id == ctx.actor_id:
            raise conflict("separation_of_duties", "A second, different approver is required")
        refund.claimed_by_account_id = ctx.actor_id
        refund.version += 1
        refund.save(update_fields=["claimed_by_account_id", "version"])
        security_audit.record("events.refund_claimed", ctx.actor_id, "organizer", refund.organizer_id)
    return Result(202, _staff_view(refund))


@operation("refund_review_decide", roles=authz.STAFF, mfa=True, verified_email=True, idempotent=True,
           budget="review")
def refund_review_decide(ctx, data):
    """Approve or reject a claimed refund. Approval above the threshold records the first approver and puts the
    refund back in the queue for a second, different one; approval at or below it, or the second approval, sends it
    to Finance. Rejection ends it at once and frees its tickets."""
    fields = parse(data, {**REFUND, "outcome": (choice("approve", "reject"), True), "reason_code": (code_text, True),
                          "policy_version": (code_text, True), "version": (version, True)})
    if fields["reason_code"] not in policy.vocabulary("refund_review_outcome_codes"):
        raise invalid()
    if fields["policy_version"] != policy.events_refunds_policy_version():
        raise conflict("policy_version_mismatch", "The review policy changed; reload and retry")
    step_up.require(ctx, "p2_post_admin_refunds_id_decision", fields["refund_id"], data)
    now = timezone.now()
    with transaction.atomic():
        found = _reviewable(ctx, fields["refund_id"])
        order = Order.objects.select_for_update().get(pk=found.order_id)  # order before refund, as everywhere
        refund = _reviewable(ctx, fields["refund_id"], lock=True)
        if refund.state != RS.UNDER_REVIEW or refund.claimed_by_account_id != ctx.actor_id:
            raise conflict("claim_required", "Claim the refund before deciding it")
        if refund.version != fields["version"]:
            raise conflict("stale_version", "The refund changed; reload and retry")
        if fields["outcome"] == "reject":
            _close(refund, RS.REJECTED, now, decided_by_account_id=ctx.actor_id, claimed_by_account_id=None,
                   decision_reason_code=fields["reason_code"])
        else:
            tickets = Ticket.objects.select_for_update().filter(refund_items__refund=refund)
            if tickets.exclude(state__in=_refundable_states(refund)).exists():
                raise conflict("ticket_not_refundable", "A ticket of this refund was used or ended; reject it")
            if _committed(order, exclude=refund) + refund.amount_minor > order.total_minor:
                raise conflict("refund_exceeds_payment", "The refund would exceed what was paid")
            second = _needs_second(refund)
            if refund.first_approver_account_id is None:
                refund.first_approver_account_id = ctx.actor_id
                ready = not second
            else:
                refund.second_approver_account_id = ctx.actor_id
                ready = True
            refund.claimed_by_account_id = None
            refund.decision_reason_code = fields["reason_code"]
            if ready:
                _close(refund, RS.APPROVED, now, decided_by_account_id=ctx.actor_id)
            else:
                refund.version += 1
                refund.save()
        settle_order_state(order)
        security_audit.record("events.refund_decided", ctx.actor_id, "organizer", refund.organizer_id)
    return Result(202, _staff_view(refund))
