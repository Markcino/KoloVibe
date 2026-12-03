"""E5b sandbox payments: signed Events intent, snapshot verification, fee split, exactly-once settlement and facts.

The chart, template and fee policy here are test data, not approved values (DR-FIN-04, DR-FIN-11, DR-FIN-12,
DR-EV-21, DEC-P2-17).
"""
import hashlib
import hmac
import io
import json
import os
import secrets
import time
import uuid
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.db import IntegrityError, transaction
from django.test import RequestFactory, override_settings
from django.utils import timezone
from service import fees, ledger, payments
from service.models import Journal, Payment, PaymentFact, Posting

from .support import POLICY, LedgerTestCase

FEE_ID = "5f0c6d1e-0000-4000-8000-00000000fee1"
TEMPLATE = {"book": "sandbox-test", "kind": "ticket_payment", "template": "TEST-T1", "lines": [
    {"account": "1200", "side": "debit", "amount": "gross"},
    {"account": "2100", "side": "credit", "amount": "organizer_payable"},
    {"account": "4100", "side": "credit", "amount": "platform_fee"},
]}
PAYMENT_POLICY = {**POLICY, "business_event_templates": {payments.TEMPLATE: TEMPLATE},
                  "ticket_fee_policies": {FEE_ID: {"percent_bps": 500, "fixed_minor": {"USD": 25, "LRD": 0},
                                                   "bearer": "buyer", "rounding": "half_up"}}}
PATH = "/internal/finance/payment-intents"


def fee_policy(**changes):
    return {**PAYMENT_POLICY, "ticket_fee_policies": {FEE_ID: {**PAYMENT_POLICY["ticket_fee_policies"][FEE_ID],
                                                               **changes}}}


class _Answer(io.BytesIO):
    def __init__(self, body, status=200):
        super().__init__(json.dumps(body).encode())
        self.status = status


@override_settings(FINANCE_POLICY=PAYMENT_POLICY)
class PaymentTestCase(LedgerTestCase):
    def setUp(self):
        super().setUp()
        self.payable = self.account("2100", "liability")
        self.order, self.buyer, self.event = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        self.digest = "ab" * 32
        # 2 x 10.00 + 33.33 = 53.33; 5% per line half up: 1.00 + 1.67, plus 0.25 = 2.92; total 56.25.
        self.snapshot = {
            "id": str(self.order), "order_id": str(self.order), "event_id": str(self.event),
            "organizer_id": str(uuid.uuid4()), "payer_account_id": str(self.buyer), "reservation_id": str(uuid.uuid4()),
            "digest": self.digest, "captured_at": timezone.now().isoformat(), "currency": "USD",
            "lines": [{"ticket_type_id": str(uuid.uuid4()), "quantity": 2,
                       "unit_price": {"amount": "10.00", "currency": "USD"}},
                      {"ticket_type_id": str(uuid.uuid4()), "quantity": 1,
                       "unit_price": {"amount": "33.33", "currency": "USD"}}],
            "fee_policy_id": FEE_ID, "refund_policy_id": str(uuid.uuid4())}
        self.peer = None

    def intent(self, **changes):
        body = {"order_id": str(self.order), "buyer_id": str(self.buyer), "event_id": str(self.event),
                "pricing_snapshot_hash": self.digest, "total": {"amount": "56.25", "currency": "USD"},
                "expires_at": (timezone.now() + timedelta(minutes=10)).isoformat()}
        body.update(changes)
        return body

    @contextmanager
    def events_answers(self, snapshot=None, status=200, error=None):
        def answer(audience, path, **kwargs):
            self.assertEqual((audience, path), ("events", f"/internal/events/order-pricing/{self.order}"))
            if error is not None:
                raise error
            return _Answer(self.snapshot if snapshot is None else snapshot, status)
        with patch("service.payments.internal_client.signed_internal_request", side_effect=answer) as peer:
            self.peer = peer
            yield peer

    def send(self, body, caller="events", **answers):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        request = RequestFactory().post(PATH, data=raw, content_type="application/json")
        request.service_caller = caller
        with self.events_answers(**answers):
            response = payments.create_intent(request)
        return response.status_code, json.loads(response.content)

    def created(self):
        status, body = self.send(self.intent())
        self.assertEqual(status, 202, body)
        return Payment.objects.get(pk=body["id"])


