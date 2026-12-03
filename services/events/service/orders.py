"""E5a: ticket orders (DOC-205 order lifecycle; DR-EV-21; DEC-P2-24). Sandbox only: no money moves here.

A buyer turns their own active reservation into one order. The order freezes a pricing snapshot: the reserved lines
and unit prices, the fee computed from the reviewed fee policy (DR-EV-21), who bears it, and the refund policy the
order is sold under. The snapshot and its SHA-256 digest never change afterwards.

The order waits for payment until its reservation's hold ends. Finance is the only monetary authority (DEC-P2-24):
only a Finance-verified payment success can mark an order paid and issue tickets, and that is E5b and E5c. Here a
buyer can cancel a pending order, which releases the hold; when the hold expires the pending order expires with it.
Inventory stays held by the reservation the whole time, so an order can never oversell.

A free order (total 0) is refused until free-ticket issuance is decided, because it would need no payment at all.
"""
import hashlib
import json

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET

from . import authz, discovery, policy, security_audit
from .api import Result, operation
from .drafts import ORGANIZER, _event
from .errors import ApiError, conflict, invalid, not_found
from .models import Order, Reservation
from .ticketing import (
    CUSTOMER,
    TEAM,
    _end,
    _expire_one,
    _lock_types,
    _page,
    expire_due,
    money_view,
)
from .validation import PAGE, code_text, parse, uuid_text, version

OS, RS = Order.State, Reservation.State


def _round(numerator, denominator, mode):
    whole, rest = divmod(numerator, denominator)
    if mode == "down" or rest == 0:
        return whole
    if 2 * rest > denominator or (2 * rest == denominator and (mode == "half_up" or whole % 2)):
        return whole + 1
    return whole


def price(lines, currency, fee_policy):
    """(subtotal, fee, total) in minor units for [(unit price, quantity)], from the fee policy only (DR-EV-21)."""
    if currency not in fee_policy["fixed_minor"]:
        raise policy.unavailable()  # the policy names no fixed part for this currency: it is not configured for it
    subtotal = sum(unit * quantity for unit, quantity in lines)
    fee = sum(_round(unit * quantity * fee_policy["percent_bps"], 10000, fee_policy["rounding"])
              for unit, quantity in lines) + fee_policy["fixed_minor"][currency]
    if fee_policy["bearer"] == "buyer":
        return subtotal, fee, subtotal + fee
    if fee > subtotal:
        raise conflict("fee_exceeds_price", "The fee would exceed the ticket price")
    return subtotal, fee, subtotal


def _digest(snapshot):
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def order_view(order):
    body = {"id": str(order.id), "state": order.state, "version": order.version, "event_id": str(order.event_id),
            "reservation_id": str(order.reservation_id), "total": money_view(order.total_minor, order.currency),
            "pricing_snapshot_hash": order.pricing_snapshot_hash, "created_at": order.created_at.isoformat()}
    if order.payment_id is not None:
        body["payment_id"] = str(order.payment_id)
    return body


def _organizer_view(order):
    return {"id": str(order.id), "event_id": str(order.event_id), "state": order.state,
            "total": money_view(order.total_minor, order.currency), "created_at": order.created_at.isoformat()}


@operation("order_create", roles=CUSTOMER, verified_email=True, idempotent=True, budget="reserve")
def order_create(ctx, data):
    fields = parse(data, {"event_id": (uuid_text, True), "reservation_id": (uuid_text, True)})
    fee_policy = policy.ticket_fee_policy()
    refund_policy_id = policy.ticket_refund_policy_id()
    found = Reservation.objects.filter(pk=fields["reservation_id"], account_id=ctx.actor_id,
                                       event_id=fields["event_id"]).first()
    if found is None:
        raise not_found()
    expire_due(found.event_id)
    now = timezone.now()
    with transaction.atomic():
        _lock_types(list(found.items.values_list("ticket_type_id", flat=True)))
        reservation = Reservation.objects.select_for_update().select_related("event").get(pk=found.pk)
        if reservation.state != RS.ACTIVE or reservation.expires_at <= now:
            raise conflict("reservation_expired" if reservation.state == RS.EXPIRED else "state_conflict",
                           "Only an active reservation can be ordered")
        if Order.objects.filter(reservation=reservation).exists():
            raise conflict("order_exists", "This reservation already has an order")
        if not discovery._visible().filter(event_id=reservation.event_id).exists():
            raise not_found()  # unpublished, cancelled or its organizer no longer verified
        items = list(reservation.items.order_by("ticket_type_id"))
        money_view(0, reservation.currency)  # the currency must still be in policy
        subtotal, fee, total = price([(item.unit_price_minor, item.quantity) for item in items],
                                     reservation.currency, fee_policy)
        if total == 0:
            raise conflict("free_order_unsupported", "Free tickets cannot be ordered yet")
        order = Order(event=reservation.event, organizer_id=reservation.event.organizer_id, reservation=reservation,
                      account_id=ctx.actor_id, currency=reservation.currency, subtotal_minor=subtotal, fee_minor=fee,
                      total_minor=total, fee_bearer=fee_policy["bearer"], fee_policy_id=fee_policy["id"],
                      refund_policy_id=refund_policy_id, expires_at=reservation.expires_at, created_at=now)
        order.pricing_snapshot = {
            "order_id": str(order.id), "event_id": str(order.event_id), "organizer_id": str(order.organizer_id),
            "payer_account_id": str(ctx.actor_id), "reservation_id": str(reservation.id),
            "reservation_snapshot_hash": reservation.pricing_snapshot_hash, "captured_at": now.isoformat(),
            "currency": order.currency,
            "lines": [{"ticket_type_id": str(item.ticket_type_id), "quantity": item.quantity,
                       "unit_price_minor": item.unit_price_minor} for item in items],
            "subtotal_minor": subtotal, "fee_minor": fee, "total_minor": total,
            "fee_policy": {key: fee_policy[key] for key in ("id", "percent_bps", "bearer", "rounding")}
            | {"fixed_minor": fee_policy["fixed_minor"][order.currency]},
            "refund_policy_id": refund_policy_id,
        }
        order.pricing_snapshot_hash = _digest(order.pricing_snapshot)
        order.save(force_insert=True)
        security_audit.record("events.order_created", ctx.actor_id, "account", ctx.actor_id)
    return Result(202, order_view(order))


