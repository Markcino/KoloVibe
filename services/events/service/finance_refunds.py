"""Issue 319 slice B: deliver approved refund requests to Finance, and answer Finance's purpose-limited read.

Finance is the only monetary ledger (DEC-P2-24). Events never sends an amount: it names the order, the payment, the
tickets, the reason and the refund policy (DOC-205 P2FinanceRefundRequest), and Finance computes the money from its
own payment record and the digest-bound pricing snapshot. Finance reads this refund request back
(`refund_request_snapshot`) before it accepts it, so a request Events did not approve is never taken.

- `deliver_due()` sends due `approved` requests over the signed internal channel. No Events lock is held during the
  call: Finance reads Events back. A 202 or 200 naming the same refund moves the request to `processing` (accepted by
  Finance) under the order lock, only if it is still `approved`.
- Audit BE-06. A transient failure (the network, TLS, a 5xx, 408, 425 or 429, or a malformed answer) counts an
  attempt and waits an exponential backoff before the next try, as often as it takes: a retry is the same request
  and Finance answers it idempotently. A permanent refusal (any other 4xx, such as 409 refund_amount_zero) is
  counted too; at EVENTS_REFUND_DELIVERY_MAX_REFUSALS refusals the delivery stops (`delivery_failed_at` and
  Finance's refusal code) with Audit evidence, and only an operator requeues it (`requeue_refund_delivery`). The
  due set excludes stopped deliveries and orders never-tried requests before ones waiting out a backoff, so failing
  requests cannot starve newer ones. The refund stays `approved`: what the buyer is told after a stopped delivery
  is an owner decision. Staff see the delivery state on the refund review case.
- Events changes the refund further only on Finance's signed `refund.settled` / `refund.failed` facts
  (finance_facts.py).
"""
import json
import logging
import re
from datetime import timedelta
from http.client import HTTPException
from urllib.error import HTTPError
from uuid import UUID

from django.conf import settings
from django.db import DatabaseError, transaction
from django.db.models import F, Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from . import internal_client, security_audit
from .models import Order, RefundRequest

logger = logging.getLogger(__name__)
RS = RefundRequest.State
PATH = "/internal/finance/refund-requests"
BATCH = 50
SYSTEM = UUID(int=0)  # audit actor for the scheduled delivery job and the operator command, not a person
TRANSIENT_4XX = (408, 425, 429)  # client-side statuses that say "try again later", not "never"
REFUSED_CODE = "finance_refused"  # recorded when Finance's refusal names no well-formed code
_CODE = re.compile(r"[a-z][a-z0-9_]{0,79}")
ACCEPTED, TRANSIENT, REFUSED = "accepted", "transient", "refused"


def max_refusals():
    """Permanent refusals before the delivery stops (engineering default 3; settings or the environment)."""
    value = getattr(settings, "EVENTS_REFUND_DELIVERY_MAX_REFUSALS", 3)
    if type(value) is not int or not 1 <= value <= 20:
        raise ValueError("EVENTS_REFUND_DELIVERY_MAX_REFUSALS must be an integer from 1 to 20")
    return value


def backoff(attempts):
    """The wait before the next attempt after `attempts` unsuccessful ones: base * 2^(attempts - 1), capped."""
    base = getattr(settings, "EVENTS_REFUND_DELIVERY_BACKOFF_SECONDS", 60)
    cap = getattr(settings, "EVENTS_REFUND_DELIVERY_BACKOFF_MAX_SECONDS", 3600)
    if type(base) is not int or type(cap) is not int or not 1 <= base <= cap:
        raise ValueError("Refund delivery backoff settings must be integers with 1 <= base <= max")
    return timedelta(seconds=min(cap, base * 2 ** min(max(attempts - 1, 0), 20)))


@never_cache
@require_GET
def refund_request_snapshot(request, refund_id):
    """One refund request for Finance only: ids, kind, state, reason and ticket types; never a person or amount."""
    if getattr(request, "service_caller", None) != "finance":
        return JsonResponse({"detail": "Forbidden"}, status=403)
    refund = RefundRequest.objects.filter(pk=refund_id).first()
    if refund is None:
        return JsonResponse({"detail": "Not found", "code": "not_found"}, status=404)
    tickets = [{"ticket_id": str(ticket), "ticket_type_id": str(ticket_type)}
               for ticket, ticket_type in refund.items.order_by("ticket_id").values_list("ticket_id", "ticket_type_id")]
    return JsonResponse({"id": str(refund.id), "order_id": str(refund.order_id), "kind": refund.kind,
                         "state": refund.state, "reason_code": refund.reason_code, "tickets": tickets})


def request_body(refund):
    """DOC-205 P2FinanceRefundRequest for one refund, or None when its order has no payment to refund."""
    order = refund.order
    if order.payment_id is None:
        return None
    return {"order_id": str(order.id), "payment_id": str(order.payment_id), "refund_request_id": str(refund.id),
            "ticket_ids": sorted(str(t) for t in refund.items.values_list("ticket_id", flat=True)),
            "reason_code": refund.reason_code, "policy_id": str(order.refund_policy_id)}


def _refusal_code(error):
    """Finance's refusal code from a bounded read of its answer, or the generic code. Never logged with a body."""
    try:
        answer = json.loads(error.read(4 * 1024 + 1)[:4 * 1024])
        code = answer.get("code") if isinstance(answer, dict) else None
    except (OSError, ValueError, HTTPException, AttributeError, TypeError):
        code = None
    return code if isinstance(code, str) and _CODE.fullmatch(code) else REFUSED_CODE


