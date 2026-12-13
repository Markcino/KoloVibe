"""E5c: only a verified, signed Finance payment fact issues tickets; once, within inventory, never late.

The Finance keys here are generated per test run. The fee and refund policies are test data (tests/support.py).
"""
import base64
import json
import os
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from service import event_signing
from service.errors import ApiError
from service.models import Event, FinanceFact, Order, Reservation, Ticket, TicketType

from .support import POLICY
from .test_orders import OrderTestCase

SUCCEEDED, FAILED = "kolovibe.finance.payment.succeeded.v1", "kolovibe.finance.payment.failed.v1"


def keypair(key_id):
    private = Ed25519PrivateKey.generate()
    seed = private.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                 serialization.NoEncryption())
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return {"key_id": key_id, "private_key": base64.b64encode(seed).decode()}, base64.b64encode(public).decode()


FINANCE_KEY, FINANCE_PUBLIC = keypair("finance-test-1")
ROGUE_KEY, ROGUE_PUBLIC = keypair("business-test-1")
TRUST = {"finance": {"finance-test-1": FINANCE_PUBLIC}, "business": {"business-test-1": ROGUE_PUBLIC}}


class SignedFacts:
    """Mixin: Finance-signed domain-v1 facts addressed to Events, built with the shared signing code."""

    def setUp(self):
        super().setUp()
        self.environment = patch.dict(os.environ, {
            "KOLOVIBE_ENV": "local", "KOLOVIBE_EVENT_SIGNING_KEY": json.dumps(FINANCE_KEY),
            "KOLOVIBE_EVENT_TRUST": json.dumps(TRUST)})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        for name in ("KOLOVIBE_EVENT_SIGNING_KEY_FILE", "KOLOVIBE_EVENT_TRUST_FILE"):
            os.environ.pop(name, None)

    def fact(self, order, kind=SUCCEEDED, *, payment=None, money=None, version=2, event_id=None, occurred=None,
             data=None, aggregate=None, audience="events", producer="finance", key=None):
        payment = payment or self.payments.setdefault(order["id"], str(uuid4()))
        if data is None:
            data = {"order_id": order["id"], "payment_id": payment}
            if kind == SUCCEEDED:
                data |= {"journal_id": str(uuid4()), "money": money or order["total"]}
            else:
                data["reason_code"] = "sandbox_declined"
        envelope = event_signing.domain_envelope(event_id or uuid4(), kind, producer=producer,
                                                 aggregate_id=aggregate or payment, aggregate_version=version,
                                                 data=data, now=occurred)
        with patch.dict(os.environ, {"KOLOVIBE_EVENT_SIGNING_KEY": json.dumps(key or FINANCE_KEY)}):
            return event_signing.domain_wire_args(envelope, audience=audience)

    def deliver(self, args, **kwargs):
        from service import finance_facts
        return finance_facts.receive(*args, **kwargs)


class FactTestCase(SignedFacts, OrderTestCase):
    def setUp(self):
        super().setUp()
        self.payments = {}

    def ordered(self, *lines, actor=None):
        actor = actor or self.buyer
        status, order = self.order(self.held(*(lines or ((self.general, 2), (self.vip, 1))), actor=actor), actor=actor)
        self.assertEqual(status, 202, order)
        return order