def _own(ctx, order_id):
    order = Order.objects.filter(pk=order_id, account_id=ctx.actor_id).first()
    if order is None:
        raise not_found()
    return order


def _settle_expiry(order):
    """Lazy expiry: a pending order whose hold has lapsed expires with it before anyone reads it."""
    if order.state == OS.PENDING_PAYMENT and order.expires_at <= timezone.now():
        with transaction.atomic():
            _expire_one(order.reservation_id, timezone.now())
        order.refresh_from_db()
    return order


@operation("order_get", roles=CUSTOMER, budget="read")
def order_get(ctx, data):
    fields = parse(data, {"order_id": (uuid_text, True)})
    return Result(200, order_view(_settle_expiry(_own(ctx, fields["order_id"]))))


@operation("order_list", roles=CUSTOMER, budget="read")
def order_list(ctx, data):
    fields = parse(data, PAGE)
    for order in Order.objects.filter(account_id=ctx.actor_id, state=OS.PENDING_PAYMENT,
                                      expires_at__lte=timezone.now())[:100]:
        _settle_expiry(order)  # so a listed pending order is never one whose hold has already ended
    return Result(200, _page(Order.objects.filter(account_id=ctx.actor_id), fields, order_view))


@operation("order_cancel", roles=CUSTOMER, idempotent=True, budget="reserve")
def order_cancel(ctx, data):
    """Cancel a pending order at its current version; the hold is released. A paid order is a refund (E6)."""
    fields = parse(data, {"order_id": (uuid_text, True), "version": (version, True),
                          "reason_code": (code_text, True)})
    if fields["reason_code"] not in policy.vocabulary("order_cancellation_reason_codes"):
        raise invalid()
    found = _own(ctx, fields["order_id"])
    now = timezone.now()
    with transaction.atomic():
        _lock_types(list(found.reservation.items.values_list("ticket_type_id", flat=True)))
        reservation = Reservation.objects.select_for_update().get(pk=found.reservation_id)
        order = Order.objects.select_for_update().get(pk=found.pk)
        if order.version != fields["version"]:
            raise conflict("stale_version", "The order changed; reload and retry")
        if order.state != OS.PENDING_PAYMENT:
            raise conflict("state_conflict", "Only an order waiting for payment can be cancelled")
        expired = reservation.expires_at <= now
        _end(reservation, RS.EXPIRED if expired else RS.RELEASED, now)  # also expires or cancels this order
        if not expired:
            security_audit.record("events.order_cancelled", ctx.actor_id, "account", ctx.actor_id)
    if expired:  # the hold had already lapsed: the order is recorded as expired, and the caller is told so
        return Result(409, {"detail": "The order has expired", "code": "order_expired"})
    order.refresh_from_db()
    return Result(202, order_view(order))


@operation("organizer_order_list", roles=CUSTOMER, budget="read", member_roles=TEAM)
def organizer_order_list(ctx, data):
    """The team's view of one event's orders: state and total only, never the buyer (DOC-205 P2OrganizerOrder)."""
    fields = parse(data, {**ORGANIZER, "event_id": (uuid_text, True), **PAGE})
    organizer, _ = authz.require_member(ctx.actor_id, fields["organizer_id"], TEAM)
    event = _event(organizer, fields["event_id"])
    expire_due(event.id)
    return Result(200, _page(Order.objects.filter(event=event), fields, _organizer_view))


# ---- Finance's read of the frozen snapshot (DOC-205 p2_get_events_p2orderpricingsnapshot) --------------------------
@csrf_exempt
@never_cache
@require_GET
def pricing_snapshot(request, order_id):
    """The order's frozen pricing snapshot for Finance only, which recomputes the money itself (DEC-P2-24).

    Purpose-limited: ids, quantities, unit prices and policy ids; never the buyer's contact or any secret."""
    if getattr(request, "service_caller", None) != "finance":
        return JsonResponse({"detail": "Forbidden"}, status=403)
    order = Order.objects.filter(pk=order_id).first()
    if order is None:
        return JsonResponse({"detail": "Not found", "code": "not_found"}, status=404)
    snapshot = order.pricing_snapshot
    try:
        lines = [{"ticket_type_id": line["ticket_type_id"], "quantity": line["quantity"],
                  "unit_price": money_view(line["unit_price_minor"], order.currency)} for line in snapshot["lines"]]
    except ApiError as error:
        return JsonResponse({"detail": error.detail, "code": error.code}, status=error.status)
    return JsonResponse({
        "id": str(order.id), "order_id": str(order.id), "event_id": str(order.event_id),
        "organizer_id": str(order.organizer_id), "payer_account_id": str(order.account_id),
        "reservation_id": str(order.reservation_id), "digest": order.pricing_snapshot_hash,
        "captured_at": snapshot["captured_at"], "currency": order.currency, "lines": lines,
        "fee_policy_id": str(order.fee_policy_id), "refund_policy_id": str(order.refund_policy_id)})
