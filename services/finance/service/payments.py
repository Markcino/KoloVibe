"""Sandbox ticket payments (E5b; DOC-205 p2_post_internal_finance_payment_intents; DEC-P2-24; owner choice of
3 December 2026: "Finance owns payment").

Events asks Finance for a payment once an order exists. The request carries the order's total and pricing-snapshot
digest. Finance does not take the total on trust: it reads the snapshot from Events over the signed internal channel,
checks it is the same order, buyer, event and digest, recomputes the split from the cited fee policy, and refuses a
mismatch. One payment exists per order; the same request again answers the same payment, and a different one is
refused.

Only Finance settles a payment, and the only provider is the sandbox simulator (`manage.py sandbox_payment_outcome`).
A success posts one journal from the reviewed template `finance.ticket_payment_succeeded.v1` and records a
`kolovibe.finance.payment.succeeded.v1` fact for Events in the same transaction; a failure records
`payment.failed.v1`. service/fact_publisher.py delivers the committed facts to Events over RabbitMQ (issue 383); tickets
are issued by Events (E5c). No real provider, card or bank exists.
"""
import hashlib
import json
import logging
import re
from datetime import datetime, timedelta
from http.client import HTTPException
from uuid import UUID

from django.db import DatabaseError, IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import fees, internal_client, ledger, money, policy, posting
from .models import Payment, PaymentFact

logger = logging.getLogger(__name__)
MAX_BODY = 4096
MAX_INTENT_TTL = timedelta(hours=2)  # engineering bound: no hold lasts longer (Events policy bound, 120 minutes)
HEX64 = frozenset("0123456789abcdef")
ZERO = re.compile(r"0(\.0+)?")
REASON = re.compile(r"[a-z][a-z0-9_]{0,79}")
INTENT_FIELDS = {"order_id", "buyer_id", "event_id", "pricing_snapshot_hash", "total", "expires_at"}
SNAPSHOT_FIELDS = {"id", "order_id", "event_id", "organizer_id", "payer_account_id", "reservation_id", "digest",
                   "captured_at", "currency", "lines", "fee_policy_id", "refund_policy_id"}
TEMPLATE = "finance.ticket_payment_succeeded.v1"
SUCCEEDED, FAILED = "kolovibe.finance.payment.succeeded.v1", "kolovibe.finance.payment.failed.v1"


