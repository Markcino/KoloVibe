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
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from http.client import HTTPException
from uuid import UUID

from django.db import DatabaseError, IntegrityError, connection, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import fees, internal_client, ledger, money, payment_providers, policy, posting
from .models import (Payment, PaymentFact, PaymentProviderOutcome, PaymentProviderSubmission,
                     PaymentReconciliationDayLock, PaymentReconciliationRecord, PaymentReconciliationRun,
                     PaymentWebhookReceipt)

logger = logging.getLogger(__name__)
MAX_BODY = 4096
MAX_WEBHOOK_BODY = 64 * 1024
MAX_PROVIDER_STATEMENT = 1024 * 1024
MAX_RECONCILIATION_LOCK_RETRIES = 3
MAX_INTENT_TTL = timedelta(hours=2)  # engineering bound: no hold lasts longer (Events policy bound, 120 minutes)
HEX64 = frozenset("0123456789abcdef")
ZERO = re.compile(r"0(\.0+)?")
REASON = re.compile(r"[a-z][a-z0-9_]{0,79}")
REFERENCE = re.compile(r"[a-z0-9][a-z0-9:_-]{0,127}")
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


def _approved_adapter(adapter):
    if getattr(adapter, "name", None) != payment_providers.SandboxPaymentProvider.name:
        raise policy.PolicyUnavailable("payment_provider")
    return adapter


def _valid_hex(value):
    return isinstance(value, str) and len(value) == 64 and set(value) <= HEX64


def submit(payment_id, adapter, *, now=None):
    """Submit once through the sandbox adapter and retain the deterministic request proof.

    This is separate from creating a payment intent and from accepting an outcome. The provider, reference and
    idempotency key are never inferred later.
    """
    adapter = _approved_adapter(adapter)
    now = now or timezone.now()
    if now.tzinfo is None:
        raise ledger.LedgerError("provider_timestamp")
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=payment_id)
        existing = PaymentProviderSubmission.objects.filter(payment=payment).first()
        sent = adapter.submit(payment, now=now)
        if (not isinstance(sent, payment_providers.ProviderSubmission)
                or not isinstance(sent.provider_reference, str)
                or not REFERENCE.fullmatch(sent.provider_reference)
                or not isinstance(sent.idempotency_key, str)
                or not 1 <= len(sent.idempotency_key) <= 128
                or not _valid_hex(sent.request_hash)):
            raise ledger.LedgerError("provider_submission_invalid")
        values = (sent.provider_reference, sent.idempotency_key, sent.request_hash)
        if existing is not None:
            if (existing.provider, existing.provider_reference, existing.idempotency_key,
                    existing.request_hash) != (adapter.name, *values):
                raise ledger.LedgerError("provider_submission_conflict")
            return existing
        return PaymentProviderSubmission.objects.create(
            payment=payment, provider=adapter.name, provider_reference=sent.provider_reference,
            idempotency_key=sent.idempotency_key, request_hash=sent.request_hash, submitted_at=now)


def _validated_outcome(payment, submission, adapter, outcome, *, received_at):
    adapter = _approved_adapter(adapter)
    if received_at.tzinfo is None:
        raise ledger.LedgerError("provider_timestamp")
    if not isinstance(outcome, payment_providers.ProviderOutcome):
        raise ledger.LedgerError("provider_outcome_invalid")
    if (not isinstance(outcome.event_id, str) or not 1 <= len(outcome.event_id) <= 128
            or not isinstance(outcome.provider_reference, str)
            or not REFERENCE.fullmatch(outcome.provider_reference)
            or outcome.state not in (Payment.State.SUCCEEDED, Payment.State.FAILED)
            or type(outcome.amount_minor) is not int or outcome.amount_minor <= 0
            or not isinstance(outcome.currency, str)
            or outcome.occurred_at.tzinfo is None
            or (outcome.state == Payment.State.SUCCEEDED and outcome.reason_code)
            or (outcome.state == Payment.State.FAILED and not REASON.fullmatch(outcome.reason_code))):
        raise ledger.LedgerError("provider_outcome_invalid")
    if outcome.provider_reference != submission.provider_reference:
        raise ledger.LedgerError("provider_reference_mismatch")
    if outcome.amount_minor != payment.amount_minor:
        raise ledger.LedgerError("provider_amount_mismatch")
    if outcome.currency != payment.currency:
        raise ledger.LedgerError("provider_currency_mismatch")
    if outcome.occurred_at < submission.submitted_at:
        raise ledger.LedgerError("provider_outcome_before_submission")
    skew = getattr(adapter, "max_future_clock_skew", None)
    if not isinstance(skew, timedelta) or skew < timedelta(0):
        raise policy.PolicyUnavailable("provider_clock_skew")
    if outcome.occurred_at > received_at + skew:
        raise ledger.LedgerError("provider_outcome_future")
    return outcome


