"""E6: tickets, signed QR credentials and online check-in (DOC-205 ticket lifecycle; EV-R-070 to EV-R-077;
DR-EV-40, DR-EV-41 and DR-EV-43 recommendations).

Tickets exist only once Finance has confirmed payment (finance_facts.py). A buyer reads their own tickets and, while a
ticket can still admit, its credential. Nothing here shows a buyer's identity to an organizer.

Check-in is online only (EV-R-077). The scanner must be an owner or manager of the event's organizer, or a `checkin`
member explicitly assigned to the event; anyone else gets 404 before the body is read. Each scan is one transaction
under a row lock on the ticket: the first valid scan admits, every later one answers `already_admitted` with the first
admission's time and gate (EV-R-073). A forged, altered, superseded or unknown credential is `invalid`; a ticket of
another event is `wrong_event`; revoked and refunded tickets never admit (EV-R-064, EV-R-074); outside the event's
check-in window, or while the event or its organizer is not in good standing, the answer is `not_open`. Every scan is
recorded, admitted or refused, ids and codes only (EV-R-075), with Audit evidence. Scan answers carry the result and
the prior admission's time and gate, and the ticket type, never the buyer (EV-R-076). The ticket type (id and name)
is shown only when the ticket is for the scanned event and is admitted now or was before; a ticket of another event
or a refused ticket shows nothing about itself.
"""
from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from . import authz, credentials, policy, security_audit
from .api import Result, operation
from .drafts import ORGANIZER, _event, _writable
from .errors import ApiError, conflict, invalid, not_found
from .models import CheckinAssignment, CheckinAttempt, Event, EventRevision, Order, Organizer, Ticket
from .ticketing import _page
from .validation import PAGE, code_text, instant, parse, uuid_text

CUSTOMER, TEAM = authz.CUSTOMER, authz.OWNER_OR_MANAGER
E, TS, RES = Event.State, Ticket.State, CheckinAttempt.Result
ADMISSION = {TS.ISSUED: "not_admitted", TS.ADMITTED: "admitted", TS.REVOKED: "revoked", TS.REFUNDED: "refunded"}
# A ticket admits only while its event is live: published, or unpublished back to approved after sales (unpublishing
# only removes the public listing). Suspended, cancelled and completed events never admit.
ADMITTING_EVENT = (E.PUBLISHED, E.APPROVED)
NOT_ADMITTING_ORGANIZER = (Organizer.State.SUSPENDED, Organizer.State.CLOSED)
ASSIGNABLE_EVENT = (E.DRAFT, E.IN_REVIEW, E.CHANGES_REQUESTED, E.APPROVED, E.PUBLISHED, E.UNPUBLISHED)


def _schedule(event_id, cache=None):
    """(title, starts_at, ends_at) from the event's approved content only: the latest approved revision.

    Unreviewed content is never shown or used. An event without an approved revision cannot have sold tickets; if one
    is ever met, the caller refuses (503 for a read, `not_open` for a scan) rather than guess."""
    if cache is not None and event_id in cache:
        return cache[event_id]
    revision = (EventRevision.objects.filter(event_id=event_id, state=EventRevision.State.APPROVED)
                .order_by("-number").first())
    if revision is None:
        raise ApiError(503, "Event details are unavailable", "service_unavailable")
    candidate = revision.candidate
    value = (candidate["title"], instant(candidate["starts_at"]), instant(candidate["ends_at"]))
    if cache is not None:
        cache[event_id] = value
    return value


def ticket_view(ticket, cache=None):
    title, starts_at, _ = _schedule(ticket.event_id, cache)
    return {"id": str(ticket.id), "state": ticket.state, "version": ticket.version, "event_id": str(ticket.event_id),
            "order_id": str(ticket.order_id), "ticket_type_id": str(ticket.ticket_type_id), "event_title": title,
            "starts_at": starts_at.isoformat(), "admission_state": ADMISSION[ticket.state]}


def _order_in_exception(ticket):
    """A contradictory or mismatched Finance fact put the order in exception: its tickets do not admit until
    reconciliation decides (fail closed)."""
    return Order.objects.filter(pk=ticket.order_id, state=Order.State.EXCEPTION).exists()


def _own(ctx, ticket_id):
    ticket = Ticket.objects.filter(pk=ticket_id, account_id=ctx.actor_id).first()
    if ticket is None:
        raise not_found()
    return ticket


# ---- the buyer ------------------------------------------------------------------------------------------------------
@operation("ticket_list", roles=CUSTOMER, budget="read")
def ticket_list(ctx, data):
    fields = parse(data, PAGE)
    cache = {}
    return Result(200, _page(Ticket.objects.filter(account_id=ctx.actor_id), fields,
                             lambda ticket: ticket_view(ticket, cache)))


