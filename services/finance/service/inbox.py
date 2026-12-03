"""The business-event inbox (P9-F2a; AC-FN-003; INV-07; owner ruling X-01 / decision J).

Events and Advertising keep no ledger: they send each financial fact to Finance as a signed business event, and
Finance alone turns it into a journal. This endpoint is reachable only by an allowlisted producer through the
service-identity verifier (signature, caller-bound key, nonce, 60-second window); the producer named in the body must
be the authenticated caller.

Each event is checked against its contract (`CONTRACTS`: the event types a producer may send, and the amounts each
carries), then posted with the reviewed template for that type from the policy file. The template, not the producer,
decides accounts and sides; a missing or malformed template refuses the event with 503 and nothing is written, so the
producer retries later. The inbox row and the journal are written in one transaction and the ledger's idempotency
key is derived from the event id, so replay and concurrent redelivery produce one journal; the same id with a
different body is refused (409).

Only the sandbox book exists (DEC-P2-17 accounting review gates any other). Nothing here moves money.
"""
import hashlib
import json
import logging
import re
from datetime import datetime, timedelta
from uuid import UUID

from django.db import DatabaseError, IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import ledger, policy
from .models import Account, Book, BusinessEvent, Period

logger = logging.getLogger(__name__)
MAX_BODY = 4096
TYPE = re.compile(r"[a-z][a-z0-9_]{0,63}")
FIELDS = {"producer", "event_id", "type", "version", "occurred_at", "currency", "amounts", "reference"}
# producer -> {(type, version): (amount names, rule)}: the producer contract. Accounting lives in the templates.
CONTRACTS = {
    "events": {
        ("ticket_sale_captured", 1): (("gross", "organizer_payable", "platform_fee"),
                                      lambda a: a["gross"] == a["organizer_payable"] + a["platform_fee"]),
    },
}
FUTURE_SKEW = timedelta(minutes=5)


def _error(status, code):
    return JsonResponse({"detail": "Business event refused", "code": code}, status=status)


def _parse(raw, caller):
    """Validate the envelope against the caller's contract; return the normalised event or None."""
    try:
        event = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(event, dict) or set(event) != FIELDS or event["producer"] != caller:
        return None
    contract = CONTRACTS.get(caller, {})
    if not isinstance(event["type"], str) or not TYPE.fullmatch(event["type"]) or type(event["version"]) is not int:
        return None
    entry = contract.get((event["type"], event["version"]))
    if entry is None:
        return None
    names, rule = entry
    try:
        event_id = UUID(event["event_id"])
        occurred = datetime.fromisoformat(event["occurred_at"].replace("Z", "+00:00"))
    except (ValueError, TypeError, AttributeError):
        return None
    if str(event_id) != event["event_id"] or occurred.tzinfo is None or occurred > timezone.now() + FUTURE_SKEW:
        return None
    amounts = event["amounts"]
    if (not isinstance(amounts, dict) or set(amounts) != set(names)
            or not all(type(v) is int and 0 <= v < 2 ** 62 for v in amounts.values()) or not rule(amounts)):
        return None
    if not isinstance(event["currency"], str) or not policy.CODE.fullmatch(event["currency"]):
        return None
    if not isinstance(event["reference"], str) or not 1 <= len(event["reference"]) <= 128:
        return None
    return {**event, "event_id": event_id, "occurred_at": occurred}


def _digest(raw):
    return hashlib.sha256(json.dumps(json.loads(raw), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _template_hash(entry):
    return hashlib.sha256(json.dumps(entry, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _answer(record, replayed):
    return JsonResponse({"journal_id": str(record.journal_id), "state": "posted", "replayed": replayed},
                        status=200 if replayed else 202)


def _post(event, digest):
    """Write the inbox row and its journal together; a lost race answers with the winner's result."""
    name = f"{event['producer']}.{event['type']}.v{event['version']}"
    entry = policy.template(name)
    book = Book.objects.filter(label=entry["book"], environment=Book.Environment.SANDBOX).first()
    if book is None:
        raise policy.PolicyUnavailable("book")
    period = Period.objects.filter(book=book, starts_at__lte=event["occurred_at"], ends_at__gt=event["occurred_at"]
                                   ).exclude(state=Period.State.CLOSED).first()
    if period is None:
        raise ledger.LedgerError("period_unavailable")
    currency = ledger.approved_currency(event["currency"])
    postings = []
    for line in entry["lines"]:
        if line["amount"] not in event["amounts"]:
            raise policy.PolicyUnavailable("business_event_templates")
        amount = event["amounts"][line["amount"]]
        if amount == 0:
            continue  # a zero line carries nothing; the remaining lines must still balance
        account = Account.objects.filter(book=book, code=line["account"], currency=currency).first()
        if account is None:
            raise policy.PolicyUnavailable("account")
        postings.append((account, line["side"], amount))
    with transaction.atomic():
        journal = ledger.post(book, kind=entry["kind"], template=entry["template"], period=period,
                              idempotency_key=f"business-event:{event['producer']}:{event['event_id']}",
                              postings=postings, source_ref=event["reference"],
                              policy_hashes=[_template_hash(entry)])
        return BusinessEvent.objects.create(producer=event["producer"], event_id=event["event_id"],
                                            type=event["type"], version=event["version"], payload_digest=digest,
                                            journal=journal)


@csrf_exempt
@never_cache
@require_POST
def receive(request):
    caller = getattr(request, "service_caller", None)
    if caller not in CONTRACTS:
        return _error(403, "producer_not_allowed")
    if len(request.body) > MAX_BODY:
        return _error(400, "invalid_event")
    event = _parse(request.body, caller)
    if event is None:
        return _error(400, "invalid_event")
    digest = _digest(request.body)
    try:
        existing = BusinessEvent.objects.filter(producer=caller, event_id=event["event_id"]).first()
        if existing is None:
            try:
                return _answer(_post(event, digest), replayed=False)
            except IntegrityError:  # a concurrent delivery of the same event won
                existing = BusinessEvent.objects.filter(producer=caller, event_id=event["event_id"]).first()
                if existing is None:
                    raise
        if existing.payload_digest != digest:
            return _error(409, "event_conflict")
        return _answer(existing, replayed=True)
    except policy.PolicyUnavailable:
        return _error(503, "policy_unavailable")
    except ledger.LedgerError as error:
        if error.code == "idempotency_conflict":
            return _error(409, "event_conflict")
        return _error(409, error.code)
    except DatabaseError:
        logger.error("Finance database unavailable")
        return _error(503, "service_unavailable")
