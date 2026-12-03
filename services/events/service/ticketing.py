"""E4: ticket types, inventory and reservations (DOC-205; DR-EV-20, DR-EV-23, DR-EV-24). Sandbox only: no money moves.

Ticket types belong to one event and price in one currency, as integer minor units. The currencies and their minor
units come only from the reviewed policy file (DR-EV-20); an amount with more decimals than its currency allows is
refused, never rounded. A price cannot change once any of the type's inventory is held or sold, so a buyer's hold
always matches what they saw.

A reservation holds inventory for one signed-in account with a verified email, for a time the policy sets
(DR-EV-23), within the policy's per-order and per-account limits. Holding is one atomic step under row locks on the
ticket types; the database refuses any state where held plus sold exceeds the total, so inventory cannot be
oversold. Expiry is lazy (any read or new hold on the event first expires due holds) and is also swept by the
`expire_reservations` command. An expired or released hold never revives.

Orders and fees (DR-EV-21) are in orders.py (E5a); payment and ticket issuance belong to Finance and E5b/E5c. Nothing
here creates a payment or a ledger entry.
"""
import hashlib
import json
import re
from datetime import timedelta

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from . import authz, discovery, limits, policy, security_audit
from .api import Result, operation
from .drafts import ORGANIZER, _event, _latest, _writable
from .errors import conflict, invalid, not_found
from .models import Event, Order, Reservation, ReservationItem, TicketType
from .validation import PAGE, clean_text, code_text, instant, page_params, parse, uuid_text, version

CUSTOMER, TEAM = authz.CUSTOMER, authz.OWNER_OR_MANAGER
E, T, RS = Event.State, TicketType.State, Reservation.State
AMOUNT = re.compile(r"(0|[1-9][0-9]{0,17})(?:\.([0-9]{1,8}))?")  # DOC-205 P2Money.amount, bounded
MAX_PRICE_MINOR = 10 ** 12  # engineering bound on a stored amount, not a price policy
MAX_QUANTITY = 1_000_000  # engineering bound on one ticket type's inventory
# Ticket types may be added or edited while the event is being prepared, reviewed or sold.
OPEN_EVENT = (E.DRAFT, E.CHANGES_REQUESTED, E.IN_REVIEW, E.APPROVED, E.PUBLISHED)
EVENT = {**ORGANIZER, "event_id": (uuid_text, True)}


# ---- money ----------------------------------------------------------------------------------------------------------
def _money(value):
    """DOC-205 P2Money -> (currency, minor units), exact: extra decimals are refused, never rounded."""
    if not isinstance(value, dict) or set(value) != {"amount", "currency"}:
        raise invalid()
    currencies = policy.ticket_currencies()
    currency, amount = value["currency"], value["amount"]
    if currency not in currencies or not isinstance(amount, str):
        raise invalid()
    match = AMOUNT.fullmatch(amount)
    exponent = currencies[currency]
    if match is None or len(match.group(2) or "") > exponent:
        raise invalid()
    minor = int(match.group(1)) * 10 ** exponent + int((match.group(2) or "").ljust(exponent, "0") or "0")
    if minor > MAX_PRICE_MINOR:
        raise invalid()
    return currency, minor


def money_view(minor, currency):
    exponent = policy.ticket_currencies().get(currency)
    if exponent is None:  # a currency withdrawn from policy: nothing can be shown or sold in it
        raise policy.unavailable()
    whole, fraction = divmod(minor, 10 ** exponent)
    return {"amount": f"{whole}.{fraction:0{exponent}d}" if exponent else str(whole), "currency": currency}


# ---- views ----------------------------------------------------------------------------------------------------------
def _band(ticket_type, now):
    """DOC-205 availability_band. `limited` needs an owner threshold that does not exist, so it is never shown."""
    if ticket_type.state == T.PAUSED:
        return "paused"
    if not _on_sale(ticket_type, now):
        return "not_open"
    if ticket_type.quantity_total - ticket_type.quantity_reserved - ticket_type.quantity_sold <= 0:
        return "sold_out"
    return "available"


