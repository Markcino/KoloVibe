"""Issue 319 slice B: deliver approved refund requests to Finance, and answer Finance's purpose-limited read.

Finance is the only monetary ledger (DEC-P2-24). Events never sends an amount: it names the order, the payment, the
tickets, the reason and the refund policy (DOC-205 P2FinanceRefundRequest), and Finance computes the money from its
own payment record and the digest-bound pricing snapshot. Finance reads this refund request back
(`refund_request_snapshot`) before it accepts it, so a request Events did not approve is never taken.

- `deliver_due()` sends every `approved` request over the signed internal channel, oldest decision first. No Events
  lock is held during the call: Finance reads Events back. A 202 or 200 naming the same refund moves the request to
  `processing` (accepted by Finance) under the order lock, only if it is still `approved`. Anything else counts a
  delivery attempt and leaves it `approved`, so a retry is the same request and Finance answers it idempotently.
- Events changes the refund further only on Finance's signed `refund.settled` / `refund.failed` facts
  (finance_facts.py).
"""
import json
import logging
from http.client import HTTPException

from django.db import DatabaseError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from . import internal_client
from .models import Order, RefundRequest

logger = logging.getLogger(__name__)
RS = RefundRequest.State
PATH = "/internal/finance/refund-requests"
BATCH = 50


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


def _send(body):
    """True when Finance accepted this refund (202 new, 200 the same request again)."""
    raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    try:
        with internal_client.signed_internal_request("finance", PATH, method="POST", payload=raw,
                                                     timeout=10) as response:
            if response.status not in (200, 202):
                return False
            answer = json.loads(response.read(64 * 1024 + 1)[:64 * 1024])
    except (OSError, ValueError, HTTPException):  # a refusal (HTTPError), the network, TLS or a malformed answer
        return False
    return isinstance(answer, dict) and answer.get("id") == body["refund_request_id"]


def _record(refund_id, accepted, now):
    with transaction.atomic():
        order_id = RefundRequest.objects.values_list("order_id", flat=True).get(pk=refund_id)
        Order.objects.select_for_update().get(pk=order_id)  # order before refund, as every refund path
        refund = RefundRequest.objects.select_for_update().get(pk=refund_id)
        if refund.state != RS.APPROVED:
            return False  # a fact or a decision moved it meanwhile; never overwrite that
        if accepted:
            refund.state, refund.finance_accepted_at = RS.PROCESSING, now
            refund.version += 1
            refund.save(update_fields=["state", "finance_accepted_at", "version"])
            return True
        refund.delivery_attempts += 1
        refund.save(update_fields=["delivery_attempts"])
        return False


def deliver_due(limit=BATCH, now=None):
    """(accepted, not accepted) for up to `limit` approved refunds. Logs ids and codes only."""
    accepted = refused = 0
    due = list(RefundRequest.objects.filter(state=RS.APPROVED).order_by("decided_at", "id")
               .values_list("id", flat=True)[:limit])
    for refund_id in due:
        refund = RefundRequest.objects.select_related("order").get(pk=refund_id)
        body = request_body(refund)
        ok = body is not None and _send(body)
        try:
            if _record(refund_id, ok, now or timezone.now()):
                accepted += 1
            elif not ok:
                refused += 1
                logger.warning("Finance did not accept refund request %s", refund_id)
        except DatabaseError:
            logger.error("Events database unavailable while recording refund delivery %s", refund_id)
            raise
    return accepted, refused