def _record_outcome_locked(payment, submission, adapter, outcome, *, received_at):
    outcome = _validated_outcome(payment, submission, adapter, outcome, received_at=received_at)
    digest = outcome.digest()
    existing = PaymentProviderOutcome.objects.filter(payment=payment).first()
    if existing is not None:
        if existing.outcome_hash != digest:
            raise ledger.LedgerError("payment_settled")
        return payment
    duplicate_event = PaymentProviderOutcome.objects.filter(
        provider=adapter.name, event_id=outcome.event_id
    ).first()
    if duplicate_event is not None and duplicate_event.payment_id != payment.id:
        raise ledger.LedgerError("provider_event_conflict")
    if payment.state != Payment.State.CREATED:
        raise ledger.LedgerError("payment_settled")

    now = outcome.occurred_at
    payment.version += 1
    payment.settled_at = now
    if outcome.state == Payment.State.SUCCEEDED:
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
        payment.state, payment.failure_code = Payment.State.FAILED, outcome.reason_code
        payment.save(update_fields=["state", "version", "failure_code", "settled_at"])
        _fact(payment, FAILED, {"order_id": str(payment.order_id), "payment_id": str(payment.id),
                                "reason_code": outcome.reason_code}, now)
    PaymentProviderOutcome.objects.create(
        payment=payment, provider=adapter.name, event_id=outcome.event_id,
        provider_reference=outcome.provider_reference, state=outcome.state, amount_minor=outcome.amount_minor,
        currency=outcome.currency, reason_code=outcome.reason_code, outcome_hash=digest, occurred_at=now)
    return payment


def record_provider_outcome(payment_id, adapter, outcome, *, received_at=None):
    """Apply one verified provider result. Exact repeats return; contradictions and mismatches write nothing."""
    adapter = _approved_adapter(adapter)
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=payment_id)
        submission = PaymentProviderSubmission.objects.filter(payment=payment).first()
        if submission is None:
            raise ledger.LedgerError("payment_not_submitted")
        return _record_outcome_locked(
            payment, submission, adapter, outcome, received_at=received_at or timezone.now())


def receive_webhook(adapter, raw_body, headers, *, now=None):
    """Signed fail-closed webhook boundary. Verification and retrieval must agree before any state change.

    There is deliberately no HTTP route or production adapter. This function is ready for a future Finance-owned
    route only after the actual provider protocol and signature key have been approved.
    """
    adapter = _approved_adapter(adapter)
    if not isinstance(raw_body, bytes) or len(raw_body) > MAX_WEBHOOK_BODY:
        raise ledger.LedgerError("provider_webhook_invalid")
    now = now or timezone.now()
    # An adapter verifies raw bytes before it is allowed to parse business fields.
    verified = adapter.verify_webhook(raw_body, headers, now=now)
    if not isinstance(verified, payment_providers.ProviderOutcome):
        raise ledger.LedgerError("provider_webhook_invalid")
    payload_hash = hashlib.sha256(raw_body).hexdigest()
    receipt = PaymentWebhookReceipt.objects.filter(provider=adapter.name, event_id=verified.event_id).first()
    if receipt is not None:
        if receipt.payload_hash != payload_hash:
            raise ledger.LedgerError("provider_webhook_conflict")
        return receipt.payment
    retrieved = adapter.retrieve(verified.provider_reference)
    if not isinstance(retrieved, payment_providers.ProviderOutcome) or retrieved != verified:
        raise ledger.LedgerError("provider_retrieve_mismatch")
    with transaction.atomic():
        submission = PaymentProviderSubmission.objects.select_related("payment").filter(
            provider=adapter.name, provider_reference=verified.provider_reference
        ).first()
        if submission is None:
            raise ledger.LedgerError("provider_reference_mismatch")
        payment = Payment.objects.select_for_update().get(pk=submission.payment_id)
        receipt = PaymentWebhookReceipt.objects.filter(provider=adapter.name, event_id=verified.event_id).first()
        if receipt is not None:
            if receipt.payload_hash != payload_hash or receipt.payment_id != payment.id:
                raise ledger.LedgerError("provider_webhook_conflict")
            return payment
        payment = _record_outcome_locked(payment, submission, adapter, verified, received_at=now)
        PaymentWebhookReceipt.objects.create(
            provider=adapter.name, event_id=verified.event_id, payload_hash=payload_hash,
            payment=payment, received_at=now)
        return payment


