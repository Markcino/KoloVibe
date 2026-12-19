"""FP-NT recipient resolution for Finance's own committed facts (catalogue `notification_resolution`, DOC-205
`p2_notification_context_finance`; audit BE-24). Identity alone calls it, signed, for a fact Finance really committed.

The facts are the stored outbox rows themselves (PaymentFact, RefundFact), so an event id that Finance never
committed, or that names another payment or refund, resolves to 404, and a version that does not match is 409.
Recipients come from Finance's current records: the payment's buyer for `payment.succeeded` and `payment.failed`,
and the original payer for `refund.settled` (never a ticket transferee or organizer staff). The answer holds the
account id, the generic NT-EV template and a typed target with ids only: never an amount, a currency, a reason or a
provider reference. `payout.state_changed` and `statement.available` have no producer yet (DR-FIN-18, DR-FIN-19), so
no such fact exists and they resolve to 404. Nothing here moves money or changes a record.
"""
import json
from datetime import timedelta
from uuid import UUID

from django.db import DatabaseError
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .fact_publisher import FAILED, REFUND_SETTLED, SUCCEEDED
from .models import PaymentFact, RefundFact

FIELDS = {"event_id", "event_type", "aggregate_version", "cursor"}
PAYOUT, STATEMENT = "kolovibe.finance.payout.state_changed.v1", "kolovibe.finance.statement.available.v1"
EVENT_TYPES = {SUCCEEDED, FAILED, REFUND_SETTLED, PAYOUT, STATEMENT}  # the DOC-205 request enum
CATEGORY, TEMPLATE = "transactional", "NT-EV"
TTL = timedelta(minutes=15)
NOT_FOUND = (404, {"detail": "Unknown event or resource", "code": "not_found"})
STALE = (409, {"detail": "Aggregate version does not match the event", "code": "stale_version"})


def resolve(resource_id, data):
    """(status, body) for one resolution request."""
    event_type = data["event_type"]
    if event_type not in EVENT_TYPES:
        raise ValueError
    event_id, version = UUID(data["event_id"]), data["aggregate_version"]
    if type(version) is not int or version < 1 or data["cursor"] is not None:
        raise ValueError  # one recipient at most, so no cursor is ever issued
    if event_type in (SUCCEEDED, FAILED):
        fact = PaymentFact.objects.select_related("payment").filter(pk=event_id, type=event_type).first()
        if fact is None or fact.payment_id != resource_id:
            return NOT_FOUND
        account, target = fact.payment.buyer_id, {"type": "order", "id": str(fact.payment.order_id),
                                                  "context": {"event_id": str(fact.payment.event_id)}}
    elif event_type == REFUND_SETTLED:
        fact = RefundFact.objects.select_related("refund__payment").filter(pk=event_id, type=event_type).first()
        if fact is None or fact.refund_id != resource_id:
            return NOT_FOUND
        payment = fact.refund.payment
        account, target = payment.buyer_id, {"type": "refund", "id": str(fact.refund_id),
                                             "context": {"event_id": str(payment.event_id)}}
    else:
        return NOT_FOUND  # payouts and statements are not produced (DR-FIN-18, DR-FIN-19)
    if fact.aggregate_version != version:
        return STALE
    now = timezone.now()
    return 200, {"event_id": str(event_id), "event_type": event_type, "resource_id": str(resource_id),
                 "aggregate_version": version, "next_cursor": None, "resolved_at": now.isoformat(),
                 "expires_at": (now + TTL).isoformat(),
                 "recipient_page": [{"account_id": str(account), "category": CATEGORY, "template_key": TEMPLATE,
                                     "target": target}]}


@never_cache
@require_POST
def notification_context(request, resource_id):
    if getattr(request, "service_caller", None) != "identity":
        return JsonResponse({"detail": "Forbidden", "code": "forbidden"}, status=403)
    try:
        if request.GET or len(request.body) > 1024:
            raise ValueError
        data = json.loads(request.body)
        if not isinstance(data, dict) or set(data) != FIELDS:
            raise ValueError
        status, body = resolve(resource_id, data)
    except (ValueError, TypeError, KeyError, AttributeError):
        return JsonResponse({"detail": "Invalid request", "code": "invalid_request"}, status=400)
    except DatabaseError:
        return JsonResponse({"detail": "Finance service unavailable", "code": "unavailable"}, status=503)
    return JsonResponse(body, status=status)
