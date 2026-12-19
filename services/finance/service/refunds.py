"""Sandbox ticket refunds (issue 319 slice B; DOC-205 p2_post_internal_finance_refund_requests; DEC-P2-27 O2;
DEC-P2-24: Finance is the only monetary ledger).

Events decides which tickets a refund names and whether it may go ahead; Finance decides how much money moves.

- Only the Events service identity may ask (service_auth.py), with DOC-205 `P2FinanceRefundRequest`. The Events
  refund request id is the Finance refund id and the fact aggregate id.
- The request carries no amount, and Finance takes none from Events. It reads back the Events refund request
  (`/internal/events/refund-requests/{id}`, purpose-limited: ids, kind, state and ticket types) and must find it
  approved and naming exactly these tickets, order and reason. It reads the order's pricing snapshot again and needs
  the digest this payment was verified against and the refund policy the request cites. Every unit price comes from
  that snapshot, and every total is bounded by this payment's own split and by every refund that has not failed:
  never more tickets of a type than were bought, never a ticket twice, never more than was captured.
- O2: a buyer request keeps the platform fee. An organizer cancellation refunds it, once per payment. An
  organizer-borne fee sits inside the ticket price, and who bears it on a partial refund is not decided (EA-01), so
  Finance accepts it only for one full cancellation refund of an order with no earlier refund; anything else is
  refused with 503 `refund_allocation_not_approved`.
- The reason code must be in the policy's `refund_reason_codes` (DEC-P2-30 P4). With no list every request is refused
  with 503 and nothing is written.
- A `dispute` refund (an Events dispute decided `refund`) is priced like a buyer request: the ticket price only, never
  the platform fee.

Only the deterministic sandbox simulator settles a refund (`manage.py sandbox_refund_outcome`). Settlement posts one
journal from the posting template `finance.ticket_refund_settled.v1` and records `kolovibe.finance.refund.settled.v1`
in the same transaction; failure posts nothing, frees the tickets and records `refund.failed.v1`.
service/fact_publisher.py delivers both to Events. The template is proposed and pending the independent accounting
review (EA-01; FIN accounting design section 6, T4a and T4b collapsed into one sandbox journal). No real provider,
card or bank exists.
"""
import hashlib
import json
import logging
from collections import Counter
from http.client import HTTPException

from django.db import DatabaseError, IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import internal_client, ledger, money, payments, policy, posting
from .models import Payment, Refund, RefundFact, RefundTicket

logger = logging.getLogger(__name__)
MAX_BODY = 8192
MAX_TICKETS = 50  # DOC-205 P2FinanceRefundRequest.ticket_ids maxItems
REQUEST_FIELDS = {"order_id", "payment_id", "refund_request_id", "ticket_ids", "reason_code", "policy_id"}
EVENTS_FIELDS = {"id", "order_id", "kind", "state", "reason_code", "tickets"}
EVENTS_ACCEPTABLE = ("approved", "processing")  # the Events states in which Finance may take the refund
TEMPLATE = "finance.ticket_refund_settled.v1"
TEMPLATE_STATUS = "proposed; pending independent accounting review EA-01"
SETTLED, FAILED = "kolovibe.finance.refund.settled.v1", "kolovibe.finance.refund.failed.v1"
Refused = payments.Refused


def _error(status, code):
    return JsonResponse({"detail": "Refund refused", "code": code}, status=status)