def settle(payment_id, outcome, *, reason_code="sandbox_declined", now=None):
    """Compatibility command path: explicitly submit to the sandbox, then apply its deterministic outcome."""
    if outcome not in ("succeeded", "failed") or not REASON.fullmatch(reason_code):
        raise ValueError("outcome")
    now = now or timezone.now()
    adapter = payment_providers.sandbox_provider()
    submission = submit(payment_id, adapter, now=now)
    payment = Payment.objects.get(pk=submission.payment_id)
    provider_outcome = adapter.outcome(payment, outcome, reason_code=reason_code, now=now)
    return record_provider_outcome(payment.id, adapter, provider_outcome, received_at=now)


def _entry_value(entry):
    if not isinstance(entry, payment_providers.ReconciliationEntry):
        raise ledger.LedgerError("provider_reconciliation_invalid")
    if (not isinstance(entry.provider_reference, str) or not REFERENCE.fullmatch(entry.provider_reference)
            or entry.state not in (Payment.State.SUCCEEDED, Payment.State.FAILED)
            or type(entry.amount_minor) is not int or entry.amount_minor <= 0
            or not isinstance(entry.currency, str) or not re.fullmatch(r"[A-Z]{3}", entry.currency)
            or entry.occurred_at.tzinfo is None
            or (entry.state == Payment.State.SUCCEEDED and entry.reason_code)
            or (entry.state == Payment.State.FAILED and not REASON.fullmatch(entry.reason_code))):
        raise ledger.LedgerError("provider_reconciliation_invalid")
    return entry.value()


def _journal_reasons(payment, outcome):
    """Compare the successful payment's actual journal with the reviewed template and accepted provider outcome."""
    journal = payment.journal
    if outcome.state == Payment.State.FAILED:
        return ["unexpected_journal"] if journal is not None else []
    if journal is None:
        return ["journal_missing"]
    try:
        template = policy.template(TEMPLATE)
        amounts = {
            "gross": payment.amount_minor,
            "organizer_payable": payment.organizer_payable_minor,
            "platform_fee": payment.platform_fee_minor,
        }
        expected_lines = sorted(
            (line["account"], line["side"], amounts[line["amount"]], payment.currency)
            for line in template["lines"] if amounts.get(line["amount"], 0) != 0
        )
    except (KeyError, policy.PolicyUnavailable):
        return ["journal_policy_unavailable"]
    actual_lines = sorted(
        (row.account.code, row.side, row.amount_minor, row.currency_id)
        for row in journal.postings.select_related("account")
    )
    reasons = []
    if journal.book.label != template["book"]:
        reasons.append("journal_book_mismatch")
    if journal.kind != template["kind"]:
        reasons.append("journal_kind_mismatch")
    if journal.template != template["template"]:
        reasons.append("journal_template_mismatch")
    if journal.source_ref != f"order:{payment.order_id}":
        reasons.append("journal_reference_mismatch")
    if journal.idempotency_key != f"payment:{payment.id}":
        reasons.append("journal_idempotency_mismatch")
    if journal.policy_hashes != [posting.template_hash(template)]:
        reasons.append("journal_policy_hash_mismatch")
    if (journal.period.book_id != journal.book_id
            or not journal.period.starts_at <= outcome.occurred_at < journal.period.ends_at):
        reasons.append("journal_period_mismatch")
    if actual_lines != expected_lines:
        reasons.append("journal_postings_mismatch")
    return reasons