def _on_sale(ticket_type, now):
    if ticket_type.sales_start is not None and now < ticket_type.sales_start:
        return False
    end = ticket_type.sales_end or instant(_latest(ticket_type.event).candidate["ends_at"])
    return now < end


def _ticket_type_view(ticket_type, now=None):
    body = {"id": str(ticket_type.id), "state": ticket_type.state, "version": ticket_type.version,
            "name": ticket_type.name, "price": money_view(ticket_type.price_minor, ticket_type.currency),
            "availability_band": _band(ticket_type, now or timezone.now())}
    for name in ("sales_start", "sales_end"):
        if getattr(ticket_type, name) is not None:
            body[name] = getattr(ticket_type, name).isoformat()
    return body


def _reservation_view(reservation):
    items = [{"ticket_type_id": str(item.ticket_type_id), "quantity": item.quantity,
              "unit_price": money_view(item.unit_price_minor, reservation.currency)}
             for item in reservation.items.order_by("ticket_type_id")]
    return {"id": str(reservation.id), "state": reservation.state, "version": reservation.version,
            "event_id": str(reservation.event_id), "items": items, "expires_at": reservation.expires_at.isoformat(),
            "pricing_snapshot_hash": reservation.pricing_snapshot_hash,
            "total": money_view(reservation.total_minor, reservation.currency)}


def _page(query, fields, view):
    cursor, limit = page_params(fields, limits.PAGE_SIZE)
    if cursor is not None:
        query = query.filter(id__gt=cursor)
    rows = list(query.order_by("id")[:limit + 1])
    return {"items": [view(row) for row in rows[:limit]],
            "next_cursor": str(rows[limit - 1].id) if len(rows) > limit else None}


# ---- organizer team: ticket types -----------------------------------------------------------------------------------
def _quantity(value):
    if type(value) is not int or not 1 <= value <= MAX_QUANTITY:
        raise invalid()
    return value


TICKET_TYPE = {"name": (lambda v: clean_text(v, 1, 200), True), "quantity_total": (_quantity, True),
               "price": (_money, True), "sales_start": (instant, False), "sales_end": (instant, False)}


def _window(event, fields):
    """Sales must open before they close, and close by the event's end (DR-EV-15 recommendation)."""
    start, end = fields.get("sales_start"), fields.get("sales_end")
    event_end = instant(_latest(event).candidate["ends_at"])
    if (start is not None and end is not None and not start < end) or (end is not None and end > event_end) or (
            start is not None and start >= event_end):
        raise conflict("sales_window_invalid", "Sales must open before they close and close by the event's end")


def _team_event(ctx, fields, *, lock_event=True):
    organizer = authz.lock_organizer(fields["organizer_id"])
    authz.require_member(ctx.actor_id, organizer.id, TEAM)
    _writable(organizer)
    event = _event(organizer, fields["event_id"], lock=lock_event)
    if event.state not in OPEN_EVENT:
        raise conflict("state_conflict", "The event's state does not allow ticket changes")
    return organizer, event


@operation("ticket_type_list", roles=CUSTOMER, budget="read", member_roles=TEAM)
def ticket_type_list(ctx, data):
    fields = parse(data, {**EVENT, **PAGE})
    organizer, _ = authz.require_member(ctx.actor_id, fields["organizer_id"], TEAM)
    event = _event(organizer, fields["event_id"])
    now = timezone.now()
    return Result(200, _page(event.ticket_types.all(), fields, lambda row: _ticket_type_view(row, now)))


