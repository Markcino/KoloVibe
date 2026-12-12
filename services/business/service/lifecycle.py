"""DEC-P2-27 O9: ownership transfer (DR-BZ-08) and closure (DR-BZ-25, DR-BZ-28).

Transfer: the owner offers the business to one of its active staff with a step-up proof; the staff member accepts with
their own step-up proof and a verified email. Either of them can cancel until the cancellation window ends, and only
then do the roles swap: the recipient becomes the owner and the previous owner stays on as staff, free to leave.
Nothing changes hands before that moment, so a stolen session cannot complete a transfer quietly.

Closure: the owner closes with a step-up proof. The listing is hidden in the same transaction, conversations become
read-only, and any open transfer is cancelled. The owner can reopen within the reversible window, which restores the
earlier state. Inquiry threads of a business closed longer than the retention window are deleted by
`purge_closed_business_inquiries`; reviews stay, shown only under their pseudonymous labels. No outward links exist
in the first release, so closure has none to remove.

Every window is configuration (limits.py) and every change is audited in its own transaction.
"""
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from . import authz, limits, listings, security_audit, step_up
from .api import Result, operation
from .errors import ApiError, not_found
from .models import (Business, BusinessClosure, InquiryBlock, InquiryMessage, InquiryThread, OwnershipTransfer,
                     Review)
from .validation import parse, uuid_text

CUSTOMER = authz.CUSTOMER
OWNER, STAFF = authz.OWNER, authz.STAFF
T = OwnershipTransfer.State
OPEN_TRANSFER = (T.OFFERED, T.ACCEPTED)
SYSTEM = UUID(int=0)  # audit actor for changes made by the scheduled jobs rather than a person


def transfer_view(transfer, actor_id):
    return {"id": str(transfer.id), "state": transfer.state,
            "direction": "outgoing" if transfer.from_account_id == actor_id else "incoming",
            "created_at": transfer.created_at.isoformat(),
            "offer_expires_at": transfer.offer_expires_at.isoformat(),
            "accepted_at": transfer.accepted_at.isoformat() if transfer.accepted_at else None,
            "effective_at": transfer.effective_at.isoformat() if transfer.effective_at else None}


def closure_view(business, closure, now):
    return {"business_id": str(business.id), "state": business.state,
            "closed_at": closure.closed_at.isoformat() if closure else None,
            "reopen_until": closure.reopen_until.isoformat() if closure else None,
            "reopen_allowed": bool(closure and closure.reopened_at is None and now < closure.reopen_until)}


def _settle(transfer, now):
    """Bring one locked transfer up to date: lapse an unaccepted offer, complete an accepted one whose window ended."""
    if transfer.state == T.OFFERED and now >= transfer.offer_expires_at:
        transfer.state, transfer.finished_at = T.LAPSED, now
        transfer.save(update_fields=["state", "finished_at"])
        security_audit.record("business.transfer_lapsed", SYSTEM, "business", transfer.business_id)
    elif transfer.state == T.ACCEPTED and now >= transfer.effective_at:
        business = authz.lock_business(transfer.business_id)
        members = {m.account_id: m for m in authz.members_of(business)}
        giver, taker = members.get(transfer.from_account_id), members.get(transfer.to_account_id)
        if (business.state == Business.State.CLOSED or giver is None or giver.role != OWNER
                or taker is None or taker.role != STAFF):
            # The people or the business changed during the window: nothing is handed over.
            transfer.state, transfer.finished_at = T.CANCELLED, now
            transfer.save(update_fields=["state", "finished_at"])
            security_audit.record("business.transfer_cancelled", SYSTEM, "business", business.id)
            return
        authz.revoke(giver)
        authz.revoke(taker)
        authz.grant(business, transfer.to_account_id, OWNER, transfer.from_account_id)
        former = authz.grant(business, transfer.from_account_id, STAFF, transfer.from_account_id)
        former.label = "Former owner"
        former.save(update_fields=["label"])
        transfer.state, transfer.finished_at = T.COMPLETED, now
        transfer.save(update_fields=["state", "finished_at"])
        security_audit.record("business.transfer_completed", SYSTEM, "business", business.id)
        security_audit.record("business.membership_granted", transfer.to_account_id, "business", business.id)


def _open_transfer(business_id, *, lock=True):
    query = OwnershipTransfer.objects.filter(business_id=business_id, state__in=OPEN_TRANSFER)
    return (query.select_for_update() if lock else query).first()