class Refused(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status, self.code = status, code


def _error(status, code):
    return JsonResponse({"detail": "Payment refused", "code": code}, status=status)


def _uuid(value):
    try:
        parsed = UUID(value)
    except (ValueError, TypeError, AttributeError):
        raise Refused(400, "invalid_request") from None
    if str(parsed) != value:
        raise Refused(400, "invalid_request")
    return parsed


def _hash(value):
    if not isinstance(value, str) or len(value) != 64 or not set(value) <= HEX64:
        raise Refused(400, "invalid_request")
    return value


def _exponent(currency):
    exponents = policy.currencies()
    if not isinstance(currency, str) or currency not in exponents:
        raise Refused(409, "currency_not_approved")
    return exponents[currency]


def _money(value, *, allow_zero=False):
    """DOC-205 P2Money -> (currency, minor units), exact."""
    if not isinstance(value, dict) or set(value) != {"amount", "currency"}:
        raise Refused(400, "invalid_request")
    exponent = _exponent(value["currency"])
    amount = value["amount"]
    if allow_zero and isinstance(amount, str) and ZERO.fullmatch(amount) and len(amount.partition(".")[2]) <= exponent:
        return value["currency"], 0  # a free line; money.to_minor accepts only positive amounts
    try:
        return value["currency"], money.to_minor(amount, exponent)
    except money.MoneyError:
        raise Refused(400, "invalid_request") from None


def _parse_intent(raw):
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise Refused(400, "invalid_request") from None
    if not isinstance(body, dict) or set(body) != INTENT_FIELDS:
        raise Refused(400, "invalid_request")
    try:
        expires = datetime.fromisoformat(body["expires_at"].replace("Z", "+00:00"))
    except (ValueError, TypeError, AttributeError):
        raise Refused(400, "invalid_request") from None
    now = timezone.now()
    if expires.tzinfo is None or expires > now + MAX_INTENT_TTL:
        raise Refused(400, "invalid_request")
    if expires <= now:
        raise Refused(409, "order_expired")
    currency, amount = _money(body["total"])
    return {"order_id": _uuid(body["order_id"]), "buyer_id": _uuid(body["buyer_id"]),
            "event_id": _uuid(body["event_id"]), "hash": _hash(body["pricing_snapshot_hash"]),
            "currency": currency, "amount": amount, "expires_at": expires}


def fetch_snapshot(order_id):
    """The order's pricing snapshot from Events (DOC-205 p2_get_events_p2orderpricingsnapshot), or Refused(503)."""
    try:
        with internal_client.signed_internal_request("events", f"/internal/events/order-pricing/{order_id}",
                                                     timeout=5) as response:
            if response.status != 200:
                raise Refused(503, "service_unavailable")
            return json.loads(response.read(64 * 1024 + 1)[:64 * 1024])
    except Refused:
        raise
    except (OSError, ValueError, HTTPException):  # network, TLS, an HTTP error status or a malformed answer
        logger.error("Events pricing snapshot unavailable")
        raise Refused(503, "service_unavailable") from None


def _verified_split(intent, snapshot):
    """Check the snapshot is this order's, then recompute the split; refuse anything that does not add up."""
    if not isinstance(snapshot, dict) or set(snapshot) != SNAPSHOT_FIELDS:
        raise Refused(503, "service_unavailable")
    if (snapshot["order_id"] != str(intent["order_id"]) or snapshot["event_id"] != str(intent["event_id"])
            or snapshot["payer_account_id"] != str(intent["buyer_id"]) or snapshot["digest"] != intent["hash"]
            or snapshot["currency"] != intent["currency"]):
        raise Refused(409, "pricing_mismatch")
    lines = snapshot["lines"]
    if not isinstance(lines, list) or not 1 <= len(lines) <= 100:
        raise Refused(503, "service_unavailable")
    parsed = []
    for line in lines:
        if (not isinstance(line, dict) or set(line) != {"ticket_type_id", "quantity", "unit_price"}
                or type(line["quantity"]) is not int or not 1 <= line["quantity"] <= 1000):
            raise Refused(503, "service_unavailable")
        currency, unit = _money(line["unit_price"], allow_zero=True)
        if currency != intent["currency"]:
            raise Refused(409, "pricing_mismatch")
        parsed.append((unit, line["quantity"]))
    split = fees.split(parsed, intent["currency"], snapshot["fee_policy_id"])
    if split is None or split["gross"] != intent["amount"]:
        raise Refused(409, "pricing_mismatch")
    return split, _uuid(snapshot["organizer_id"]), _uuid(snapshot["fee_policy_id"])


def view(payment):
    exponent = policy.currencies().get(payment.currency)
    if exponent is None:
        raise policy.PolicyUnavailable("currencies")
    return {"id": str(payment.id), "state": payment.state, "order_id": str(payment.order_id),
            "money": {"amount": money.from_minor(payment.amount_minor, exponent), "currency": payment.currency},
            "created_at": payment.created_at.isoformat()}


def _same(payment, intent):
    return (payment.buyer_id, payment.event_id, payment.pricing_snapshot_hash, payment.currency,
            payment.amount_minor) == (intent["buyer_id"], intent["event_id"], intent["hash"], intent["currency"],
                                      intent["amount"])


def _existing(intent):
    payment = Payment.objects.filter(order_id=intent["order_id"]).first()
    if payment is None:
        return None
    if not _same(payment, intent):
        raise Refused(409, "intent_conflict")
    return JsonResponse(view(payment), status=200)


@csrf_exempt
@never_cache
@require_POST
def create_intent(request):
    if getattr(request, "service_caller", None) != "events":
        return _error(403, "caller_not_allowed")
    if len(request.body) > MAX_BODY:
        return _error(400, "invalid_request")
    try:
        intent = _parse_intent(request.body)
        answered = _existing(intent)
        if answered is not None:
            return answered
        split, organizer_id, fee_policy_id = _verified_split(intent, fetch_snapshot(intent["order_id"]))
        try:
            with transaction.atomic():
                payment = Payment.objects.create(
                    order_id=intent["order_id"], buyer_id=intent["buyer_id"], event_id=intent["event_id"],
                    organizer_id=organizer_id, currency=intent["currency"], amount_minor=split["gross"],
                    organizer_payable_minor=split["organizer_payable"], platform_fee_minor=split["platform_fee"],
                    fee_policy_id=fee_policy_id, pricing_snapshot_hash=intent["hash"],
                    expires_at=intent["expires_at"])
        except IntegrityError:  # a concurrent request for the same order won
            answered = _existing(intent)
            if answered is None:
                raise
            return answered
        return JsonResponse(view(payment), status=202)
    except Refused as refused:
        return _error(refused.status, refused.code)
    except policy.PolicyUnavailable:
        return _error(503, "policy_unavailable")
    except DatabaseError:
        logger.error("Finance database unavailable")
        return _error(503, "service_unavailable")


def _fact(payment, kind, data, now):
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"))
    PaymentFact.objects.create(type=kind, payment=payment, aggregate_version=payment.version, occurred_at=now,
                               data=data, payload_hash=hashlib.sha256(canonical.encode()).hexdigest())


def settle(payment_id, outcome, *, reason_code="sandbox_declined", now=None):
    """The sandbox simulator's outcome for a created payment. Settling is once: a repeat of the same outcome is a
    no-op, a different one is refused. Returns the payment."""
    if outcome not in ("succeeded", "failed") or not REASON.fullmatch(reason_code):
        raise ValueError("outcome")
    now = now or timezone.now()
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=payment_id)
        if payment.state != Payment.State.CREATED:
            if payment.state == outcome:
                return payment
            raise ledger.LedgerError("payment_settled")
        payment.version += 1
        payment.settled_at = now
        if outcome == "succeeded":
            payment.journal = posting.post_template(
                TEMPLATE, idempotency_key=f"payment:{payment.id}", occurred_at=now, currency=payment.currency,
                amounts={"gross": payment.amount_minor, "organizer_payable": payment.organizer_payable_minor,
                         "platform_fee": payment.platform_fee_minor},
                reference=f"order:{payment.order_id}")
            payment.state = Payment.State.SUCCEEDED
            payment.save(update_fields=["state", "version", "journal", "settled_at"])
            _fact(payment, SUCCEEDED, {"order_id": str(payment.order_id), "payment_id": str(payment.id),
                                       "journal_id": str(payment.journal_id), "money": view(payment)["money"]}, now)
        else:
            payment.state, payment.failure_code = Payment.State.FAILED, reason_code
            payment.save(update_fields=["state", "version", "failure_code", "settled_at"])
            _fact(payment, FAILED, {"order_id": str(payment.order_id), "payment_id": str(payment.id),
                                    "reason_code": reason_code}, now)
    return payment