class IssuanceTests(FactTestCase):
    def test_a_verified_success_pays_the_order_and_issues_one_ticket_per_unit(self):
        order = self.ordered()
        self.assertEqual(self.deliver(self.fact(order)), "applied")
        row = Order.objects.get(pk=order["id"])
        self.assertEqual((row.state, str(row.payment_id), row.version), ("paid", self.payments[order["id"]], 2))
        self.assertIsNotNone(row.paid_at)
        tickets = list(Ticket.objects.filter(order=row).order_by("sequence"))
        self.assertEqual([t.sequence for t in tickets], [1, 2, 3])
        self.assertEqual({t.account_id for t in tickets}, {self.buyer})
        self.assertEqual(sorted(str(t.ticket_type_id) for t in tickets),
                         sorted([self.general["id"]] * 2 + [self.vip["id"]]))
        self.assertEqual({(t.state, t.credential_version, str(t.event_id)) for t in tickets},
                         {("issued", 1, self.event)})
        self.assertEqual(Reservation.objects.get(pk=order["reservation_id"]).state, "converted")
        self.assertEqual((self.stock(self.general), self.stock(self.vip)), ((0, 2), (0, 1)))
        inbox = FinanceFact.objects.get()
        self.assertEqual((inbox.outcome, inbox.producer, str(inbox.order_id), inbox.aggregate_version),
                         ("applied", "finance", order["id"], 2))
        status, body = self.call("order_get", {"order_id": order["id"]}, actor=self.buyer)
        self.assertEqual((body["state"], body["payment_id"]), ("paid", self.payments[order["id"]]))

    def test_a_redelivered_fact_is_a_no_op_and_a_changed_body_is_an_integrity_conflict(self):
        order = self.ordered()
        args = self.fact(order)
        self.assertEqual(self.deliver(args), "applied")
        for _ in range(3):
            self.assertEqual(self.deliver(args), "duplicate")
        changed = self.fact(order, event_id=args[0], money={"amount": "1.00", "currency": "USD"})
        self.assertEqual(self.deliver(changed), "integrity_conflict")
        self.assertEqual(Ticket.objects.count(), 3)
        self.assertEqual(FinanceFact.objects.count(), 1)
        self.assertEqual(Order.objects.get(pk=order["id"]).version, 2)
        self.assertEqual(self.stock(self.general), (0, 2))

    def test_a_new_fact_for_the_same_payment_issues_nothing_more(self):
        order = self.ordered()
        self.assertEqual(self.deliver(self.fact(order)), "applied")
        self.assertEqual(self.deliver(self.fact(order)), "already_applied")
        self.assertEqual(self.deliver(self.fact(order, version=1)), "stale")
        self.assertEqual(Ticket.objects.count(), 3)
        self.assertEqual(Order.objects.get(pk=order["id"]).state, "paid")

    def test_orders_are_independent_and_inventory_is_never_oversold(self):
        orders = [self.ordered((self.vip, 1), actor=uuid4()) for _ in range(2)]
        status, body = self.reserve((self.vip, 1), actor=uuid4())
        self.assertEqual((status, body["code"]), (409, "sold_out"))  # two VIP in total, both held
        for order in orders:
            self.assertEqual(self.deliver(self.fact(order)), "applied")
        self.assertEqual(self.stock(self.vip), (0, 2))
        self.assertEqual(Ticket.objects.filter(ticket_type_id=self.vip["id"]).count(), 2)