def _expected_reconciliation_outcome(payment, outcome):
    return {
        "state": outcome.state,
        "amount_minor": outcome.amount_minor,
        "currency": outcome.currency,
        "occurred_at": outcome.occurred_at.isoformat(),
        "reason_code": outcome.reason_code,
    }


def _reconciliation_rows(adapter, reconciliation_date, raw):
    grouped = defaultdict(list)
    for value in raw:
        grouped[value["provider_reference"]].append(value)
    start = datetime.combine(reconciliation_date, time.min, tzinfo=UTC)
    end = datetime.combine(reconciliation_date + timedelta(days=1), time.min, tzinfo=UTC)
    day_outcomes = list(PaymentProviderOutcome.objects.filter(
        provider=adapter.name, occurred_at__gte=start, occurred_at__lt=end
    ).select_related("payment__journal__period", "payment__journal__book", "payment__provider_submission"))
    expected_by_reference = {outcome.provider_reference: outcome for outcome in day_outcomes}
    statement_references = set(grouped)
    other_outcomes = {
        outcome.provider_reference: outcome
        for outcome in PaymentProviderOutcome.objects.filter(
            provider=adapter.name, provider_reference__in=statement_references
        ).select_related("payment__journal__period", "payment__journal__book", "payment__provider_submission")
        if outcome.provider_reference not in expected_by_reference
    }
    references = sorted(set(expected_by_reference) | statement_references)
    rows = []
    for reference in references:
        accepted = expected_by_reference.get(reference)
        other_day = other_outcomes.get(reference)
        observations = grouped.get(reference, [])
        observed = observations[0] if len(observations) == 1 else observations
        payment = accepted.payment if accepted is not None else (
            other_day.payment if other_day is not None else None)
        expected = _expected_reconciliation_outcome(payment, accepted) if accepted is not None else {}
        reason_codes = []
        if not observations and accepted is not None:
            state = PaymentReconciliationRecord.State.UNMATCHED
            reason_codes.append("provider_statement_missing")
        elif accepted is None and other_day is not None:
            state = PaymentReconciliationRecord.State.EXCEPTION
            reason_codes.append("finance_outcome_day_mismatch")
            expected = _expected_reconciliation_outcome(other_day.payment, other_day)
        elif accepted is None:
            state = PaymentReconciliationRecord.State.UNMATCHED
            reason_codes.append("finance_outcome_missing")
        else:
            if len(observations) != 1:
                reason_codes.append("duplicate_provider_statement_line")
            else:
                for field in ("state", "amount_minor", "currency", "occurred_at", "reason_code"):
                    if observations[0][field] != expected[field]:
                        reason_codes.append(field + "_mismatch")
                if accepted.payment.state != accepted.state:
                    reason_codes.append("payment_state_mismatch")
                if accepted.payment.amount_minor != accepted.amount_minor:
                    reason_codes.append("payment_amount_mismatch")
                if accepted.payment.currency != accepted.currency:
                    reason_codes.append("payment_currency_mismatch")
                if accepted.payment.settled_at != accepted.occurred_at:
                    reason_codes.append("payment_settled_at_mismatch")
                if accepted.state == Payment.State.FAILED and accepted.payment.failure_code != accepted.reason_code:
                    reason_codes.append("payment_failure_reason_mismatch")
                reason_codes.extend(_journal_reasons(payment, accepted))
            state = (PaymentReconciliationRecord.State.MATCHING if not reason_codes
                     else PaymentReconciliationRecord.State.EXCEPTION)
        rows.append({
            "provider_reference": reference,
            "payment": payment,
            "state": state,
            "expected": expected,
            "observed": observed or {},
            "reason_codes": sorted(set(reason_codes)),
        })

    return rows