@operation("ticket_type_create", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=TEAM)
def ticket_type_create(ctx, data):
    fields = parse(data, {**EVENT, **TICKET_TYPE})
    currency, price = fields["price"]
    with transaction.atomic():
        organizer, event = _team_event(ctx, fields)
        _window(event, fields)
        if event.ticket_types.count() >= limits.MAX_TICKET_TYPES_PER_EVENT:
            raise conflict("ticket_type_limit", "Ticket type limit reached")
        ticket_type = TicketType.objects.create(
            event=event, name=fields["name"], currency=currency, price_minor=price,
            quantity_total=fields["quantity_total"], sales_start=fields.get("sales_start"),
            sales_end=fields.get("sales_end"))
        security_audit.record("events.ticket_type_created", ctx.actor_id, "organizer", organizer.id)
    return Result(202, _ticket_type_view(ticket_type))


def _locked_type(event, ticket_type_id):
    ticket_type = event.ticket_types.select_for_update().filter(pk=ticket_type_id).first()
    if ticket_type is None:
        raise not_found()
    return ticket_type


@operation("ticket_type_update", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=TEAM)
def ticket_type_update(ctx, data):
    """Replace a ticket type's fields at its current version. Held or sold inventory locks the price and floor."""
    fields = parse(data, {**EVENT, "ticket_type_id": (uuid_text, True), "version": (version, True), **TICKET_TYPE})
    currency, price = fields["price"]
    with transaction.atomic():
        organizer, event = _team_event(ctx, fields)
        ticket_type = _locked_type(event, fields["ticket_type_id"])
        if ticket_type.version != fields["version"]:
            raise conflict("stale_version", "The ticket type changed; reload and retry")
        _window(event, fields)
        committed = ticket_type.quantity_reserved + ticket_type.quantity_sold
        if fields["quantity_total"] < committed:
            raise conflict("quantity_below_committed", "The total cannot fall below tickets held or sold")
        if committed and (currency, price) != (ticket_type.currency, ticket_type.price_minor):
            raise conflict("price_locked", "The price cannot change while tickets are held or sold")
        ticket_type.name, ticket_type.currency, ticket_type.price_minor = fields["name"], currency, price
        ticket_type.quantity_total = fields["quantity_total"]
        ticket_type.sales_start, ticket_type.sales_end = fields.get("sales_start"), fields.get("sales_end")
        ticket_type.version += 1
        ticket_type.save()
        security_audit.record("events.ticket_type_updated", ctx.actor_id, "organizer", organizer.id)
    return Result(200, _ticket_type_view(ticket_type))


@operation("ticket_type_pause", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=TEAM)
def ticket_type_pause(ctx, data):
    """Stop new holds. Existing holds and sales are kept (DOC-205: preserve reserved inventory)."""
    fields = parse(data, {**EVENT, "ticket_type_id": (uuid_text, True), "version": (version, True),
                          "reason_code": (code_text, False)})
    with transaction.atomic():
        organizer, event = _team_event(ctx, fields)
        ticket_type = _locked_type(event, fields["ticket_type_id"])
        if ticket_type.version != fields["version"]:
            raise conflict("stale_version", "The ticket type changed; reload and retry")
        if ticket_type.state != T.ACTIVE:
            raise conflict("state_conflict", "Only an active ticket type can be paused")
        ticket_type.state = T.PAUSED
        ticket_type.version += 1
        ticket_type.save(update_fields=["state", "version"])
        security_audit.record("events.ticket_type_paused", ctx.actor_id, "organizer", organizer.id)
    return Result(202, _ticket_type_view(ticket_type))


# ---- public availability --------------------------------------------------------------------------------------------
@operation("public_ticket_type_list", roles=discovery.PUBLIC, budget="public_read")
def public_ticket_type_list(ctx, data):
    """Ticket types of a publicly listed event, with an availability band and never an exact count."""
    fields = parse(data, {"event_id": (uuid_text, True), "cursor": discovery.CURSOR,
                          "limit": (discovery._limit, False)})
    listing = discovery._visible().filter(event_id=fields["event_id"]).first()
    if listing is None:
        raise not_found()
    limit = fields.get("limit", limits.PAGE_SIZE)
    query = TicketType.objects.filter(event_id=listing.event_id).select_related("event")
    if "cursor" in fields:
        position = discovery._unsign(fields["cursor"], {"e", "i"})
        if position["e"] != str(listing.event_id):
            raise invalid()
        query = query.filter(id__gt=uuid_text(position["i"]))
    rows = list(query.order_by("id")[:limit + 1])
    now = timezone.now()
    cursor = discovery._sign({"e": str(listing.event_id), "i": str(rows[limit - 1].id)}) if len(rows) > limit else None
    return Result(200, {"items": [_ticket_type_view(row, now) for row in rows[:limit]], "next_cursor": cursor})