class IntentTests(PaymentTestCase):
    def test_an_intent_is_verified_against_the_snapshot_and_split_by_finance(self):
        status, body = self.send(self.intent())
        self.assertEqual((status, body["state"], body["order_id"], body["money"]),
                         (202, "created", str(self.order), {"amount": "56.25", "currency": "USD"}))
        self.assertEqual(set(body), {"id", "state", "order_id", "money", "created_at"})
        payment = Payment.objects.get(pk=body["id"])
        self.assertEqual((payment.amount_minor, payment.organizer_payable_minor, payment.platform_fee_minor,
                          payment.provider, str(payment.fee_policy_id)), (5625, 5333, 292, "sandbox", FEE_ID))
        self.assertEqual(Journal.objects.count(), 0)  # nothing is posted until the payment succeeds

    def test_the_same_request_answers_the_same_payment_and_a_different_one_conflicts(self):
        _, first = self.send(self.intent())
        status, again = self.send(self.intent())
        self.assertEqual((status, again), (200, first))
        self.peer.assert_not_called()  # a known order needs no second read
        status, body = self.send(self.intent(total={"amount": "50.00", "currency": "USD"}))
        self.assertEqual((status, body["code"]), (409, "intent_conflict"))
        self.assertEqual(Payment.objects.count(), 1)

    def test_a_lost_race_answers_the_winner(self):
        _, first = self.send(self.intent())
        real = Payment.objects.filter
        calls = {"n": 0}

        def late(*args, **kwargs):
            calls["n"] += 1
            return Payment.objects.none() if calls["n"] == 1 else real(*args, **kwargs)

        with patch.object(Payment.objects, "filter", side_effect=late):
            status, again = self.send(self.intent())
        self.assertEqual((status, again["id"]), (200, first["id"]))

    def test_the_database_allows_one_payment_per_order_and_a_consistent_split(self):
        payment = self.created()
        for change in ({"amount_minor": 1}, {"provider": "card"}, {"state": "succeeded"}, {"state": "refunded"}):
            with self.subTest(change), self.assertRaises(IntegrityError), transaction.atomic():
                Payment.objects.filter(pk=payment.pk).update(**change)
        with self.assertRaises(IntegrityError), transaction.atomic():
            payment.pk = uuid.uuid4()
            payment.save(force_insert=True)

    def test_a_snapshot_that_is_not_this_order_or_does_not_add_up_is_refused(self):
        mismatches = {
            "another order": {"order_id": str(uuid.uuid4())},
            "another buyer": {"payer_account_id": str(uuid.uuid4())},
            "another event": {"event_id": str(uuid.uuid4())},
            "another digest": {"digest": "cd" * 32},
            "another currency": {"currency": "LRD"},
            "different prices": {"lines": [{"ticket_type_id": str(uuid.uuid4()), "quantity": 1,
                                            "unit_price": {"amount": "1.00", "currency": "USD"}}]},
            "line in another currency": {"lines": [{"ticket_type_id": str(uuid.uuid4()), "quantity": 1,
                                                    "unit_price": {"amount": "56.25", "currency": "LRD"}}]},
        }
        for label, change in mismatches.items():
            with self.subTest(label):
                status, body = self.send(self.intent(), snapshot={**self.snapshot, **change})
                self.assertEqual((status, body["code"]), (409, "pricing_mismatch"))
        self.assertFalse(Payment.objects.exists())

    def test_an_unreadable_snapshot_is_never_guessed(self):
        cases = [{"error": OSError("down")}, {"status": 404}, {"snapshot": []},
                 {"snapshot": {**self.snapshot, "fee_minor": 292}},
                 {"snapshot": {**self.snapshot, "lines": []}},
                 {"snapshot": {**self.snapshot, "lines": [{"ticket_type_id": "x", "quantity": 0,
                                                            "unit_price": {"amount": "1", "currency": "USD"}}]}}]
        for answers in cases:
            with self.subTest(answers):
                status, body = self.send(self.intent(), **answers)
                self.assertEqual((status, body["code"]), (503, "service_unavailable"))
        self.assertFalse(Payment.objects.exists())

    def test_the_fee_policy_fails_closed(self):
        for policy in ({k: v for k, v in PAYMENT_POLICY.items() if k != "ticket_fee_policies"},
                       fee_policy(bearer="nobody"), fee_policy(percent_bps=-1), fee_policy(fixed_minor={"LRD": 0}),
                       {**PAYMENT_POLICY, "ticket_fee_policies": {}}):
            with self.subTest(policy=policy.get("ticket_fee_policies")), override_settings(FINANCE_POLICY=policy):
                status, body = self.send(self.intent())
                self.assertEqual((status, body["code"]), (503, "policy_unavailable"))

    def test_free_lines_and_an_organizer_borne_fee(self):
        snapshot = {**self.snapshot, "lines": [*self.snapshot["lines"], {
            "ticket_type_id": str(uuid.uuid4()), "quantity": 1, "unit_price": {"amount": "0.00", "currency": "USD"}}]}
        with override_settings(FINANCE_POLICY=fee_policy(bearer="organizer")):
            status, body = self.send(self.intent(total={"amount": "53.33", "currency": "USD"}), snapshot=snapshot)
        payment = Payment.objects.get(pk=body["id"])
        self.assertEqual((status, payment.amount_minor, payment.organizer_payable_minor, payment.platform_fee_minor),
                         (202, 5333, 5041, 292))

    def test_only_events_may_ask_and_the_request_is_strict(self):
        self.assertEqual(self.send(self.intent(), caller="gateway")[0], 403)
        good = self.intent()
        cases = {
            "not json": b"{", "extra field": {**good, "fee": "1"},
            "missing field": {k: v for k, v in good.items() if k != "expires_at"},
            "bad order id": {**good, "order_id": "x"}, "upper-case id": {**good, "buyer_id": str(self.buyer).upper()},
            "bad digest": {**good, "pricing_snapshot_hash": "AB" * 32},
            "float total": {**good, "total": {"amount": 56.25, "currency": "USD"}},
            "too precise": {**good, "total": {"amount": "56.251", "currency": "USD"}},
            "zero total": {**good, "total": {"amount": "0", "currency": "USD"}},
            "naive expiry": {**good, "expires_at": "2026-12-03T10:00:00"},
            "far expiry": {**good, "expires_at": (timezone.now() + timedelta(days=1)).isoformat()},
        }
        for label, body in cases.items():
            with self.subTest(label):
                self.assertEqual(self.send(body)[1]["code"], "invalid_request")
        self.assertEqual(self.send({**good, "expires_at": (timezone.now() - timedelta(seconds=1)).isoformat()})[1][
            "code"], "order_expired")
        self.assertEqual(self.send({**good, "total": {"amount": "1", "currency": "EUR"}})[1]["code"],
                         "currency_not_approved")
        self.assertEqual(self.send(json.dumps({**good, "pad": "x" * 5000}).encode())[0], 400)
        self.assertFalse(Payment.objects.exists())