@operation("ticket_get", roles=CUSTOMER, budget="read")
def ticket_get(ctx, data):
    fields = parse(data, {"ticket_id": (uuid_text, True)})
    return Result(200, ticket_view(_own(ctx, fields["ticket_id"])))


@operation("ticket_credential", roles=CUSTOMER, budget="read")
def ticket_credential(ctx, data):
    """The signed credential the app renders as a QR code (DOC-205 P2Credential). Not stored and not replayed."""
    fields = parse(data, {"ticket_id": (uuid_text, True)})
    ticket = _own(ctx, fields["ticket_id"])
    if ticket.state in (TS.REVOKED, TS.REFUNDED) or _order_in_exception(ticket):
        # The same tickets a scan refuses: the buyer is told now, not at the door.
        raise conflict("ticket_not_valid", "This ticket can no longer admit")
    _, closes_after_end = policy.checkin_window()
    _, _, ends_at = _schedule(ticket.event_id)
    return Result(200, {"ticket_id": str(ticket.id), "event_id": str(ticket.event_id),
                        "credential": credentials.issue(ticket),
                        "expires_at": (ends_at + closes_after_end).isoformat()})


# ---- the organizer team: check-in assignments -----------------------------------------------------------------------
ASSIGNMENT = {**ORGANIZER, "event_id": (uuid_text, True), "account_id": (uuid_text, True)}


def _member_view(membership):
    return {"id": str(membership.id), "account_id": str(membership.account_id), "role": membership.role,
            "state": membership.state, "joined_at": membership.joined_at.isoformat()}


@operation("checkin_staff_assign", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=TEAM)
def checkin_staff_assign(ctx, data):
    """Assign one of the organizer's `checkin` members to scan one event (DOC-205 checkin-staff POST)."""
    fields = parse(data, ASSIGNMENT)
    with transaction.atomic():
        organizer = authz.lock_organizer(fields["organizer_id"])
        authz.require_member(ctx.actor_id, organizer.id, TEAM)
        _writable(organizer)
        event = _event(organizer, fields["event_id"])
        if event.state not in ASSIGNABLE_EVENT:
            raise conflict("state_conflict", "The event's state does not allow check-in staff changes")
        membership = authz.checkin_member(organizer, fields["account_id"])
        if membership is None:
            raise conflict("not_checkin_member", "Only an active check-in member can be assigned")
        if CheckinAssignment.objects.filter(event=event, account_id=membership.account_id,
                                            state=CheckinAssignment.State.ACTIVE).exists():
            raise conflict("already_assigned", "This member is already assigned to the event")
        CheckinAssignment.objects.create(event=event, membership=membership, account_id=membership.account_id,
                                         assigned_by_account_id=ctx.actor_id)
        security_audit.record("events.checkin_staff_assigned", ctx.actor_id, "organizer", organizer.id)
    return Result(202, _member_view(membership))


@operation("checkin_staff_remove", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=TEAM)
def checkin_staff_remove(ctx, data):
    """End an assignment at once: the next scan by that member is refused (DOC-205 checkin-staff DELETE)."""
    fields = parse(data, ASSIGNMENT)
    with transaction.atomic():
        organizer = authz.lock_organizer(fields["organizer_id"])
        authz.require_member(ctx.actor_id, organizer.id, TEAM)
        event = _event(organizer, fields["event_id"])
        assignment = CheckinAssignment.objects.select_for_update().filter(
            event=event, account_id=fields["account_id"], state=CheckinAssignment.State.ACTIVE).first()
        if assignment is None:
            raise not_found()
        assignment.state, assignment.removed_at = CheckinAssignment.State.REMOVED, timezone.now()
        assignment.save(update_fields=["state", "removed_at"])
        security_audit.record("events.checkin_staff_removed", ctx.actor_id, "organizer", organizer.id)
    return Result(204, None)


# ---- scanning -------------------------------------------------------------------------------------------------------
def _scan_event(actor_id, data, *, lock=False):
    """The event the caller may scan, else 404. A body that names no well-formed event id is 404 too, so nothing about
    the request is judged before entitlement."""
    event_id = data.get("event_id") if isinstance(data, dict) else None
    try:
        event_id = uuid_text(event_id)
    except ApiError:
        raise not_found() from None
    event = Event.objects.select_related("organizer").filter(pk=event_id).first()
    if event is None:
        raise not_found()
    authz.require_scanner(actor_id, event, lock=lock)
    return event