# ---- reservations ---------------------------------------------------------------------------------------------------
def _items(value):
    if not isinstance(value, list) or not 1 <= len(value) <= 50:
        raise invalid()
    items = [parse(item, {"ticket_type_id": (uuid_text, True), "quantity": (_quantity, True)}) for item in value]
    if len({item["ticket_type_id"] for item in items}) != len(items):
        raise invalid()
    return items


def _end(reservation, state, now):
    """Return a hold's inventory and close it, with any order still waiting for payment on it (E5a): an expired hold
    expires the order, a released one cancels it. The caller holds the ticket-type locks, taken in id order."""
    Order.objects.filter(reservation=reservation, state=Order.State.PENDING_PAYMENT).update(
        state=Order.State.EXPIRED if state == RS.EXPIRED else Order.State.CANCELLED, ended_at=now,
        version=F("version") + 1)
    for item in reservation.items.all():
        TicketType.objects.filter(pk=item.ticket_type_id).update(
            quantity_reserved=F("quantity_reserved") - item.quantity)
    reservation.state, reservation.ended_at = state, now
    reservation.version += 1
    reservation.save(update_fields=["state", "ended_at", "version"])


def _lock_types(ids):
    return {row.id: row for row in TicketType.objects.select_for_update().filter(pk__in=ids).order_by("id")}


def expire_due(event_id=None, now=None):
    """Expire every active hold whose time has passed (for one event, or all). Returns how many ended."""
    now = now or timezone.now()
    query = Reservation.objects.filter(state=RS.ACTIVE, expires_at__lte=now)
    if event_id is not None:
        query = query.filter(event_id=event_id)
    ended = 0
    for reservation_id in list(query.values_list("id", flat=True)[:1000]):
        with transaction.atomic():
            ended += _expire_one(reservation_id, now)
    return ended


def _expire_one(reservation_id, now):
    type_ids = list(ReservationItem.objects.filter(reservation_id=reservation_id).values_list("ticket_type_id",
                                                                                              flat=True))
    _lock_types(type_ids)  # ticket types first, then the hold: the same order as a new hold
    reservation = Reservation.objects.select_for_update().get(pk=reservation_id)
    if reservation.state != RS.ACTIVE or reservation.expires_at > now:
        return 0
    _end(reservation, RS.EXPIRED, now)
    return 1