class SettlementTests(PaymentTestCase):
    def test_success_posts_one_balanced_journal_and_one_fact(self):
        payment = payments.settle(self.created().id, "succeeded")
        self.assertEqual((payment.state, payment.version), ("succeeded", 2))
        journal = payment.journal
        self.assertEqual((journal.idempotency_key, journal.source_ref, journal.template),
                         (f"payment:{payment.id}", f"order:{self.order}", "TEST-T1"))
        lines = {(p.account.code, p.side, p.amount_minor) for p in Posting.objects.filter(journal=journal)}
        self.assertEqual(lines, {("1200", "debit", 5625), ("2100", "credit", 5333), ("4100", "credit", 292)})
        fact = PaymentFact.objects.get()
        self.assertEqual((fact.type, fact.aggregate_version, fact.published_at), (payments.SUCCEEDED, 2, None))
        self.assertEqual(fact.data, {"order_id": str(self.order), "payment_id": str(payment.id),
                                     "journal_id": str(journal.id), "money": {"amount": "56.25", "currency": "USD"}})
        self.assertEqual(fact.payload_hash, hashlib.sha256(
            json.dumps(fact.data, sort_keys=True, separators=(",", ":")).encode()).hexdigest())

    def test_settling_is_once(self):
        payment = self.created()
        payments.settle(payment.id, "succeeded")
        self.assertEqual(payments.settle(payment.id, "succeeded").version, 2)
        with self.assertRaises(ledger.LedgerError) as raised:
            payments.settle(payment.id, "failed")
        self.assertEqual(raised.exception.code, "payment_settled")
        self.assertEqual((Journal.objects.count(), PaymentFact.objects.count()), (1, 1))

    def test_failure_posts_nothing_and_records_the_reason(self):
        payment = payments.settle(self.created().id, "failed", reason_code="insufficient_funds")
        self.assertEqual((payment.state, payment.failure_code, payment.journal), ("failed", "insufficient_funds", None))
        self.assertEqual(PaymentFact.objects.get().data, {"order_id": str(self.order), "payment_id": str(payment.id),
                                                         "reason_code": "insufficient_funds"})
        self.assertEqual(Journal.objects.count(), 0)
        with self.assertRaises(ValueError):
            payments.settle(payment.id, "failed", reason_code="Bad Code")

    def test_a_missing_template_or_closed_period_settles_nothing(self):
        payment = self.created()
        without = {k: v for k, v in PAYMENT_POLICY.items() if k != "business_event_templates"}
        with override_settings(FINANCE_POLICY=without), self.assertRaises(payments.policy.PolicyUnavailable):
            payments.settle(payment.id, "succeeded")
        with self.assertRaises(ledger.LedgerError) as raised:
            payments.settle(payment.id, "succeeded", now=self.period.ends_at + timedelta(days=1))
        self.assertEqual(raised.exception.code, "period_unavailable")
        payment.refresh_from_db()
        self.assertEqual((payment.state, payment.version, PaymentFact.objects.count()), ("created", 1, 0))

    def test_an_unbalanced_template_is_refused_by_the_ledger(self):
        payment = self.created()
        lines = [TEMPLATE["lines"][0], {**TEMPLATE["lines"][1], "side": "debit"}, TEMPLATE["lines"][2]]
        policy = {**PAYMENT_POLICY, "business_event_templates": {payments.TEMPLATE: {**TEMPLATE, "lines": lines}}}
        with override_settings(FINANCE_POLICY=policy), self.assertRaises(ledger.LedgerError) as raised:
            payments.settle(payment.id, "succeeded")
        self.assertEqual(raised.exception.code, "journal_unbalanced")

    def test_the_simulator_command(self):
        payment = self.created()
        out = io.StringIO()
        call_command("sandbox_payment_outcome", str(payment.id), "succeeded", stdout=out)
        self.assertEqual(out.getvalue().strip(), f"{payment.id} succeeded version 2")
        with self.assertRaisesMessage(CommandError, "payment_settled"):
            call_command("sandbox_payment_outcome", str(payment.id), "failed")
        with self.assertRaisesMessage(CommandError, "No such payment"):
            call_command("sandbox_payment_outcome", str(uuid.uuid4()), "failed")


