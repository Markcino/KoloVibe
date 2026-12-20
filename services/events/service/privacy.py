"""Events privacy handling: revoke mutable authority, preserve financial and safety evidence."""
import uuid

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from .events import (
    ERASURE_CONFIRMED, ERASURE_REQUESTED, EXPORT_DELIVERED, EXPORT_REQUESTED, SERVICE,
    accept_once, record_reply,
)
from .models import (
    AuditEvent, CheckinAssignment, CheckinAttempt, Event, EventEnforcement, EventReviewDecision,
    EventRevision, EventsGrant, FinanceFact, Order, Organizer, OrganizerInvitation, OrganizerMembership,
    Reservation, Ticket, TicketDispute, VerificationDecision, VerificationEvidence,
    VerificationCase,
)

EXPORT_ROW_LIMIT = 5000


def _request(payload):
    if not isinstance(payload, dict) or set(payload) != {"request_id", "account_id", "service"} \
            or payload["service"] != SERVICE:
        raise ValueError("Invalid Events privacy request")
    for field in ("request_id", "account_id"):
        try:
            if str(uuid.UUID(payload[field])) != payload[field]:
                raise ValueError
        except (KeyError, TypeError, ValueError, AttributeError):
            raise ValueError("Invalid Events privacy request") from None
    return payload["request_id"], payload["account_id"]


def erase(event_id, payload):
    request_id, account_id = _request(payload)
    with transaction.atomic():
        if not accept_once(event_id, ERASURE_REQUESTED):
            return False
        now = timezone.now()
        memberships = OrganizerMembership.objects.filter(
            account_id=account_id, state="active").exclude(role=OrganizerMembership.Role.OWNER)
        counts = {"memberships_deactivated": memberships.update(
            state="removed", removed_at=now, version=F("version") + 1,
        )}
        # The member-chosen team display name is personal text: cleared on every membership, the owner's included.
        counts["member_display_names_cleared"] = OrganizerMembership.objects.filter(
            account_id=account_id, display_name__isnull=False).update(display_name=None)
        invitations = OrganizerInvitation.objects.filter(
            created_by_account_id=account_id, redeemed_at__isnull=True, revoked_at__isnull=True,
        )
        counts["invitations_revoked"] = invitations.update(revoked_at=now)
        grants = EventsGrant.objects.filter(account_id=account_id, state="active")
        counts["grants_revoked"] = grants.update(
            state="revoked", revoked_at=now, revoked_by_account_id=account_id,
            revoked_reason_code="privacy_erasure", version=F("version") + 1,
        )
        assignments = CheckinAssignment.objects.filter(account_id=account_id, state="active")
        counts["checkin_assignments_deactivated"] = assignments.update(state="removed", removed_at=now)
        retained = []
        checks = {
            "organizer_ownership": Organizer.objects.filter(created_by_account_id=account_id),
            "owner_memberships": OrganizerMembership.objects.filter(
                account_id=account_id, role=OrganizerMembership.Role.OWNER, state="active"),
            "verification_cases": VerificationCase.objects.filter(submitted_by_account_id=account_id),
            "verification_evidence": VerificationEvidence.objects.filter(
                case__submitted_by_account_id=account_id),
            "verification_decisions": VerificationDecision.objects.filter(decided_by_account_id=account_id),
            "event_history": Event.objects.filter(created_by_account_id=account_id),
            "event_content_revisions": EventRevision.objects.filter(submitted_by_account_id=account_id),
            "review_decisions": EventReviewDecision.objects.filter(decided_by_account_id=account_id),
            "enforcement_evidence": EventEnforcement.objects.filter(actor_account_id=account_id),
            "reservations": Reservation.objects.filter(account_id=account_id),
            "order_and_ticket_evidence": Order.objects.filter(account_id=account_id),
            "checkin_evidence": CheckinAttempt.objects.filter(scanner_account_id=account_id),
            "finance_facts": FinanceFact.objects.filter(order_id__in=Order.objects.filter(
                account_id=account_id).values("id")),
            "audit_events": AuditEvent.objects.filter(actor_id=account_id),
        }
        retained = [name for name, queryset in checks.items() if queryset.exists()]
        record_reply(
            ERASURE_CONFIRMED,
            {"request_id": request_id, "account_id": account_id, "service": SERVICE,
             "counts": counts, "retained": retained},
            account_id=account_id, correlation_id=request_id,
        )
        return True