class RefusalTests(FactTestCase):
    def assert_nothing_happened(self, order):
        self.assertFalse(Ticket.objects.exists())
        self.assertFalse(FinanceFact.objects.exists())
        self.assertEqual(Order.objects.get(pk=order["id"]).state, "pending_payment")

    def test_unverified_messages_are_terminal_and_change_nothing(self):
        order = self.ordered()
        good = self.fact(order)
        tampered_data = dict(good[2], data={**good[2]["data"], "order_id": str(uuid4())})
        cases = {
            "unsigned": good[:3] + [None],
            "wrong audience": self.fact(order, audience="identity"),
            "wrong producer key": self.fact(order, key=ROGUE_KEY),
            "producer not allowed": self.fact(order, producer="business", key=ROGUE_KEY),
            "tampered body": [good[0], good[1], tampered_data, good[3]],
            "unknown type": [good[0], "kolovibe.finance.refund.settled.v1", good[2], good[3]],
            "bad signature": good[:3] + [{**good[3], "signature": good[3]["signature"][:-4] + "AAAA"}],
        }
        for name, args in cases.items():
            with self.subTest(name), self.assertRaises(event_signing.UnverifiedEvent):
                self.deliver(args)
        with patch.dict(os.environ, {"KOLOVIBE_EVENT_TRUST": json.dumps({})}):
            with self.assertRaises(event_signing.UnverifiedEvent):  # no trusted key: fail closed
                self.deliver(good)
        self.assert_nothing_happened(order)

    def test_the_data_must_match_the_catalogue_schema_exactly(self):
        order = self.ordered()
        payment = str(uuid4())
        base = {"order_id": order["id"], "payment_id": payment, "journal_id": str(uuid4()), "money": order["total"]}
        cases = [
            {**base, "extra": "x"},
            {k: v for k, v in base.items() if k != "journal_id"},
            {**base, "order_id": order["id"].upper()},
            {**base, "money": {"amount": "56.25", "currency": "usd"}},
            {**base, "money": {"amount": "-1", "currency": "USD"}},
            {**base, "money": {"amount": "1", "currency": "USD", "x": 1}},
            {**base, "money": "56.25"},
        ]
        for data in cases:
            with self.subTest(data=data), self.assertRaises(event_signing.UnverifiedEvent):
                self.deliver(self.fact(order, payment=payment, data=data))
        with self.assertRaises(event_signing.UnverifiedEvent):  # the aggregate must be the payment itself
            self.deliver(self.fact(order, payment=payment, aggregate=str(uuid4())))
        with self.assertRaises(event_signing.UnverifiedEvent):
            self.deliver(self.fact(order, FAILED, data={"order_id": order["id"], "payment_id": payment,
                                                        "reason_code": "Not A Code"}))
        self.assert_nothing_happened(order)

    def test_an_unknown_order_is_recorded_and_nothing_is_issued(self):
        ghost = {"id": str(uuid4()), "total": {"amount": "10.00", "currency": "USD"}}
        self.assertEqual(self.deliver(self.fact(ghost)), "unknown_order")
        self.assertEqual(FinanceFact.objects.get().outcome, "unknown_order")
        self.assertFalse(Ticket.objects.exists())

    def test_a_different_amount_or_currency_moves_the_order_to_exception(self):
        for money in ({"amount": "56.24", "currency": "USD"}, {"amount": "56.25", "currency": "LRD"},
                      {"amount": "56.25", "currency": "EUR"}):
            with self.subTest(money=money):
                order = self.ordered((self.general, 1), actor=uuid4())
                self.assertEqual(self.deliver(self.fact(order, money=money)), "mismatch")
                row = Order.objects.get(pk=order["id"])
                self.assertEqual(row.state, "exception")
                self.assertFalse(Ticket.objects.filter(order=row).exists())
                self.assertEqual(Reservation.objects.get(pk=order["reservation_id"]).state, "expired")
        self.assertEqual(self.stock(self.general), (0, 0))  # each hold ended at once: nothing held, nothing sold

    def test_a_missing_currency_policy_rolls_back_for_a_retry(self):
        order = self.ordered()
        args = self.fact(order)
        with override_settings(EVENTS_POLICY={k: v for k, v in POLICY.items() if k != "ticket_currencies"}):
            with self.assertRaises(ApiError):
                self.deliver(args)
        self.assert_nothing_happened(order)
        self.assertEqual(self.deliver(args), "applied")  # the same fact applies once policy is back