def _create_reconciliation_run(adapter, reconciliation_date, input_hash, completed_at, raw):
    """Serialize first-run and correction creation behind a conflict-safe provider/day row."""
    for attempt in range(MAX_RECONCILIATION_LOCK_RETRIES):
        try:
            with transaction.atomic():
                if connection.vendor == "postgresql":
                    lock_key = int.from_bytes(
                        hashlib.sha256(
                            f"finance.reconciliation:{adapter.name}:{reconciliation_date.isoformat()}".encode()
                        ).digest()[:8],
                        byteorder="big",
                        signed=True,
                    )
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [lock_key])
                PaymentReconciliationDayLock.objects.get_or_create(
                    provider=adapter.name, reconciliation_date=reconciliation_date)
                if connection.vendor != "postgresql":
                    PaymentReconciliationDayLock.objects.select_for_update().get(
                        provider=adapter.name, reconciliation_date=reconciliation_date)
                existing = PaymentReconciliationRun.objects.filter(
                    provider=adapter.name, reconciliation_date=reconciliation_date,
                    input_hash=input_hash
                ).first()
                if existing is not None:
                    return existing
                latest = PaymentReconciliationRun.objects.filter(
                    provider=adapter.name, reconciliation_date=reconciliation_date
                ).order_by("-revision").first()
                run = PaymentReconciliationRun.objects.create(
                    provider=adapter.name, reconciliation_date=reconciliation_date,
                    revision=1 if latest is None else latest.revision + 1, supersedes=latest,
                    input_hash=input_hash, completed_at=completed_at)
                PaymentReconciliationRecord.objects.bulk_create([
                    PaymentReconciliationRecord(run=run, **row)
                    for row in _reconciliation_rows(adapter, reconciliation_date, raw)
                ])
                return run
        except IntegrityError:
            if attempt + 1 == MAX_RECONCILIATION_LOCK_RETRIES:
                raise ledger.LedgerError("reconciliation_conflict") from None
    raise ledger.LedgerError("reconciliation_conflict")  # unreachable; documents the bounded retry contract


def reconcile_daily(adapter, reconciliation_date, statement_raw, *, completed_at=None):
    """Compare an independently supplied completed-day provider statement with immutable Finance evidence.

    Reconciliation never posts or repairs. Identical statement bytes return the same run. A changed statement for
    a completed day creates a new append-only revision and supersedes the previous run. Current/future UTC days are
    refused, because accepting them would freeze an incomplete provider day.
    """
    adapter = _approved_adapter(adapter)
    if not isinstance(reconciliation_date, date) or isinstance(reconciliation_date, datetime):
        raise ledger.LedgerError("reconciliation_date_invalid")
    if not isinstance(statement_raw, bytes) or not statement_raw or len(statement_raw) > MAX_PROVIDER_STATEMENT:
        raise ledger.LedgerError("provider_statement_invalid")
    if reconciliation_date >= timezone.now().astimezone(UTC).date():
        raise ledger.LedgerError("reconciliation_day_incomplete")
    if completed_at is None:
        completed_at = timezone.now()
    if completed_at.tzinfo is None:
        raise ledger.LedgerError("provider_timestamp")
    day_end = datetime.combine(reconciliation_date + timedelta(days=1), time.min, tzinfo=UTC)
    if completed_at.astimezone(UTC) < day_end:
        raise ledger.LedgerError("reconciliation_day_incomplete")
    try:
        supplied = adapter.parse_reconciliation_statement(
            statement_raw, reconciliation_date=reconciliation_date)
        raw = [_entry_value(entry) for entry in supplied]
    except (TypeError, ValueError):
        raise ledger.LedgerError("provider_statement_invalid") from None
    if any(datetime.fromisoformat(value["occurred_at"]).astimezone(UTC).date() != reconciliation_date
           for value in raw):
        raise ledger.LedgerError("provider_statement_day_mismatch")
    input_hash = hashlib.sha256(statement_raw).hexdigest()
    return _create_reconciliation_run(
        adapter, reconciliation_date, input_hash, completed_at, raw)