def _may_scan(actor_id, data):
    """Dispatcher pre-gate: runs before the body, the idempotency key or a stored replay is looked at."""
    _scan_event(actor_id, data)


def _gate(value):
    return code_text(value)


def _open(event, now):
    if event.state not in ADMITTING_EVENT or event.organizer.state in NOT_ADMITTING_ORGANIZER:
        return False
    opens_before, closes_after = policy.checkin_window()
    try:
        _, starts_at, ends_at = _schedule(event.id)
    except ApiError:
        return False  # no approved schedule: never admit on a guess
    return starts_at - opens_before <= now <= ends_at + closes_after


def _judge(event, parsed, now):
    """(result, ticket) for one scan; the caller holds the transaction. Admits at most once under the row lock."""
    if parsed is None:
        return RES.INVALID, None
    ticket_id, event_id, credential_version = parsed
    ticket = Ticket.objects.select_for_update().filter(pk=ticket_id).first()
    if ticket is None or ticket.event_id != event_id or ticket.credential_version != credential_version:
        return RES.INVALID, None  # forged ids cannot pass the MAC; this is a superseded or orphaned credential
    if ticket.event_id != event.id:
        return RES.WRONG_EVENT, ticket
    if ticket.state == TS.REVOKED:
        return RES.REVOKED, ticket
    if ticket.state == TS.REFUNDED:
        return RES.REFUNDED, ticket
    if _order_in_exception(ticket):
        return RES.REVOKED, ticket
    if not _open(event, now):
        return RES.NOT_OPEN, ticket
    if ticket.state == TS.ADMITTED:
        return RES.ALREADY_ADMITTED, ticket
    return RES.ADMITTED, ticket


@operation("checkin", roles=CUSTOMER, idempotent=True, budget="checkin", authorize=_may_scan)
def checkin(ctx, data):
    """One online scan (DOC-205 p2_post_events_event_checkin). Refusals are answers, not errors: 202 either way.

    The dispatcher has already refused anyone who may not scan this event, before any replay. Inside the transaction
    the entitlement is checked again with the membership and assignment rows locked, so a removal and a scan are
    ordered: whichever commits first decides."""
    fields = parse(data, {"event_id": (uuid_text, True), "credential": (lambda v: v, True), "gate": (_gate, False)})
    if not isinstance(fields["credential"], str) or not 1 <= len(fields["credential"]) <= 4096:
        raise invalid()
    parsed = credentials.read(fields["credential"])  # 503 when no key is configured: nothing is judged or recorded
    gate = fields.get("gate", "")
    with transaction.atomic():
        event = _scan_event(ctx.actor_id, data, lock=True)
        result, ticket = _judge(event, parsed, timezone.now())
        now = timezone.now()  # after every lock is held: the admission time is when it became true
        if result == RES.ADMITTED:
            ticket.state, ticket.admitted_at, ticket.admitted_gate = TS.ADMITTED, now, gate
            ticket.admitted_by_account_id = ctx.actor_id
            ticket.version += 1
            ticket.save(update_fields=["state", "admitted_at", "admitted_gate", "admitted_by_account_id", "version"])
        CheckinAttempt.objects.create(event=event, ticket=ticket, scanner_account_id=ctx.actor_id, result=result,
                                      gate=gate, created_at=now)
        security_audit.record("events.checkin_admitted" if result == RES.ADMITTED else "events.checkin_refused",
                              ctx.actor_id, "organizer", event.organizer_id)
    body = {"result": result}
    if result in (RES.ADMITTED, RES.ALREADY_ADMITTED):
        body["admitted_at"] = ticket.admitted_at.isoformat()
        if ticket.admitted_gate:
            body["gate"] = ticket.admitted_gate
        body["ticket_type"] = {"id": str(ticket.ticket_type_id), "name": ticket.ticket_type.name}
    return Result(202, body)


@operation("checkin_summary", roles=CUSTOMER, budget="read", authorize=_may_scan)
def checkin_summary(ctx, data):
    """Counts only (DOC-205 P2Counters): tickets by admission state and refused scans; never a buyer."""
    event = _scan_event(ctx.actor_id, data)
    parse(data, {"event_id": (uuid_text, True)})
    counts = {state: 0 for state in ("issued", "admitted", "revoked", "refunded")}
    for row in Ticket.objects.filter(event=event).values("state").annotate(n=Count("id")):
        counts[row["state"]] = row["n"]
    counts["scans_refused"] = CheckinAttempt.objects.filter(event=event).exclude(result=RES.ADMITTED).count()
    return Result(200, {"as_of": timezone.now().isoformat(), "counts": counts})