def _send(body):
    """(ACCEPTED, None) when Finance accepted this refund (202 new, 200 the same request again); (REFUSED, code) for a
    permanent 4xx refusal; (TRANSIENT, None) for anything that may succeed later."""
    raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    try:
        with internal_client.signed_internal_request("finance", PATH, method="POST", payload=raw,
                                                     timeout=10) as response:
            if response.status not in (200, 202):
                return TRANSIENT, None
            answer = json.loads(response.read(64 * 1024 + 1)[:64 * 1024])
    except HTTPError as error:
        if 400 <= error.code < 500 and error.code not in TRANSIENT_4XX:
            return REFUSED, _refusal_code(error)
        return TRANSIENT, None
    except (OSError, ValueError, HTTPException):  # the network, TLS or a malformed answer
        return TRANSIENT, None
    if isinstance(answer, dict) and answer.get("id") == body["refund_request_id"]:
        return ACCEPTED, None
    return TRANSIENT, None


def _record(refund_id, outcome, code, now):
    """The delivery outcome under the order lock: ACCEPTED, TRANSIENT, REFUSED, or STOPPED when this refusal ended
    the delivery; None when the refund moved meanwhile (a fact or a decision is never overwritten)."""
    with transaction.atomic():
        order_id = RefundRequest.objects.values_list("order_id", flat=True).get(pk=refund_id)
        Order.objects.select_for_update().get(pk=order_id)  # order before refund, as every refund path
        refund = RefundRequest.objects.select_for_update().get(pk=refund_id)
        if refund.state != RS.APPROVED or refund.delivery_failed_at is not None:
            return None
        if outcome == ACCEPTED:
            refund.state, refund.finance_accepted_at, refund.delivery_next_at = RS.PROCESSING, now, None
            refund.version += 1
            refund.save(update_fields=["state", "finance_accepted_at", "delivery_next_at", "version"])
            return ACCEPTED
        refund.delivery_attempts += 1
        fields = ["delivery_attempts", "delivery_next_at"]
        if outcome == REFUSED:
            refund.delivery_refusals += 1
            fields.append("delivery_refusals")
            if refund.delivery_refusals >= max_refusals():
                refund.delivery_failed_at, refund.delivery_failure_code = now, code
                refund.delivery_next_at = None
                refund.save(update_fields=fields + ["delivery_failed_at", "delivery_failure_code"])
                security_audit.record("events.refund_delivery_failed", SYSTEM, "organizer", refund.organizer_id)
                return "stopped"
        refund.delivery_next_at = now + backoff(refund.delivery_attempts)
        refund.save(update_fields=fields)
        return outcome


def due(now, limit=BATCH):
    """Ids of approved refunds whose delivery is due: never stopped ones; never-tried and past-due ones first by
    their due time, so a request waiting out a backoff cannot hold back a newer one."""
    return list(RefundRequest.objects
                .filter(state=RS.APPROVED, delivery_failed_at__isnull=True)
                .filter(Q(delivery_next_at__isnull=True) | Q(delivery_next_at__lte=now))
                .order_by(F("delivery_next_at").asc(nulls_first=True), "decided_at", "id")
                .values_list("id", flat=True)[:limit])


def deliver_due(limit=BATCH, now=None):
    """(accepted, not accepted) for up to `limit` due approved refunds. Logs ids and codes only."""
    accepted = refused = 0
    now = now or timezone.now()
    for refund_id in due(now, limit):
        refund = RefundRequest.objects.select_related("order").get(pk=refund_id)
        body = request_body(refund)
        outcome, code = _send(body) if body is not None else (REFUSED, "payment_missing")
        try:
            recorded = _record(refund_id, outcome, code, now)
        except DatabaseError:
            logger.error("Events database unavailable while recording refund delivery %s", refund_id)
            raise
        if recorded == ACCEPTED:
            accepted += 1
        elif recorded is not None:
            refused += 1
            if recorded == "stopped":
                logger.error("Finance refused refund request %s (%s); delivery stopped for an operator",
                             refund_id, code)
            elif recorded == REFUSED:
                logger.warning("Finance refused refund request %s (%s); will retry", refund_id, code)
            else:
                logger.warning("Finance did not accept refund request %s; will retry", refund_id)
    return accepted, refused


def delivery_state(refund):
    """Staff projection (audit BE-06): None unless approved; then pending, retrying or delivery_failed."""
    if refund.state != RS.APPROVED:
        return None
    if refund.delivery_failed_at is not None:
        return "delivery_failed"
    return "retrying" if refund.delivery_attempts else "pending"


def requeue(refund_id):
    """Operator step after the cause of a stopped delivery is fixed: make it due again with fresh counters. True if
    a stopped, still approved delivery was requeued. Audited; changes nothing else about the refund."""
    with transaction.atomic():
        order_id = RefundRequest.objects.filter(pk=refund_id).values_list("order_id", flat=True).first()
        if order_id is None:
            return False
        Order.objects.select_for_update().get(pk=order_id)
        refund = RefundRequest.objects.select_for_update().get(pk=refund_id)
        if refund.state != RS.APPROVED or refund.delivery_failed_at is None:
            return False
        refund.delivery_failed_at, refund.delivery_failure_code = None, ""
        refund.delivery_refusals, refund.delivery_next_at = 0, None
        refund.save(update_fields=["delivery_failed_at", "delivery_failure_code", "delivery_refusals",
                                   "delivery_next_at"])
        security_audit.record("events.refund_delivery_requeued", SYSTEM, "organizer", refund.organizer_id)
    return True