def settle_due(now=None):
    """Lapse expired offers and complete transfers whose cancellation window has ended. Returns counts by state."""
    now = now or timezone.now()
    counts = {}
    due = list(OwnershipTransfer.objects.filter(state__in=OPEN_TRANSFER).values_list("id", flat=True)[:500])
    for ident in due:
        with transaction.atomic():
            transfer = OwnershipTransfer.objects.select_for_update().filter(pk=ident, state__in=OPEN_TRANSFER).first()
            if transfer is None:
                continue
            _settle(transfer, now)
            if transfer.state not in OPEN_TRANSFER:
                counts[transfer.state] = counts.get(transfer.state, 0) + 1
    return counts


@operation("transfer_get", roles=CUSTOMER, budget="read", member_roles=(OWNER, STAFF))
def transfer_get(ctx, data):
    """The open transfer the caller is part of, or none. Staff who are not the recipient see none."""
    fields = parse(data, {"business_id": (uuid_text, True)})
    with transaction.atomic():
        authz.require_member(ctx.actor_id, fields["business_id"], (OWNER, STAFF))
        transfer = _open_transfer(fields["business_id"])
        if transfer is not None:
            _settle(transfer, timezone.now())
        if transfer is None or transfer.state not in OPEN_TRANSFER or ctx.actor_id not in (
                transfer.from_account_id, transfer.to_account_id):
            return Result(200, {"transfer": None})
        return Result(200, {"transfer": transfer_view(transfer, ctx.actor_id)})


@operation("transfer_offer", roles=CUSTOMER, idempotent=True, member_roles=(OWNER,))
def transfer_offer(ctx, data):
    fields = parse(data, {"business_id": (uuid_text, True), "member_id": (uuid_text, True)})
    authz.require_member(ctx.actor_id, fields["business_id"], (OWNER,))
    step_up.require(ctx, "business.ownership_transfer", fields["business_id"])
    now = timezone.now()
    with transaction.atomic():
        business = authz.lock_business(fields["business_id"])
        if business.state == Business.State.CLOSED:
            raise ApiError(409, "Business is closed", "business_closed")
        existing = _open_transfer(business.id)
        if existing is not None:
            _settle(existing, now)
            if existing.state in OPEN_TRANSFER:
                raise ApiError(409, "A transfer is already in progress", "transfer_open")
        target = authz.members_of(business).filter(pk=fields["member_id"]).first()
        if target is None:
            raise not_found()
        if target.role != STAFF:
            raise ApiError(409, "Ownership can pass only to an active staff member", "transfer_target")
        transfer = OwnershipTransfer.objects.create(
            business=business, from_account_id=ctx.actor_id, to_account_id=target.account_id,
            offer_expires_at=now + limits.TRANSFER_OFFER_TTL)
        security_audit.record("business.transfer_offered", ctx.actor_id, "business", business.id)
    return Result(201, {"transfer": transfer_view(transfer, ctx.actor_id)})


@operation("transfer_accept", roles=CUSTOMER, verified_email=True, idempotent=True, member_roles=(STAFF,))
def transfer_accept(ctx, data):
    fields = parse(data, {"business_id": (uuid_text, True)})
    authz.require_member(ctx.actor_id, fields["business_id"], (STAFF,))
    step_up.require(ctx, "business.ownership_transfer", fields["business_id"])
    now = timezone.now()
    with transaction.atomic():
        authz.lock_business(fields["business_id"])
        transfer = _open_transfer(fields["business_id"])
        if transfer is not None:
            _settle(transfer, now)
        if transfer is None or transfer.state != T.OFFERED or transfer.to_account_id != ctx.actor_id:
            raise not_found()  # another person's or no offer looks the same
        transfer.state, transfer.accepted_at = T.ACCEPTED, now
        transfer.effective_at = now + limits.TRANSFER_CANCELLATION_WINDOW
        transfer.save(update_fields=["state", "accepted_at", "effective_at"])
        security_audit.record("business.transfer_accepted", ctx.actor_id, "business", transfer.business_id)
    return Result(200, {"transfer": transfer_view(transfer, ctx.actor_id)})


@operation("transfer_cancel", roles=CUSTOMER, idempotent=True, member_roles=(OWNER, STAFF))
def transfer_cancel(ctx, data):
    """Either party stops an open transfer before it takes effect. Stopping is always safe, so no step-up."""
    fields = parse(data, {"business_id": (uuid_text, True)})
    now = timezone.now()
    with transaction.atomic():
        authz.require_member(ctx.actor_id, fields["business_id"], (OWNER, STAFF), lock=True)
        transfer = _open_transfer(fields["business_id"])
        if transfer is not None:
            _settle(transfer, now)
        if (transfer is None or transfer.state not in OPEN_TRANSFER
                or ctx.actor_id not in (transfer.from_account_id, transfer.to_account_id)):
            raise not_found()
        transfer.state, transfer.finished_at, transfer.cancelled_by_account_id = T.CANCELLED, now, ctx.actor_id
        transfer.save(update_fields=["state", "finished_at", "cancelled_by_account_id"])
        security_audit.record("business.transfer_cancelled", ctx.actor_id, "business", transfer.business_id)
    return Result(200, {"transfer": transfer_view(transfer, ctx.actor_id)})