class LateAndContradictoryTests(FactTestCase):
    def test_a_success_after_the_hold_expired_never_reacquires_inventory(self):
        order = self.ordered()
        past = timezone.now() - timedelta(seconds=1)
        Reservation.objects.filter(pk=order["reservation_id"]).update(expires_at=past)
        Order.objects.filter(pk=order["id"]).update(expires_at=past)
        self.call("order_get", {"order_id": order["id"]}, actor=self.buyer)  # lazy expiry
        self.assertEqual(Order.objects.get(pk=order["id"]).state, "expired")
        self.assertEqual(self.deliver(self.fact(order)), "late_exception")
        row = Order.objects.get(pk=order["id"])
        self.assertEqual((row.state, str(row.payment_id)), ("exception", self.payments[order["id"]]))
        self.assertFalse(Ticket.objects.exists())
        self.assertEqual((self.stock(self.general), self.stock(self.vip)), ((0, 0), (0, 0)))

    def test_a_success_settled_after_the_hold_ended_but_before_the_sweep_is_late(self):
        order = self.ordered()
        expires = Order.objects.get(pk=order["id"]).expires_at
        self.assertEqual(self.deliver(self.fact(order, occurred=expires + timedelta(seconds=1))), "late_exception")
        self.assertEqual(Reservation.objects.get(pk=order["reservation_id"]).state, "expired")
        self.assertEqual(Order.objects.get(pk=order["id"]).state, "exception")
        self.assertEqual(self.stock(self.general), (0, 0))
        self.assertFalse(Ticket.objects.exists())

    def test_a_success_after_the_buyer_cancelled_is_late(self):
        order = self.ordered()
        self.call("order_cancel", {"order_id": order["id"], "version": 1, "reason_code": "changed_mind"},
                  actor=self.buyer)
        self.assertEqual(self.deliver(self.fact(order)), "late_exception")
        self.assertEqual(Order.objects.get(pk=order["id"]).state, "exception")
        self.assertFalse(Ticket.objects.exists())
        self.assertEqual(self.stock(self.general), (0, 0))

    def test_a_success_for_a_cancelled_event_issues_nothing_and_returns_the_stock(self):
        order = self.ordered()
        Event.objects.filter(pk=self.event).update(state="cancelled")
        self.assertEqual(self.deliver(self.fact(order)), "event_closed")
        self.assertEqual(Order.objects.get(pk=order["id"]).state, "exception")
        self.assertEqual(self.stock(self.general), (0, 0))
        self.assertFalse(Ticket.objects.exists())

    def test_a_failure_issues_nothing_and_a_later_success_for_it_is_contradictory(self):
        order = self.ordered()
        self.assertEqual(self.deliver(self.fact(order, FAILED)), "recorded")
        self.assertEqual(Order.objects.get(pk=order["id"]).state, "pending_payment")  # the hold runs its course
        self.assertEqual(self.deliver(self.fact(order)), "contradictory")
        self.assertEqual(Order.objects.get(pk=order["id"]).state, "exception")
        self.assertFalse(Ticket.objects.exists())
        self.assertEqual(Reservation.objects.get(pk=order["reservation_id"]).state, "expired")
        self.assertEqual((self.stock(self.general), self.stock(self.vip)), ((0, 0), (0, 0)))  # returned at once

    def test_a_failure_after_an_applied_success_is_contradictory_and_never_undoes_it(self):
        order = self.ordered()
        self.assertEqual(self.deliver(self.fact(order)), "applied")
        self.assertEqual(self.deliver(self.fact(order, FAILED)), "contradictory")
        self.assertEqual(Order.objects.get(pk=order["id"]).state, "exception")
        self.assertEqual(Ticket.objects.filter(state="issued").count(), 3)  # reconciliation decides, not Events
        self.assertEqual(self.stock(self.general), (0, 2))

    def test_a_success_naming_another_payment_for_a_paid_order_is_contradictory(self):
        order = self.ordered()
        self.assertEqual(self.deliver(self.fact(order)), "applied")
        self.assertEqual(self.deliver(self.fact(order, payment=str(uuid4()))), "contradictory")
        self.assertEqual(Ticket.objects.count(), 3)


class DatabaseGuardTests(FactTestCase):
    def test_the_database_refuses_a_second_ticket_for_a_unit_and_an_unpaid_paid_order(self):
        order = self.ordered()
        self.deliver(self.fact(order))
        ticket = Ticket.objects.first()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Ticket.objects.create(order_id=ticket.order_id, event_id=ticket.event_id,
                                  ticket_type_id=ticket.ticket_type_id, account_id=ticket.account_id,
                                  sequence=ticket.sequence)
        other = self.ordered((self.general, 1), actor=uuid4())
        with self.assertRaises(IntegrityError), transaction.atomic():
            Order.objects.filter(pk=other["id"]).update(state="paid")
        with self.assertRaises(IntegrityError), transaction.atomic():
            FinanceFact.objects.create(producer="finance", event_id=FinanceFact.objects.get().event_id,
                                       event_type=SUCCEEDED, aggregate_id=uuid4(), aggregate_version=2,
                                       body_digest="0" * 64, outcome="recorded")
        with self.assertRaises(IntegrityError), transaction.atomic():
            TicketType.objects.filter(pk=self.general["id"]).update(quantity_sold=5)  # 1 held + 5 sold > 5
        with self.assertRaises(IntegrityError), transaction.atomic():
            Ticket.objects.filter(pk=ticket.pk).update(state="admitted")  # no time or scanner recorded


class SharedSigningCodeTests(SimpleTestCase):
    def test_events_carries_the_identical_shared_signing_module(self):
        services = Path(__file__).resolve().parents[2]
        self.assertEqual((services / "events/service/event_signing.py").read_text(),
                         (services / "identity/service/event_signing.py").read_text())

    def test_only_finance_may_send_payment_facts_to_events(self):
        from service import finance_facts
        self.assertEqual(finance_facts.PRODUCERS, {
            SUCCEEDED: frozenset({"finance"}), FAILED: frozenset({"finance"}),
            "kolovibe.finance.refund.settled.v1": frozenset({"finance"}),
            "kolovibe.finance.refund.failed.v1": frozenset({"finance"})})
        self.assertEqual(finance_facts.AUDIENCE, "events")
