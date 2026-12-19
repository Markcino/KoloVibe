"""Issue 319 slice B: sandbox ticket refunds. Signed Events request, Finance-computed amounts (DEC-P2-27 O2), caps,
exactly-once settlement, refund facts and the append-only guards.

The chart, templates, fee policy and reason codes here are test data, not approved values (DR-FIN-04, DR-FIN-11,
DR-FIN-12, EA-01, owner decision P4).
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
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError

from django.core.management import CommandError, call_command
from django.db import DatabaseError, IntegrityError, transaction
from django.test import RequestFactory, override_settings
from service import event_signing, fact_publisher, ledger, payments, refunds
from service.models import Journal, Payment, Refund, RefundFact, RefundTicket

from .test_fact_publisher import EVENTS_RULES, PublisherTestCase, Recorder
from .test_payments import FEE_ID, PAYMENT_POLICY, PaymentTestCase, _Answer

REFUND_TEMPLATE = {"book": "sandbox-test", "kind": "ticket_refund", "template": "TEST-T4", "lines": [
    {"account": "2100", "side": "debit", "amount": "organizer_payable"},
    {"account": "4100", "side": "debit", "amount": "platform_fee"},
    {"account": "1200", "side": "credit", "amount": "refund_total"},
]}
REASONS = ["changed_plans", "event_cancelled", "not_admitted"]
POLICY = {**PAYMENT_POLICY, "refund_reason_codes": REASONS,
          "business_event_templates": {**PAYMENT_POLICY["business_event_templates"], refunds.TEMPLATE: REFUND_TEMPLATE}}
PATH = "/internal/finance/refund-requests"
RULES = {**EVENTS_RULES, fact_publisher.REFUND_SETTLED: frozenset({"finance"}),
         fact_publisher.REFUND_FAILED: frozenset({"finance"})}


def with_fee(**changes):
    return {**POLICY, "ticket_fee_policies": {FEE_ID: {**POLICY["ticket_fee_policies"][FEE_ID], **changes}}}


class RefundMixin:
    """A succeeded payment for 2 x A (10.00) + 1 x B (33.33), buyer-borne fee 2.92, total 56.25 (test_payments)."""

    def paid(self):
        payment = payments.settle(self.created().id, "succeeded")
        self.type_a, self.type_b = (line["ticket_type_id"] for line in self.snapshot["lines"])
        self.a1, self.a2, self.b1, self.a3 = (str(uuid.uuid4()) for _ in range(4))
        self.types = {self.a1: self.type_a, self.a2: self.type_a, self.b1: self.type_b, self.a3: self.type_a}
        self.events = {}
        return payment

    def ask(self, payment, tickets, kind="buyer_request", reason="changed_plans", refund_id=None, state="approved"):
        refund_id = refund_id or str(uuid.uuid4())
        self.events[refund_id] = {"id": refund_id, "order_id": str(payment.order_id), "kind": kind, "state": state,
                                  "reason_code": reason,
                                  "tickets": [{"ticket_id": t, "ticket_type_id": self.types[t]} for t in sorted(tickets)]}
        return {"order_id": str(payment.order_id), "payment_id": str(payment.id), "refund_request_id": refund_id,
                "ticket_ids": list(tickets), "reason_code": reason, "policy_id": self.snapshot["refund_policy_id"]}

    @contextmanager
    def events_answer(self, events=None, snapshot=None, error=None):
        def answer(audience, path, **kwargs):
            self.assertEqual(audience, "events")
            if path.startswith("/internal/events/order-pricing/"):
                return _Answer(self.snapshot if snapshot is None else snapshot)
            self.assertTrue(path.startswith("/internal/events/refund-requests/"))
            if error is not None:
                raise error
            refund_id = path.rsplit("/", 1)[1]
            body = (self.events if events is None else events).get(refund_id)
            return _Answer(body if body is not None else {}, 200 if body is not None else 404)
        with patch("service.refunds.internal_client.signed_internal_request", side_effect=answer), \
                patch("service.payments.internal_client.signed_internal_request", side_effect=answer):
            yield

    def refund(self, body, caller="events", **answers):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        request = RequestFactory().post(PATH, data=raw, content_type="application/json")
        request.service_caller = caller
        with self.events_answer(**answers):
            response = refunds.create_request(request)
        return response.status_code, json.loads(response.content)

    def accepted(self, payment, tickets, **kwargs):
        status, body = self.refund(self.ask(payment, tickets, **kwargs))
        self.assertEqual(status, 202, body)
        return Refund.objects.get(pk=body["id"])


@override_settings(FINANCE_POLICY=POLICY)
class RefundRequestTests(RefundMixin, PaymentTestCase):
    def test_a_buyer_request_is_priced_by_finance_and_keeps_the_fee(self):
        payment = self.paid()
        body = self.ask(payment, [self.a1])
        status, view = self.refund(body)
        self.assertEqual((status, view["state"], view["money"], view["kind"], view["ticket_ids"], view["payment_id"]),
                         (202, "created", {"amount": "10.00", "currency": "USD"}, "buyer_request", [self.a1],
                          str(payment.id)))
        self.assertEqual(view["id"], body["refund_request_id"])  # the Events refund request id is the refund id
        refund = Refund.objects.get()
        self.assertEqual((refund.amount_minor, refund.organizer_payable_minor, refund.platform_fee_minor),
                         (1000, 1000, 0))
        self.assertEqual(Journal.objects.count(), 1)  # only the payment: nothing posts before the refund settles
        status, again = self.refund(body)
        self.assertEqual((status, again), (200, view))
        status, other = self.refund({**body, "ticket_ids": [self.a2]})
        self.assertEqual((status, other["code"]), (409, "refund_conflict"))
        self.assertEqual(Refund.objects.count(), 1)

    def test_an_organizer_cancellation_refunds_the_fee_once(self):
        payment = self.paid()
        self.accepted(payment, [self.a1])
        refund = self.accepted(payment, [self.a2, self.b1], kind="event_cancellation", reason="event_cancelled")
        self.assertEqual((refund.amount_minor, refund.organizer_payable_minor, refund.platform_fee_minor),
                         (4625, 4333, 292))
        self.assertEqual(sum(r.amount_minor for r in Refund.objects.all()), payment.amount_minor)

    def test_a_full_cancellation_refunds_everything(self):
        payment = self.paid()
        refund = self.accepted(payment, [self.a1, self.a2, self.b1], kind="event_cancellation",
                               reason="event_cancelled")
        self.assertEqual((refund.amount_minor, refund.platform_fee_minor), (5625, 292))

    def test_never_more_tickets_than_bought_never_a_ticket_twice(self):
        payment = self.paid()
        self.accepted(payment, [self.a1, self.a2])
        status, body = self.refund(self.ask(payment, [self.a3]))  # a third ticket of a type bought twice
        self.assertEqual((status, body["code"]), (409, "refund_exceeds_payment"))
        status, body = self.refund(self.ask(payment, [self.a1]))
        self.assertIn((status, body["code"]), {(409, "refund_exceeds_payment"), (409, "refund_exists")})
        self.assertEqual(Refund.objects.count(), 1)

    def test_one_open_refund_per_ticket(self):
        payment = self.paid()
        self.accepted(payment, [self.a1])
        status, body = self.refund(self.ask(payment, [self.a1, self.b1]))
        self.assertEqual((status, body["code"]), (409, "refund_exists"))
        self.assertEqual(RefundTicket.objects.count(), 1)

    def test_an_organizer_borne_fee_is_refunded_only_by_a_full_cancellation(self):
        with override_settings(FINANCE_POLICY=with_fee(bearer="organizer")):
            status, _ = self.send(self.intent(total={"amount": "53.33", "currency": "USD"}))
            self.assertEqual(status, 202)
            payment = payments.settle(Payment.objects.get().id, "succeeded")
            self.type_a, self.type_b = (line["ticket_type_id"] for line in self.snapshot["lines"])
            self.a1, self.a2, self.b1 = (str(uuid.uuid4()) for _ in range(3))
            self.types = {self.a1: self.type_a, self.a2: self.type_a, self.b1: self.type_b}
            self.events = {}
            status, body = self.refund(self.ask(payment, [self.a1]))
            self.assertEqual((status, body["code"]), (503, "refund_allocation_not_approved"))
            refund = self.accepted(payment, [self.a1, self.a2, self.b1], kind="event_cancellation",
                                   reason="event_cancelled")
        self.assertEqual((refund.amount_minor, refund.organizer_payable_minor, refund.platform_fee_minor),
                         (5333, 5041, 292))

    def test_only_events_may_ask_and_the_request_is_strict(self):
        payment = self.paid()
        good = self.ask(payment, [self.a1])
        self.assertEqual(self.refund(good, caller="gateway")[0], 403)
        self.assertEqual(self.refund(good, caller=None)[0], 403)
        cases = {"not json": b"{", "extra field": {**good, "amount": "10.00"},
                 "missing field": {k: v for k, v in good.items() if k != "policy_id"},
                 "no tickets": {**good, "ticket_ids": []}, "duplicate tickets": {**good, "ticket_ids": [self.a1] * 2},
                 "too many tickets": {**good, "ticket_ids": [str(uuid.uuid4()) for _ in range(51)]},
                 "upper-case id": {**good, "order_id": good["order_id"].upper()},
                 "bad reason": {**good, "reason_code": "Bad Reason"},
                 "unlisted reason": {**good, "reason_code": "not_listed"},
                 "too large": b"{" + b" " * 9000 + b"}"}
        for label, body in cases.items():
            with self.subTest(label):
                status, answer = self.refund(body)
                self.assertEqual((status, answer["code"]), (400, "invalid_request"))
        self.assertFalse(Refund.objects.exists())

    def test_undecided_reason_codes_fail_closed(self):
        payment = self.paid()
        for codes in (None, [], ["Bad"], "changed_plans"):
            policy = {**POLICY, "refund_reason_codes": codes}
            if codes is None:
                policy.pop("refund_reason_codes")
            with self.subTest(codes), override_settings(FINANCE_POLICY=policy):
                status, body = self.refund(self.ask(payment, [self.a1]))
                self.assertEqual((status, body["code"]), (503, "policy_unavailable"))
        self.assertFalse(Refund.objects.exists())

    def test_only_a_succeeded_payment_of_this_order_is_refunded(self):
        payment = self.paid()
        status, body = self.refund({**self.ask(payment, [self.a1]), "order_id": str(uuid.uuid4())})
        self.assertEqual((status, body["code"]), (404, "not_found"))
        status, body = self.refund({**self.ask(payment, [self.a1]), "payment_id": str(uuid.uuid4())})
        self.assertEqual((status, body["code"]), (404, "not_found"))
        self.order = uuid.uuid4()
        self.snapshot = {**self.snapshot, "id": str(self.order), "order_id": str(self.order)}
        created = self.created()
        status, body = self.refund(self.ask(created, [self.a1]))
        self.assertEqual((status, body["code"]), (409, "payment_not_settled"))
        self.assertFalse(Refund.objects.exists())

    def test_finance_takes_only_what_events_approved(self):
        payment = self.paid()
        body = self.ask(payment, [self.a1])
        refund_id = body["refund_request_id"]
        events = self.events[refund_id]
        cases = {
            "under review": ({**events, "state": "under_review"}, 409, "refund_not_approved"),
            "rejected": ({**events, "state": "rejected"}, 409, "refund_not_approved"),
            "other tickets": ({**events, "tickets": [{"ticket_id": self.a2, "ticket_type_id": self.type_a}]},
                              409, "refund_mismatch"),
            "other order": ({**events, "order_id": str(uuid.uuid4())}, 409, "refund_mismatch"),
            "other reason": ({**events, "reason_code": "event_cancelled"}, 409, "refund_mismatch"),
            "unknown kind": ({**events, "kind": "goodwill"}, 503, "service_unavailable"),
            "extra field": ({**events, "amount_minor": 1}, 503, "service_unavailable"),
            "not found": (None, 404, "not_found"),
        }
        for label, (answer, code, reason) in cases.items():
            with self.subTest(label):
                status, result = self.refund(body, events={refund_id: answer} if answer else {})
                self.assertEqual((status, result["code"]), (code, reason))
        for error in (OSError("down"), HTTPError("u", 404, "nf", {}, None), HTTPError("u", 500, "x", {}, None)):
            with self.subTest(error):
                status, result = self.refund(body, error=error)
                expected = 404 if getattr(error, "code", None) == 404 else 503
                self.assertEqual(status, expected)
        self.assertFalse(Refund.objects.exists())

    def test_the_snapshot_must_be_the_one_this_payment_was_verified_against(self):
        payment = self.paid()
        body = self.ask(payment, [self.a1])
        cases = {"another digest": ({"digest": "cd" * 32}, "pricing_mismatch"),
                 "another order": ({"order_id": str(uuid.uuid4())}, "pricing_mismatch"),
                 "another price": ({"lines": [{**self.snapshot["lines"][0],
                                               "unit_price": {"amount": "99.00", "currency": "USD"}},
                                              self.snapshot["lines"][1]]}, "pricing_mismatch"),
                 "another refund policy": ({"refund_policy_id": str(uuid.uuid4())}, "refund_policy_mismatch")}
        for label, (change, code) in cases.items():
            with self.subTest(label):
                status, result = self.refund(body, snapshot={**self.snapshot, **change})
                self.assertEqual((status, result["code"]), (409, code))
        self.assertFalse(Refund.objects.exists())

    def test_a_database_outage_fails_closed(self):
        payment = self.paid()
        with patch("service.refunds.Refund.objects.filter", side_effect=DatabaseError("down")):
            status, body = self.refund(self.ask(payment, [self.a1]))
        self.assertEqual((status, body["code"]), (503, "service_unavailable"))


@override_settings(FINANCE_POLICY=POLICY)
class RefundSettlementTests(RefundMixin, PaymentTestCase):
    def test_settlement_posts_one_journal_from_the_template_and_records_the_fact(self):
        payment = self.paid()
        refund = self.accepted(payment, [self.a1, self.a2, self.b1], kind="event_cancellation",
                               reason="event_cancelled")
        settled = refunds.settle(refund.id, "settled")
        self.assertEqual((settled.state, settled.version), ("settled", 2))
        journal = settled.journal
        self.assertEqual((journal.kind, journal.template, journal.idempotency_key, journal.source_ref),
                         ("ticket_refund", "TEST-T4", f"refund:{refund.id}", f"order:{payment.order_id}"))
        lines = sorted((p.account.code, p.side, p.amount_minor) for p in journal.postings.select_related("account"))
        self.assertEqual(lines, [("1200", "credit", 5625), ("2100", "debit", 5333), ("4100", "debit", 292)])
        fact = RefundFact.objects.get()
        self.assertEqual((fact.type, fact.aggregate_version, fact.data),
                         (refunds.SETTLED, 2, {"order_id": str(payment.order_id), "refund_id": str(refund.id),
                                               "journal_id": str(journal.id),
                                               "money": {"amount": "56.25", "currency": "USD"}}))
        self.assertEqual(refunds.settle(refund.id, "settled").version, 2)  # the same outcome again: nothing
        with self.assertRaises(ledger.LedgerError) as raised:
            refunds.settle(refund.id, "failed")
        self.assertEqual(raised.exception.code, "refund_settled")
        self.assertEqual((Journal.objects.count(), RefundFact.objects.count()), (2, 1))

    def test_a_dispute_refund_is_priced_like_a_buyer_request_and_keeps_the_fee(self):
        payment = self.paid()
        status, view = self.refund(self.ask(payment, [self.a1], kind="dispute", reason="not_admitted"))
        self.assertEqual((status, view["kind"], view["money"]), (202, "dispute", {"amount": "10.00", "currency": "USD"}))
        refund = Refund.objects.get()
        self.assertEqual((refund.kind, refund.reason_code, refund.platform_fee_minor), ("dispute", "not_admitted", 0))

    def test_a_dispute_refund_can_never_carry_the_fee(self):
        payment = self.paid()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Refund.objects.create(id=uuid.uuid4(), payment=payment, order_id=payment.order_id, kind="dispute",
                                  reason_code="not_admitted", policy_id=uuid.uuid4(), request_hash="a" * 64,
                                  currency="USD", amount_minor=1292, organizer_payable_minor=1000,
                                  platform_fee_minor=292)

    def test_a_buyer_refund_posts_no_fee_line(self):
        payment = self.paid()
        refund = refunds.settle(self.accepted(payment, [self.a1]).id, "settled")
        lines = sorted((p.account.code, p.side, p.amount_minor) for p in refund.journal.postings.select_related(
            "account"))
        self.assertEqual(lines, [("1200", "credit", 1000), ("2100", "debit", 1000)])

    def test_failure_posts_nothing_frees_the_tickets_and_records_the_fact(self):
        payment = self.paid()
        refund = self.accepted(payment, [self.a1])
        failed = refunds.settle(refund.id, "failed", failure_class="sandbox_declined")
        self.assertEqual((failed.state, failed.journal_id, failed.failure_class), ("failed", None, "sandbox_declined"))
        fact = RefundFact.objects.get()
        self.assertEqual((fact.type, fact.data), (refunds.FAILED, {
            "order_id": str(payment.order_id), "refund_id": str(refund.id), "failure_class": "sandbox_declined"}))
        self.assertEqual(Journal.objects.count(), 1)
        self.accepted(payment, [self.a1])  # a failed refund no longer holds its ticket or its amount

    def test_a_missing_template_or_closed_period_writes_nothing(self):
        refund = self.accepted(self.paid(), [self.a1])
        without = {**POLICY, "business_event_templates": PAYMENT_POLICY["business_event_templates"]}
        with override_settings(FINANCE_POLICY=without), self.assertRaises(payments.policy.PolicyUnavailable):
            refunds.settle(refund.id, "settled")
        with self.assertRaises(ValueError):
            refunds.settle(refund.id, "refunded")
        with self.assertRaises(ValueError):
            refunds.settle(refund.id, "failed", failure_class="Not A Code")
        refund.refresh_from_db()
        self.assertEqual((refund.state, refund.version, RefundFact.objects.count()), ("created", 1, 0))

    def test_the_simulator_command(self):
        refund = self.accepted(self.paid(), [self.a1])
        out = io.StringIO()
        call_command("sandbox_refund_outcome", str(refund.id), "settled", stdout=out)
        self.assertEqual(out.getvalue().strip(), f"{refund.id} settled version 2")
        with self.assertRaisesMessage(CommandError, "refund_settled"):
            call_command("sandbox_refund_outcome", str(refund.id), "failed")
        with self.assertRaisesMessage(CommandError, "No such refund"):
            call_command("sandbox_refund_outcome", str(uuid.uuid4()), "failed")


@override_settings(FINANCE_POLICY=POLICY)
class RefundGuardTests(RefundMixin, PaymentTestCase):
    def test_the_database_refuses_what_the_code_never_does(self):
        payment = self.paid()
        refund = self.accepted(payment, [self.a1])
        for change in ({"amount_minor": 1}, {"platform_fee_minor": 1}, {"kind": "event_cancellation"},
                       {"provider": "card"}, {"state": "settled"}, {"payment_id": payment.id}):
            with self.subTest(change), self.assertRaises(IntegrityError), transaction.atomic():
                Refund.objects.filter(pk=refund.pk).update(**change)
        for query in (Refund.objects.filter(pk=refund.pk), RefundTicket.objects.all()):
            with self.assertRaises(IntegrityError), transaction.atomic():
                query.delete()
        with self.assertRaises(IntegrityError), transaction.atomic():
            RefundTicket.objects.update(unit_price_minor=1)
        failed = refunds.settle(refund.id, "failed")
        for change in ({"state": "settled"}, {"state": "created"}, {"failure_class": "other"}):
            with self.subTest(change), self.assertRaises(IntegrityError), transaction.atomic():
                Refund.objects.filter(pk=failed.pk).update(**change)
        with self.assertRaises(IntegrityError), transaction.atomic():
            RefundTicket.objects.update(open=True)  # a freed ticket never reopens its old refund
        fact = RefundFact.objects.get()
        with self.assertRaises(IntegrityError), transaction.atomic():
            RefundFact.objects.filter(pk=fact.pk).update(data={})
        RefundFact.objects.filter(pk=fact.pk).update(published_at=fact.occurred_at)
        with self.assertRaises(IntegrityError), transaction.atomic():
            RefundFact.objects.filter(pk=fact.pk).update(published_at=None)

    def test_a_buyer_request_can_never_carry_the_fee(self):
        payment = self.paid()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Refund.objects.create(id=uuid.uuid4(), payment=payment, order_id=payment.order_id, kind="buyer_request",
                                  reason_code="changed_plans", policy_id=uuid.uuid4(), request_hash="a" * 64,
                                  currency="USD", amount_minor=1292, organizer_payable_minor=1000,
                                  platform_fee_minor=292)


@override_settings(FINANCE_POLICY=POLICY)
class RefundFactPublishTests(RefundMixin, PublisherTestCase):
    def test_refund_facts_are_sent_signed_with_the_refund_as_the_aggregate(self):
        payment = self.paid()
        refund = refunds.settle(self.accepted(payment, [self.a1]).id, "settled")
        app = Recorder()
        self.assertEqual(fact_publisher.dispatch(app), 2)  # the payment fact, then the refund fact
        self.assertEqual(fact_publisher.dispatch(app), 0)
        name, options = app.sent[1]
        fact = RefundFact.objects.get()
        self.assertEqual((name, options["task_id"]), (fact_publisher.TASK, str(fact.id)))
        envelope = event_signing.verify_domain(*options["args"], audience="events", producers=RULES)
        self.assertEqual(envelope, "finance")
        body = fact_publisher.envelope(fact)
        self.assertEqual((body["type"], body["aggregate_id"], body["aggregate_version"], body["data"]["refund_id"]),
                         (refunds.SETTLED, str(refund.id), 2, str(refund.id)))
        self.assertIsNotNone(RefundFact.objects.get().published_at)

    def test_a_refund_fact_that_does_not_agree_with_itself_is_never_sent(self):
        payment = self.paid()
        refunds.settle(self.accepted(payment, [self.a1]).id, "failed")
        fact = RefundFact.objects.get()
        fact.payload_hash = "0" * 64
        with self.assertRaises(fact_publisher.UnpublishableFact):
            fact_publisher.envelope(fact)
        fact = RefundFact.objects.get()
        fact.type = fact_publisher.SUCCEEDED
        with self.assertRaises(fact_publisher.UnpublishableFact):
            fact_publisher.envelope(fact)


@override_settings(FINANCE_POLICY=POLICY)
class SignedRefundRequestTests(RefundMixin, PaymentTestCase):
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

    def post(self, caller, body, key=None, nonce=None):
        raw = json.dumps(body).encode()
        stamp, nonce = str(int(time.time())), nonce or secrets.token_urlsafe(24)
        canonical = "\n".join((caller, "finance", stamp, nonce, "POST", PATH, hashlib.sha256(raw).hexdigest()))
        signature = hmac.new((key or self.keys[caller]).encode(), canonical.encode(), hashlib.sha256).hexdigest()
        with self.events_answer():
            return self.client.generic("POST", PATH, raw, content_type="application/json",
                                       HTTP_X_KOLOVIBE_CALLER=caller, HTTP_X_KOLOVIBE_TIMESTAMP=stamp,
                                       HTTP_X_KOLOVIBE_NONCE=nonce, HTTP_X_KOLOVIBE_SIGNATURE=signature)

    def test_only_a_signed_events_request_creates_a_refund_and_a_replay_is_refused(self):
        body = self.ask(self.paid(), [self.a1])
        self.assertEqual(self.post("gateway", body).status_code, 403)
        self.assertEqual(self.post("advertising", body).status_code, 403)
        self.assertEqual(self.post("events", body, key=self.keys["gateway"]).status_code, 403)
        self.assertFalse(Refund.objects.exists())
        nonce = secrets.token_urlsafe(24)
        response = self.post("events", body, nonce=nonce)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response["Cache-Control"].count("no-store"), 1)
        self.assertEqual(self.post("events", body, nonce=nonce).status_code, 403)  # the same nonce again
        self.assertEqual(self.post("events", body).status_code, 200)  # a new delivery of the same request
        self.assertEqual(Refund.objects.count(), 1)