@operation("closure_get", roles=CUSTOMER, budget="read", member_roles=(OWNER,))
def closure_get(ctx, data):
    fields = parse(data, {"business_id": (uuid_text, True)})
    business, _ = authz.require_member(ctx.actor_id, fields["business_id"], (OWNER,))
    closure = business.closures.filter(reopened_at__isnull=True).first()
    return Result(200, closure_view(business, closure, timezone.now()))


@operation("business_close", roles=CUSTOMER, idempotent=True, member_roles=(OWNER,))
def business_close(ctx, data):
    fields = parse(data, {"business_id": (uuid_text, True)})
    authz.require_member(ctx.actor_id, fields["business_id"], (OWNER,))
    step_up.require(ctx, "business.close", fields["business_id"])
    now = timezone.now()
    with transaction.atomic():
        business = authz.lock_business(fields["business_id"])
        if business.state == Business.State.CLOSED:
            raise ApiError(409, "Business is already closed", "business_closed")
        closure = BusinessClosure.objects.create(
            business=business, closed_by_account_id=ctx.actor_id, previous_state=business.state, closed_at=now,
            reopen_until=now + limits.CLOSURE_REVERSIBLE_WINDOW)
        business.state, business.closed_at = Business.State.CLOSED, now
        business.version += 1
        business.save(update_fields=["state", "closed_at", "version"])
        listings.refresh(business)  # hidden at once, in this transaction
        transfer = _open_transfer(business.id)
        if transfer is not None:
            transfer.state, transfer.finished_at, transfer.cancelled_by_account_id = T.CANCELLED, now, ctx.actor_id
            transfer.save(update_fields=["state", "finished_at", "cancelled_by_account_id"])
            security_audit.record("business.transfer_cancelled", ctx.actor_id, "business", business.id)
        security_audit.record("business.closed", ctx.actor_id, "business", business.id)
    return Result(200, closure_view(business, closure, now))


@operation("business_reopen", roles=CUSTOMER, idempotent=True, member_roles=(OWNER,))
def business_reopen(ctx, data):
    fields = parse(data, {"business_id": (uuid_text, True)})
    authz.require_member(ctx.actor_id, fields["business_id"], (OWNER,))
    step_up.require(ctx, "business.close", fields["business_id"])
    now = timezone.now()
    with transaction.atomic():
        business = authz.lock_business(fields["business_id"])
        closure = business.closures.select_for_update().filter(reopened_at__isnull=True).first()
        if business.state != Business.State.CLOSED or closure is None:
            raise ApiError(409, "Business is not closed", "business_open")
        if now >= closure.reopen_until or closure.inquiries_purged_at is not None:
            raise ApiError(409, "The time to reopen this business has passed", "reopen_expired")
        business.state, business.closed_at = closure.previous_state, None
        business.version += 1
        business.save(update_fields=["state", "closed_at", "version"])
        closure.reopened_at = now
        closure.save(update_fields=["reopened_at"])
        listings.refresh(business)  # listed again only if the owner's intent and eligibility still allow it
        security_audit.record("business.reopened", ctx.actor_id, "business", business.id)
    return Result(200, closure_view(business, None, now))


def purge_closed_inquiries(now=None, *, apply=False):
    """Delete inquiry threads, messages and blocks of businesses closed longer than the retention window."""
    now = now or timezone.now()
    due = BusinessClosure.objects.filter(reopened_at__isnull=True, inquiries_purged_at__isnull=True,
                                         closed_at__lte=now - limits.CLOSED_INQUIRY_RETENTION,
                                         business__state=Business.State.CLOSED)
    purged = []
    for closure_id in list(due.values_list("id", flat=True)[:100]):
        with transaction.atomic():
            closure = BusinessClosure.objects.select_for_update().select_related("business").get(pk=closure_id)
            if closure.inquiries_purged_at is not None or closure.reopened_at is not None:
                continue
            business = closure.business
            purged.append(str(business.id))
            if not apply:
                continue
            threads = InquiryThread.objects.filter(business=business)
            # Reviews stay. One that cites a conversation keeps its basis label but no longer points at it.
            Review.objects.filter(interaction_thread__in=threads).update(interaction_thread=None)
            InquiryMessage.objects.filter(thread__in=threads).delete()
            threads.delete()
            InquiryBlock.objects.filter(business=business).delete()
            closure.inquiries_purged_at = now
            closure.save(update_fields=["inquiries_purged_at"])
            security_audit.record("business.inquiries_purged", SYSTEM, "business", business.id)
    return purged
