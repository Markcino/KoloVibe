"""E6: tickets, signed QR credentials and online check-in (DOC-205 ticket lifecycle; EV-R-070 to EV-R-077;
DR-EV-40, DR-EV-41 and DR-EV-43 recommendations).

Tickets exist only once Finance has confirmed payment (finance_facts.py). A buyer reads their own tickets and, while a
ticket can still admit, its credential, and may replace that credential (reissue), which invalidates every earlier one.
Staff with a `fraud_review` grant may revoke an issued ticket (EV-R-074). Nothing here shows a buyer's identity to an
organizer.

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

from . import authz, credentials, policy, security_audit, step_up
from .api import Result, operation
from .drafts import ORGANIZER, _event, _writable
from .errors import ApiError, conflict, invalid, not_found
from .models import (CheckinAssignment, CheckinAttempt, Event, EventRevision, Order, Organizer,
                     RefundRequest, RefundRequestTicket, Ticket, TicketRevocation)
from .ticketing import _page
from .validation import PAGE, code_text, instant, parse, uuid_text, version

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


def _refund_in_flight(ticket):
    """An approved refund, or one with Finance, names this ticket: it neither shows a credential nor admits, so a
    ticket is never both used and refunded (issue 319)."""
    return RefundRequestTicket.objects.filter(ticket=ticket, open=True, refund__state__in=(
        RefundRequest.State.APPROVED, RefundRequest.State.PROCESSING)).exists()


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
    if ticket.state in (TS.REVOKED, TS.REFUNDED) or _order_in_exception(ticket) or _refund_in_flight(ticket):
        # The same tickets a scan refuses: the buyer is told now, not at the door.
        raise conflict("ticket_not_valid", "This ticket can no longer admit")
    _, closes_after_end = policy.checkin_window()
    _, _, ends_at = _schedule(ticket.event_id)
    with transaction.atomic():  # the signing key's use is recorded with the credential (DEC-P2-27 O3)
        credential = credentials.issue(ticket, ends_at)
    return Result(200, {"ticket_id": str(ticket.id), "event_id": str(ticket.event_id), "credential": credential,
                        "expires_at": (ends_at + closes_after_end).isoformat()})


@operation("ticket_credential_reissue", roles=CUSTOMER, idempotent=True, budget="edit")
def ticket_credential_reissue(ctx, data):
    """Replace the buyer's credential, for example after a screenshot was shared (DOC-205
    p2_post_tickets_id_credential_reissue). Raising `credential_version` makes every earlier credential `invalid` at
    the next scan. The answer is the ticket, never the credential: an idempotent replay must not hand out a stored
    credential, so the app fetches the new one from the credential read."""
    fields = parse(data, {"ticket_id": (uuid_text, True), "version": (version, True)})
    with transaction.atomic():
        ticket = Ticket.objects.select_for_update().filter(pk=fields["ticket_id"], account_id=ctx.actor_id).first()
        if ticket is None:
            raise not_found()
        if ticket.version != fields["version"]:
            raise conflict("stale_version", "The ticket changed; reload and retry")
        if ticket.state != TS.ISSUED or _order_in_exception(ticket):
            raise conflict("ticket_not_valid", "This ticket can no longer admit")
        ticket.credential_version += 1
        ticket.version += 1
        ticket.save(update_fields=["credential_version", "version"])
        security_audit.record("events.ticket_credential_reissued", ctx.actor_id, "account", ctx.actor_id)
    return Result(202, ticket_view(ticket))


# ---- staff: the ticket a revocation names --------------------------------------------------------------------------
@operation("ticket_staff_get", roles=authz.STAFF, mfa=True, verified_email=True, budget="review")
def ticket_staff_get(ctx, data):
    """One ticket for staff (DOC-205 p2_get_admin_tickets_id): the `version` a revocation must name.

    The same entitlement as revocation (an active `fraud_review` grant covering the ticket's organizer, never a current
    or past member of it); anyone else gets the same 404 as an unknown id. The projection is the buyer's ticket view:
    no buyer identity and no credential. Every read leaves Audit evidence."""
    fields = parse(data, {"ticket_id": (uuid_text, True)})
    grant = policy.ticket_revocation_grant()  # the same DEC-P2-30 P5 grant that revocation needs
    ticket = Ticket.objects.select_related("event").filter(pk=fields["ticket_id"]).first()
    if ticket is None or not authz.may_review(ctx.actor_id, grant, ticket.event.organizer_id):
        raise not_found()
    view = ticket_view(ticket)
    with transaction.atomic():
        security_audit.record("events.ticket_case_read", ctx.actor_id, "organizer", ticket.event.organizer_id)
    return Result(200, view)


# ---- staff: revocation ----------------------------------------------------------------------------------------------
@operation("ticket_revoke", roles=authz.STAFF, mfa=True, verified_email=True, idempotent=True, budget="admin")
def ticket_revoke(ctx, data):
    """Revoke one issued ticket (EV-R-074; DOC-205 p2_post_admin_tickets_id_revoke): the next scan is `revoked`.

    Staff only, MFA and step-up, with an active `fraud_review` grant covering the ticket's organizer and no current
    or past membership of it; anyone else gets 404. Only an issued ticket can be revoked: admission already happened,
    and a refunded or revoked ticket is already final. The reason code comes from the staff enforcement vocabulary
    (DR-EV-13). Revocation starts no refund: a refund is a separate, reviewed request (issue 319). DEC-P2-30 P5:
    organizers never revoke a single ticket (they refund buyers by cancelling the event); the policy must say so,
    and name `fraud_review` as the only staff grant, or every revocation answers 503."""
    fields = parse(data, {"ticket_id": (uuid_text, True), "version": (version, True),
                          "reason_code": (code_text, True)})
    if fields["reason_code"] not in policy.vocabulary("enforcement_reason_codes"):
        raise invalid()
    grant = policy.ticket_revocation_grant()  # DEC-P2-30 P5: fraud_review staff only, never an organizer
    step_up.require(ctx, "p2_post_admin_tickets_id_revoke", fields["ticket_id"], data)
    with transaction.atomic():
        ticket = Ticket.objects.select_for_update().select_related("event").filter(pk=fields["ticket_id"]).first()
        if ticket is None or not authz.may_review(ctx.actor_id, grant, ticket.event.organizer_id):
            raise not_found()
        if ticket.version != fields["version"]:
            raise conflict("stale_version", "The ticket changed; reload and retry")
        if ticket.state != TS.ISSUED:
            raise conflict("state_conflict", "Only an issued ticket can be revoked")
        ticket.state = TS.REVOKED
        ticket.credential_version += 1
        ticket.version += 1
        ticket.save(update_fields=["state", "credential_version", "version"])
        TicketRevocation.objects.create(ticket=ticket, actor_account_id=ctx.actor_id,
                                        reason_code=fields["reason_code"])
        security_audit.record("events.ticket_revoked", ctx.actor_id, "organizer", ticket.event.organizer_id)
    return Result(202, ticket_view(ticket))


# ---- the organizer team: check-in assignments -----------------------------------------------------------------------
ASSIGNMENT = {**ORGANIZER, "event_id": (uuid_text, True), "account_id": (uuid_text, True)}


def _member_view(membership):
    from .present import member_view
    return member_view(membership)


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


@operation("checkin_assignment_list_mine", roles=CUSTOMER, budget="read")
def checkin_assignment_list_mine(ctx, data):
    """The caller's own active check-in assignments, so a check-in-only member can find the events they scan.

    Only assignments whose membership is still active are listed. Event content comes from the public listing alone,
    so nothing of an unpublished draft or revision reaches a check-in member: before publication (or after it ends)
    the title and times are null and the state says why the event cannot be scanned."""
    fields = parse(data, PAGE)
    query = (CheckinAssignment.objects.select_related("event__organizer", "event__listing")
             .filter(account_id=ctx.actor_id, state=CheckinAssignment.State.ACTIVE,
                     membership__state=authz.ACTIVE, membership__account_id=ctx.actor_id))

    def view(assignment):
        event = assignment.event
        listing = getattr(event, "listing", None)
        return {"id": str(assignment.id), "event_id": str(event.id), "organizer_id": str(event.organizer_id),
                "organizer_display_name": event.organizer.display_name, "event_state": event.state,
                "title": listing.title if listing else None,
                "starts_at": listing.starts_at.isoformat() if listing else None,
                "ends_at": listing.ends_at.isoformat() if listing else None,
                "timezone": listing.timezone if listing else None,
                "assigned_at": assignment.assigned_at.isoformat()}

    return Result(200, _page(query, fields, view))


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


def _may_scan(ctx, data):
    """Dispatcher pre-gate: runs before the body, the idempotency key or a stored replay is looked at."""
    _scan_event(ctx.actor_id, data)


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
    if _refund_in_flight(ticket):
        return RES.REFUNDED, ticket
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