class FeeTests(PaymentTestCase):
    def test_rounding_modes(self):
        self.assertEqual(fees._round(5, 10, "half_even"), 0)
        self.assertEqual(fees._round(15, 10, "half_even"), 2)
        self.assertEqual(fees._round(5, 10, "half_up"), 1)
        self.assertEqual(fees._round(9, 10, "down"), 0)


@override_settings(FINANCE_POLICY=PAYMENT_POLICY)
class SignedIntentTests(PaymentTestCase):
    """End to end through the service-identity middleware: only a signed Events request reaches the endpoint."""

    def setUp(self):
        super().setUp()
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        keyfile = Path(temp.name) / "callers.json"
        self.keys = {name: secrets.token_urlsafe(48) for name in ("gateway", "events", "advertising")}
        keyfile.write_text(json.dumps(self.keys))
        patcher = patch.dict(os.environ, {"KOLOVIBE_ENV": "contract-test", "KOLOVIBE_SERVICE_NAME": "finance",
                                          "KOLOVIBE_CALLER_KEYS_FILE": str(keyfile), "KOLOVIBE_CALLER_GATEWAY_KEY": "",
                                          "KOLOVIBE_CALLER_MODERATION_KEY": ""})
        patcher.start()
        self.addCleanup(patcher.stop)

    def post(self, caller, key=None):
        raw = json.dumps(self.intent()).encode()
        stamp, nonce = str(int(time.time())), secrets.token_urlsafe(24)
        canonical = "\n".join((caller, "finance", stamp, nonce, "POST", PATH, hashlib.sha256(raw).hexdigest()))
        signature = hmac.new((key or self.keys[caller]).encode(), canonical.encode(), hashlib.sha256).hexdigest()
        with self.events_answers():
            return self.client.generic("POST", PATH, raw, content_type="application/json",
                                       HTTP_X_KOLOVIBE_CALLER=caller, HTTP_X_KOLOVIBE_TIMESTAMP=stamp,
                                       HTTP_X_KOLOVIBE_NONCE=nonce, HTTP_X_KOLOVIBE_SIGNATURE=signature)

    def test_only_a_signed_events_request_creates_a_payment(self):
        self.assertEqual(self.post("gateway").status_code, 403)
        self.assertEqual(self.post("advertising").status_code, 403)
        self.assertEqual(self.post("events", key=self.keys["gateway"]).status_code, 403)
        self.assertFalse(Payment.objects.exists())
        self.assertEqual(self.post("events").status_code, 202)

    def test_the_events_sale_route_is_gone(self):
        from django.urls import Resolver404, resolve
        with self.assertRaises(Resolver404):
            resolve("/internal/finance/business-events")