# ---- Access export ---------------------------------------------------------
def _plain(value):
    if isinstance(value, uuid.UUID):
        return str(value)
    return value.isoformat() if hasattr(value, "isoformat") else value


def _rows(queryset, fields):
    rows = list(queryset.order_by("pk").values_list(*fields)[:EXPORT_ROW_LIMIT + 1])
    return [
        {field.replace("__", "_"): _plain(value) for field, value in zip(fields, row)}
        for row in rows[:EXPORT_ROW_LIMIT]
    ], len(rows) > EXPORT_ROW_LIMIT


def export(event_id, payload):
    request_id, account_id = _request(payload)
    with transaction.atomic():
        if not accept_once(event_id, EXPORT_REQUESTED):
            return False
        tables = {
            "memberships": (
                OrganizerMembership.objects.filter(account_id=account_id),
                ("organizer_id", "role", "state", "display_name"),
            ),
            "organizers_created": (
                Organizer.objects.filter(created_by_account_id=account_id),
                ("id", "state", "verification_state"),
            ),
            "grants": (
                EventsGrant.objects.filter(account_id=account_id),
                ("id", "grant", "state"),
            ),
            "invitations": (
                OrganizerInvitation.objects.filter(Q(created_by_account_id=account_id)
                                                    | Q(redeemed_by_account_id=account_id)),
                ("id", "organizer_id", "role"),
            ),
            "events_created": (
                Event.objects.filter(created_by_account_id=account_id),
                ("id", "organizer_id", "state"),
            ),
            "reservations": (
                Reservation.objects.filter(account_id=account_id),
                ("id", "event_id", "state", "currency"),
            ),
            "orders": (
                Order.objects.filter(account_id=account_id),
                ("id", "event_id", "state", "currency", "payment_id"),
            ),
            "tickets": (
                Ticket.objects.filter(account_id=account_id),
                ("id", "order_id", "event_id", "ticket_type_id", "sequence", "state"),
            ),
            "ticket_disputes": (  # issue 319 slice B: the buyer's own disputes, ids and codes only
                TicketDispute.objects.filter(account_id=account_id),
                ("id", "ticket_id", "state", "reason_code", "outcome"),
            ),
            "checkin_assignments": (
                CheckinAssignment.objects.filter(account_id=account_id),
                ("id", "event_id", "state"),
            ),
            "checkin_attempts": (
                CheckinAttempt.objects.filter(scanner_account_id=account_id),
                ("id", "event_id", "ticket_id", "result", "gate"),
            ),
        }
        data, truncated = {}, []
        for name, (queryset, fields) in tables.items():
            data[name], cut = _rows(queryset, fields)
            if cut:
                truncated.append(name)
        withheld = {
            "verification_evidence": VerificationEvidence.objects.filter(case__submitted_by_account_id=account_id),
            "verification_decisions": VerificationDecision.objects.filter(decided_by_account_id=account_id),
            "event_content": EventRevision.objects.filter(submitted_by_account_id=account_id),
            "review_decisions": EventReviewDecision.objects.filter(decided_by_account_id=account_id),
            "finance_evidence": FinanceFact.objects.filter(order_id__in=Order.objects.filter(
                account_id=account_id).values("id")),
            "reservation_amounts": Reservation.objects.filter(account_id=account_id),
            "order_amounts": Order.objects.filter(account_id=account_id),
            "ticket_credentials": Ticket.objects.filter(account_id=account_id),
            "audit_events": AuditEvent.objects.filter(actor_id=account_id),
        }
        record_reply(
            EXPORT_DELIVERED,
            {"request_id": request_id, "account_id": account_id, "service": SERVICE, "data": data,
             "withheld": [name for name, rows in withheld.items() if rows.exists()],
             "truncated": truncated},
            account_id=account_id, correlation_id=request_id,
        )
        return True