def _parse(raw):
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise Refused(400, "invalid_request") from None
    if not isinstance(body, dict) or set(body) != REQUEST_FIELDS:
        raise Refused(400, "invalid_request")
    tickets = body["ticket_ids"]
    if not isinstance(tickets, list) or not 1 <= len(tickets) <= MAX_TICKETS:
        raise Refused(400, "invalid_request")
    ticket_ids = [payments._uuid(item) for item in tickets]
    if len(set(ticket_ids)) != len(ticket_ids):
        raise Refused(400, "invalid_request")
    reason = body["reason_code"]
    if not isinstance(reason, str) or not payments.REASON.fullmatch(reason):
        raise Refused(400, "invalid_request")
    parsed = {"order_id": payments._uuid(body["order_id"]), "payment_id": payments._uuid(body["payment_id"]),
              "refund_id": payments._uuid(body["refund_request_id"]), "ticket_ids": sorted(ticket_ids),
              "reason_code": reason, "policy_id": payments._uuid(body["policy_id"])}
    canonical = {k: (sorted(map(str, v)) if k == "ticket_ids" else str(v)) for k, v in parsed.items()}
    parsed["hash"] = hashlib.sha256(json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return parsed


def fetch_events_refund(refund_id):
    """The Events refund request, purpose-limited, or Refused(503); 404 there is 404 here."""
    try:
        with internal_client.signed_internal_request("events", f"/internal/events/refund-requests/{refund_id}",
                                                     timeout=5) as response:
            if response.status == 404:
                raise Refused(404, "not_found")
            if response.status != 200:
                raise Refused(503, "service_unavailable")
            return json.loads(response.read(64 * 1024 + 1)[:64 * 1024])
    except Refused:
        raise
    except HTTPException:
        logger.error("Events refund request unavailable")
        raise Refused(503, "service_unavailable") from None
    except OSError as error:  # urllib raises HTTPError (an OSError) for a 404 answer
        if getattr(error, "code", None) == 404:
            raise Refused(404, "not_found") from None
        logger.error("Events refund request unavailable")
        raise Refused(503, "service_unavailable") from None
    except ValueError:
        logger.error("Events refund request unavailable")
        raise Refused(503, "service_unavailable") from None


def _events_tickets(request, answer):
    """{ticket id: ticket type id} after checking the Events answer is exactly this approved request."""
    if not isinstance(answer, dict) or set(answer) != EVENTS_FIELDS or not isinstance(answer["tickets"], list):
        raise Refused(503, "service_unavailable")
    if answer["id"] != str(request["refund_id"]) or answer["order_id"] != str(request["order_id"]):
        raise Refused(409, "refund_mismatch")
    if answer["kind"] not in Refund.Kind.values:
        raise Refused(503, "service_unavailable")
    if answer["state"] not in EVENTS_ACCEPTABLE:
        raise Refused(409, "refund_not_approved")
    if answer["reason_code"] != request["reason_code"]:
        raise Refused(409, "refund_mismatch")
    types = {}
    for item in answer["tickets"]:
        if not isinstance(item, dict) or set(item) != {"ticket_id", "ticket_type_id"}:
            raise Refused(503, "service_unavailable")
        try:
            types[payments._uuid(item["ticket_id"])] = payments._uuid(item["ticket_type_id"])
        except Refused:
            raise Refused(503, "service_unavailable") from None
    if len(types) != len(answer["tickets"]) or sorted(types) != request["ticket_ids"]:
        raise Refused(409, "refund_mismatch")
    return answer["kind"], types


def _snapshot_prices(payment, request, snapshot):
    """({ticket type id: (unit price, quantity bought)}, subtotal) from the snapshot this payment was verified
    against."""
    if not isinstance(snapshot, dict) or set(snapshot) != payments.SNAPSHOT_FIELDS:
        raise Refused(503, "service_unavailable")
    if (snapshot["order_id"] != str(payment.order_id) or snapshot["digest"] != payment.pricing_snapshot_hash
            or snapshot["currency"] != payment.currency or snapshot["event_id"] != str(payment.event_id)):
        raise Refused(409, "pricing_mismatch")
    if snapshot["refund_policy_id"] != str(request["policy_id"]):
        raise Refused(409, "refund_policy_mismatch")
    lines = snapshot["lines"]
    if not isinstance(lines, list) or not 1 <= len(lines) <= 100:
        raise Refused(503, "service_unavailable")
    prices = {}
    for line in lines:
        if (not isinstance(line, dict) or set(line) != {"ticket_type_id", "quantity", "unit_price"}
                or type(line["quantity"]) is not int or not 1 <= line["quantity"] <= 1000):
            raise Refused(503, "service_unavailable")
        currency, unit = payments._money(line["unit_price"], allow_zero=True)
        type_id = payments._uuid(line["ticket_type_id"])
        if currency != payment.currency or type_id in prices:
            raise Refused(409, "pricing_mismatch")
        prices[type_id] = (unit, line["quantity"])
    subtotal = sum(unit * quantity for unit, quantity in prices.values())
    if payment.organizer_payable_minor != subtotal and payment.amount_minor != subtotal:
        raise Refused(409, "pricing_mismatch")  # the split this payment holds is not this snapshot's
    return prices, subtotal


def _split(payment, kind, types, prices, subtotal):
    """(amount, organizer payable, platform fee, {ticket: unit}) for this refund under the payment's lock."""
    earlier = list(Refund.objects.filter(payment=payment).exclude(state=Refund.State.FAILED))
    bought = Counter()
    for ticket_type in types.values():
        if ticket_type not in prices:
            raise Refused(409, "pricing_mismatch")
        bought[ticket_type] += 1
    already = Counter(RefundTicket.objects.filter(refund__payment=payment, open=True)
                      .values_list("ticket_type_id", flat=True))
    if any(already[t] + n > prices[t][1] for t, n in bought.items()):
        raise Refused(409, "refund_exceeds_payment")
    units = {ticket: prices[ticket_type][0] for ticket, ticket_type in types.items()}
    face = sum(units.values())
    buyer_bears_fee = payment.organizer_payable_minor == subtotal
    if buyer_bears_fee:
        organizer = face
        fee_left = payment.platform_fee_minor - sum(r.platform_fee_minor for r in earlier)
        fee = fee_left if kind == Refund.Kind.EVENT_CANCELLATION else 0
    elif kind == Refund.Kind.EVENT_CANCELLATION and not earlier and face == payment.amount_minor:
        organizer, fee = payment.organizer_payable_minor, payment.platform_fee_minor
    else:
        raise Refused(503, "refund_allocation_not_approved")
    amount = organizer + fee
    if amount <= 0:
        raise Refused(409, "refund_amount_zero")
    if (sum(r.organizer_payable_minor for r in earlier) + organizer > payment.organizer_payable_minor
            or sum(r.platform_fee_minor for r in earlier) + fee > payment.platform_fee_minor
            or sum(r.amount_minor for r in earlier) + amount > payment.amount_minor):
        raise Refused(409, "refund_exceeds_payment")
    return amount, organizer, fee, units


def view(refund):
    """DOC-205 P2RefundView: ids, Finance's state and amount; never a person."""
    exponent = policy.currencies().get(refund.currency)
    if exponent is None:
        raise policy.PolicyUnavailable("currencies")
    return {"id": str(refund.id), "state": refund.state, "version": refund.version, "order_id": str(refund.order_id),
            "payment_id": str(refund.payment_id),
            "money": {"amount": money.from_minor(refund.amount_minor, exponent), "currency": refund.currency},
            "reason_code": refund.reason_code, "created_at": refund.created_at.isoformat(), "kind": refund.kind,
            "ticket_ids": sorted(str(t) for t in refund.tickets.values_list("ticket_id", flat=True))}


def _existing(request):
    refund = Refund.objects.filter(pk=request["refund_id"]).first()
    if refund is None:
        return None
    if refund.request_hash != request["hash"]:
        raise Refused(409, "refund_conflict")
    return JsonResponse(view(refund), status=200)


def _payment(request):
    payment = Payment.objects.filter(pk=request["payment_id"], order_id=request["order_id"]).first()
    if payment is None:
        raise Refused(404, "not_found")
    if payment.state != Payment.State.SUCCEEDED:
        raise Refused(409, "payment_not_settled")
    return payment


@csrf_exempt
@never_cache
@require_POST
def create_request(request):
    if getattr(request, "service_caller", None) != "events":
        return _error(403, "caller_not_allowed")
    if len(request.body) > MAX_BODY:
        return _error(400, "invalid_request")
    try:
        parsed = _parse(request.body)
        if parsed["reason_code"] not in policy.refund_reason_codes():
            raise Refused(400, "invalid_request")
        answered = _existing(parsed)
        if answered is not None:
            return answered
        payment = _payment(parsed)
        kind, types = _events_tickets(parsed, fetch_events_refund(parsed["refund_id"]))
        prices, subtotal = _snapshot_prices(payment, parsed, payments.fetch_snapshot(payment.order_id))
        try:
            with transaction.atomic():
                payment = Payment.objects.select_for_update().get(pk=payment.pk)
                if Refund.objects.filter(pk=parsed["refund_id"]).exists():
                    raise IntegrityError("refund exists")  # a concurrent identical request won
                amount, organizer, fee, units = _split(payment, kind, types, prices, subtotal)
                refund = Refund.objects.create(
                    id=parsed["refund_id"], payment=payment, order_id=payment.order_id, kind=kind,
                    reason_code=parsed["reason_code"], policy_id=parsed["policy_id"], request_hash=parsed["hash"],
                    currency=payment.currency, amount_minor=amount, organizer_payable_minor=organizer,
                    platform_fee_minor=fee)
                RefundTicket.objects.bulk_create([
                    RefundTicket(refund=refund, ticket_id=ticket, ticket_type_id=types[ticket],
                                 unit_price_minor=units[ticket]) for ticket in parsed["ticket_ids"]])
        except IntegrityError:
            answered = _existing(parsed)
            if answered is None:
                raise Refused(409, "refund_exists") from None  # a ticket already has a refund that has not failed
            return answered
        return JsonResponse(view(refund), status=202)
    except Refused as refused:
        return _error(refused.status, refused.code)
    except policy.PolicyUnavailable:
        return _error(503, "policy_unavailable")
    except DatabaseError:
        logger.error("Finance database unavailable")
        return _error(503, "service_unavailable")


# ---- the sandbox simulator ------------------------------------------------------------------------------------------
def _fact(refund, kind, data, now):
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"))
    RefundFact.objects.create(type=kind, refund=refund, aggregate_version=refund.version, occurred_at=now,
                              data=data, payload_hash=hashlib.sha256(canonical.encode()).hexdigest())


def settle(refund_id, outcome, *, failure_class="sandbox_declined", now=None):
    """Apply the deterministic sandbox outcome once. The same outcome again changes nothing; a different one is
    refused with `refund_settled`. Locks the payment, then the refund, as the request path does."""
    if outcome not in ("settled", "failed") or not payments.REASON.fullmatch(failure_class):
        raise ValueError("outcome")
    now = now or timezone.now()
    if now.tzinfo is None:
        raise ledger.LedgerError("provider_timestamp")
    with transaction.atomic():
        payment_id = Refund.objects.values_list("payment_id", flat=True).get(pk=refund_id)
        payment = Payment.objects.select_for_update().get(pk=payment_id)
        refund = Refund.objects.select_for_update().get(pk=refund_id)
        if refund.state != Refund.State.CREATED:
            if refund.state == outcome:
                return refund
            raise ledger.LedgerError("refund_settled")
        refund.version += 1
        refund.settled_at = now
        if outcome == "settled":
            refund.journal = posting.post_template(
                TEMPLATE, idempotency_key=f"refund:{refund.id}", occurred_at=now, currency=refund.currency,
                amounts={"refund_total": refund.amount_minor, "organizer_payable": refund.organizer_payable_minor,
                         "platform_fee": refund.platform_fee_minor},
                reference=f"order:{payment.order_id}")
            refund.state = Refund.State.SETTLED
            refund.save(update_fields=["state", "version", "journal", "settled_at"])
            _fact(refund, SETTLED, {"order_id": str(refund.order_id), "refund_id": str(refund.id),
                                    "journal_id": str(refund.journal_id), "money": view(refund)["money"]}, now)
        else:
            refund.state, refund.failure_class = Refund.State.FAILED, failure_class
            refund.save(update_fields=["state", "version", "failure_class", "settled_at"])
            refund.tickets.update(open=False)
            _fact(refund, FAILED, {"order_id": str(refund.order_id), "refund_id": str(refund.id),
                                   "failure_class": failure_class}, now)
        return refund