def _snapshot(event_id, currency, lines, total):
    canonical = {"event_id": str(event_id), "currency": currency, "total_minor": total,
                 "items": [{"ticket_type_id": str(t.id), "ticket_type_version": t.version, "quantity": q,
                            "unit_price_minor": t.price_minor} for t, q in lines]}
    return hashlib.sha256(json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@operation("reservation_create", roles=CUSTOMER, verified_email=True, idempotent=True, budget="reserve")
def reservation_create(ctx, data):
    fields = parse(data, {"event_id": (uuid_text, True), "items": (_items, True)})
    hold = timedelta(minutes=policy.value("reservation_hold_minutes"))
    per_order = policy.value("max_tickets_per_order")
    per_account = policy.value("max_tickets_per_account_per_event")
    requested = sum(item["quantity"] for item in fields["items"])
    if requested > per_order:
        raise conflict("order_limit", "Too many tickets in one order")
    expire_due(fields["event_id"])
    now = timezone.now()
    with transaction.atomic():
        types = _lock_types([item["ticket_type_id"] for item in fields["items"]])
        if not discovery._visible().filter(event_id=fields["event_id"]).exists():  # published, organizer verified
            raise not_found()
        lines = []
        for item in fields["items"]:
            ticket_type = types.get(item["ticket_type_id"])
            if ticket_type is None or str(ticket_type.event_id) != str(fields["event_id"]):
                raise not_found()
            if ticket_type.state != T.ACTIVE or not _on_sale(ticket_type, now):
                raise conflict("ticket_type_unavailable", "A ticket type is not on sale")
            remaining = ticket_type.quantity_total - ticket_type.quantity_reserved - ticket_type.quantity_sold
            if remaining < item["quantity"]:
                raise conflict("sold_out", "Not enough tickets are available")
            lines.append((ticket_type, item["quantity"]))
        currencies = {ticket_type.currency for ticket_type, _ in lines}
        if len(currencies) != 1:
            raise conflict("currency_mismatch", "One reservation holds one currency")
        held = sum(ReservationItem.objects.filter(reservation__event_id=fields["event_id"],
                                                  reservation__account_id=ctx.actor_id,
                                                  reservation__state=RS.ACTIVE).values_list("quantity", flat=True))
        if held + requested > per_account:
            raise conflict("account_limit", "Too many tickets held for this event")
        currency = currencies.pop()
        money_view(0, currency)  # the currency must still be in policy
        total = sum(ticket_type.price_minor * quantity for ticket_type, quantity in lines)
        reservation = Reservation.objects.create(
            event_id=fields["event_id"], account_id=ctx.actor_id, currency=currency, total_minor=total,
            pricing_snapshot_hash=_snapshot(fields["event_id"], currency, lines, total), expires_at=now + hold)
        for ticket_type, quantity in lines:
            ReservationItem.objects.create(reservation=reservation, ticket_type=ticket_type, quantity=quantity,
                                           unit_price_minor=ticket_type.price_minor)
            TicketType.objects.filter(pk=ticket_type.id).update(
                quantity_reserved=F("quantity_reserved") + quantity)
        security_audit.record("events.reservation_created", ctx.actor_id, "account", ctx.actor_id)
    return Result(202, _reservation_view(reservation))


def _own(ctx, reservation_id):
    reservation = Reservation.objects.filter(pk=reservation_id, account_id=ctx.actor_id).first()
    if reservation is None:
        raise not_found()
    return reservation


@operation("reservation_get", roles=CUSTOMER, budget="read")
def reservation_get(ctx, data):
    fields = parse(data, {"reservation_id": (uuid_text, True)})
    reservation = _own(ctx, fields["reservation_id"])
    if reservation.state == RS.ACTIVE and reservation.expires_at <= timezone.now():
        with transaction.atomic():
            _expire_one(reservation.id, timezone.now())
        reservation.refresh_from_db()
    return Result(200, _reservation_view(reservation))


@operation("reservation_release", roles=CUSTOMER, idempotent=True, budget="reserve")
def reservation_release(ctx, data):
    fields = parse(data, {"reservation_id": (uuid_text, True)})
    found = _own(ctx, fields["reservation_id"])
    now = timezone.now()
    with transaction.atomic():
        _lock_types(list(found.items.values_list("ticket_type_id", flat=True)))
        reservation = Reservation.objects.select_for_update().get(pk=found.pk)
        if reservation.state != RS.ACTIVE:
            raise conflict("state_conflict", "Only an active reservation can be released")
        if reservation.expires_at > now and Order.objects.filter(reservation=reservation).exists():
            raise conflict("order_pending", "Cancel the order to release its tickets")
        expired = reservation.expires_at <= now
        _end(reservation, RS.EXPIRED if expired else RS.RELEASED, now)
        if not expired:
            security_audit.record("events.reservation_released", ctx.actor_id, "account", ctx.actor_id)
    if expired:  # the hold had already lapsed: it is recorded as expired (committed), and the caller is told so
        return Result(409, {"detail": "The reservation has expired", "code": "reservation_expired"})
    return Result(204, None)
