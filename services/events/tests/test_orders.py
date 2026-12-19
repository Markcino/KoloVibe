"""E5a ticket orders: frozen pricing snapshot, fee policy fail-closed, ownership, cancel, expiry, no oversell.

The fee and refund policies used here are test data (tests/support.py), not owner values (DR-EV-21, DR-EV-25).
"""
import hashlib
import json
from datetime import timedelta
from uuid import uuid4

from django.db import IntegrityError, transaction
from django.test import override_settings
from django.utils import timezone
from service.models import AuditEvent, Event, Order, Reservation

from .support import POLICY
from .test_ticketing import TicketingTestCase

FEE = POLICY["ticket_fee_policy"]


def fee_policy(**changes):
    return {**POLICY, "ticket_fee_policy": {**FEE, **changes}}


class OrderTestCase(TicketingTestCase):
    def setUp(self):
        super().setUp()
        self.publish()
        _, self.general = self.ticket_type(amount="10.00", total=5)
        _, self.vip = self.ticket_type(name="VIP", amount="33.33", total=2)

    def held(self, *lines, actor=None):
        status, reservation = self.reserve(*(lines or ((self.general, 2),)), actor=actor)
        self.assertEqual(status, 202, reservation)
        return reservation

    def order(self, reservation, actor=None, verified=True):
        return self.call("order_create", {"event_id": self.event, "reservation_id": reservation["id"]},
                         actor=actor or self.buyer, verified=verified)


class OrderCreateTests(OrderTestCase):
    def test_an_order_freezes_the_price_and_fee_snapshot(self):
        reservation = self.held((self.general, 2), (self.vip, 1))
        status, order = self.order(reservation)
        self.assertEqual(status, 202, order)
        # 2 x 10.00 + 33.33 = 53.33; 5% per line, half up: 1.00 + 1.67 (1.6665), plus 0.25 fixed = 2.92.
        self.assertEqual((order["state"], order["version"], order["total"]),
                         ("pending_payment", 1, {"amount": "56.25", "currency": "USD"}))
        row = Order.objects.get(pk=order["id"])
        self.assertEqual((row.subtotal_minor, row.fee_minor, row.total_minor, row.fee_bearer), (5333, 292, 5625, "buyer"))
        snapshot = row.pricing_snapshot
        self.assertEqual(order["pricing_snapshot_hash"], hashlib.sha256(
            json.dumps(snapshot, sort_keys=True, separators=(",", ":")).encode()).hexdigest())
        self.assertEqual((snapshot["payer_account_id"], snapshot["reservation_id"], snapshot["fee_policy"]["id"],
                          snapshot["refund_policy_id"], snapshot["reservation_snapshot_hash"]),
                         (str(self.buyer), reservation["id"], FEE["id"], POLICY["ticket_refund_policy_id"],
                          reservation["pricing_snapshot_hash"]))
        self.assertEqual(sorted((line["unit_price_minor"], line["quantity"]) for line in snapshot["lines"]),
                         [(1000, 2), (3333, 1)])
        self.assertNotIn("payment_id", order)
        self.assertEqual(Reservation.objects.get(pk=reservation["id"]).state, "active")  # inventory stays held
        self.assertEqual(self.stock(self.general), (2, 0))
        self.assertTrue(AuditEvent.objects.filter(kind="events.order_created").exists())

    def test_fee_rounding_and_bearer_follow_policy_only(self):
        cases = {"half_up": 167, "down": 166, "half_even": 167}
        for mode, percent in cases.items():
            with self.subTest(mode), override_settings(EVENTS_POLICY=fee_policy(rounding=mode)):
                buyer = uuid4()
                status, order = self.order(self.held((self.vip, 1), actor=buyer), actor=buyer)
                self.assertEqual(status, 202, order)
                self.assertEqual(Order.objects.get(pk=order["id"]).fee_minor, percent + 25)
                self.call("order_cancel", {"order_id": order["id"], "version": 1, "reason_code": "changed_mind"},
                          actor=buyer)
        from service import (
            orders,  # after the dispatcher has registered every operation
        )
        self.assertEqual(orders._round(5, 10, "half_even"), 0)
        self.assertEqual(orders._round(15, 10, "half_even"), 2)
        self.assertEqual(orders._round(5, 10, "half_up"), 1)
        with override_settings(EVENTS_POLICY=fee_policy(bearer="organizer")):
            status, order = self.order(self.held())
        row = Order.objects.get(pk=order["id"])
        self.assertEqual((status, row.subtotal_minor, row.fee_minor, row.total_minor), (202, 2000, 125, 2000))

    def test_missing_or_malformed_policy_fails_closed(self):
        reservation = self.held()
        broken = [
            {k: v for k, v in POLICY.items() if k != "ticket_fee_policy"},
            {k: v for k, v in POLICY.items() if k != "ticket_refund_policy_id"},
            fee_policy(percent_bps=10001), fee_policy(percent_bps=2.5), fee_policy(bearer="nobody"),
            fee_policy(rounding="up"), fee_policy(id="not-a-uuid"), fee_policy(fixed_minor={"USD": -1}),
            fee_policy(fixed_minor={"LRD": 0}),  # nothing configured for this order's currency
            {**fee_policy(), "ticket_fee_policy": {**FEE, "tax_bps": 0}},
        ]
        for policy in broken:
            with self.subTest(policy=policy.get("ticket_fee_policy")), override_settings(EVENTS_POLICY=policy):
                status, body = self.order(reservation)
                self.assertEqual((status, body["code"]), (503, "policy_unavailable"))
        self.assertFalse(Order.objects.exists())

    def test_an_organizer_borne_fee_cannot_exceed_the_price_and_free_orders_wait(self):
        _, cheap = self.ticket_type(name="Cheap", amount="0.10", total=5)
        with override_settings(EVENTS_POLICY=fee_policy(bearer="organizer")):
            status, body = self.order(self.held((cheap, 1)))
        self.assertEqual((status, body["code"]), (409, "fee_exceeds_price"))
        _, free = self.ticket_type(name="Free", amount="0", total=5)
        with override_settings(EVENTS_POLICY=fee_policy(fixed_minor={"USD": 0})):
            status, body = self.order(self.held((free, 1)))
        self.assertEqual((status, body["code"]), (409, "free_order_unsupported"))

    def test_only_the_holder_with_a_verified_email_may_order_once(self):
        reservation = self.held()
        self.assertEqual(self.order(reservation, actor=uuid4())[0], 404)
        self.assertEqual(self.order(reservation, verified=False)[0], 403)
        self.assertEqual(self.call("order_create", {"event_id": str(uuid4()), "reservation_id": reservation["id"]},
                                   actor=self.buyer)[0], 404)
        self.assertEqual(self.order(reservation)[0], 202)
        status, body = self.call("order_create", {"event_id": self.event, "reservation_id": reservation["id"]},
                                 actor=self.buyer, key="another-order-key-0001")
        self.assertEqual((status, body["code"]), (409, "order_exists"))
        self.assertEqual(Order.objects.count(), 1)

    def test_the_database_keeps_one_order_per_reservation_and_consistent_totals(self):
        _, order = self.order(self.held())
        row = Order.objects.get(pk=order["id"])
        for change in ({"total_minor": row.total_minor + 1}, {"fee_bearer": "organizer"}, {"state": "settled"},
                       {"total_minor": 0, "subtotal_minor": 0, "fee_minor": 0}):
            with self.subTest(change), self.assertRaises(IntegrityError), transaction.atomic():
                Order.objects.filter(pk=row.pk).update(**change)
        with self.assertRaises(IntegrityError), transaction.atomic():
            row.pk = uuid4()
            row.save(force_insert=True)

    def test_an_expired_or_released_hold_cannot_be_ordered(self):
        reservation = self.held()
        Reservation.objects.filter(pk=reservation["id"]).update(expires_at=timezone.now() - timedelta(seconds=1))
        status, body = self.order(reservation)
        self.assertEqual((status, body["code"]), (409, "reservation_expired"))
        other = self.held()
        self.call("reservation_release", {"reservation_id": other["id"]}, actor=self.buyer)
        self.assertEqual(self.order(other)[1]["code"], "state_conflict")

    def test_an_unlisted_event_cannot_take_orders(self):
        reservation = self.held()
        Event.objects.filter(pk=self.event).update(state="unpublished")
        from service.models import EventListing
        EventListing.objects.filter(event_id=self.event).delete()
        self.assertEqual(self.order(reservation)[0], 404)


class OrderLifecycleTests(OrderTestCase):
    def test_buyers_read_only_their_own_orders(self):
        _, order = self.order(self.held())
        self.assertEqual(self.call("order_get", {"order_id": order["id"]}, actor=self.buyer), (200, order))
        self.assertEqual(self.call("order_get", {"order_id": order["id"]}, actor=uuid4())[0], 404)
        status, page = self.call("order_list", {}, actor=self.buyer)
        self.assertEqual((status, [item["id"] for item in page["items"]]), (200, [order["id"]]))
        self.assertEqual(self.call("order_list", {}, actor=uuid4())[1]["items"], [])

    def test_cancel_releases_the_hold_once(self):
        _, order = self.order(self.held())
        command = {"order_id": order["id"], "version": 1, "reason_code": "changed_mind"}
        self.assertEqual(self.call("order_cancel", {**command, "reason_code": "bored"}, actor=self.buyer)[0], 400)
        self.assertEqual(self.call("order_cancel", command, actor=uuid4())[0], 404)
        status, cancelled = self.call("order_cancel", command, actor=self.buyer)
        self.assertEqual((status, cancelled["state"], cancelled["version"]), (202, "cancelled", 2))
        self.assertEqual(self.stock(self.general), (0, 0))
        self.assertEqual(Reservation.objects.get(pk=order["reservation_id"]).state, "released")
        status, body = self.call("order_cancel", {**command, "version": 2}, actor=self.buyer,
                                 key="another-cancel-key-0001")
        self.assertEqual((status, body["code"]), (409, "state_conflict"))
        self.assertEqual(self.call("order_cancel", command, actor=self.buyer, key="another-cancel-key-0002")[1]["code"],
                         "stale_version")
        self.assertTrue(AuditEvent.objects.filter(kind="events.order_cancelled").exists())

    def test_cancel_without_a_policy_vocabulary_fails_closed(self):
        _, order = self.order(self.held())
        policy = {k: v for k, v in POLICY.items() if k != "order_cancellation_reason_codes"}
        with override_settings(EVENTS_POLICY=policy):
            status, body = self.call("order_cancel", {"order_id": order["id"], "version": 1,
                                                      "reason_code": "changed_mind"}, actor=self.buyer)
        self.assertEqual((status, body["code"]), (503, "policy_unavailable"))

    def test_a_pending_order_holds_its_reservation(self):
        reservation = self.held()
        self.order(reservation)
        status, body = self.call("reservation_release", {"reservation_id": reservation["id"]}, actor=self.buyer)
        self.assertEqual((status, body["code"]), (409, "order_pending"))
        self.assertEqual(self.stock(self.general), (2, 0))

    def test_the_order_expires_with_its_hold_and_never_revives(self):
        _, order = self.order(self.held())
        Reservation.objects.filter(pk=order["reservation_id"]).update(expires_at=timezone.now() - timedelta(seconds=1))
        Order.objects.filter(pk=order["id"]).update(expires_at=timezone.now() - timedelta(seconds=1))
        status, body = self.call("order_get", {"order_id": order["id"]}, actor=self.buyer)
        self.assertEqual((status, body["state"], body["version"]), (200, "expired", 2))
        self.assertEqual(self.stock(self.general), (0, 0))
        status, body = self.call("order_cancel", {"order_id": order["id"], "version": 2,
                                                  "reason_code": "changed_mind"}, actor=self.buyer)
        self.assertEqual((status, body["code"]), (409, "state_conflict"))

    def test_the_sweep_expires_pending_orders(self):
        _, order = self.order(self.held())
        Reservation.objects.filter(pk=order["reservation_id"]).update(expires_at=timezone.now() - timedelta(seconds=1))
        from io import StringIO

        from django.core.management import call_command
        call_command("expire_reservations", stdout=StringIO())
        self.assertEqual(Order.objects.get(pk=order["id"]).state, "expired")

    def test_cancelling_after_the_hold_lapsed_records_expiry(self):
        _, order = self.order(self.held())
        Reservation.objects.filter(pk=order["reservation_id"]).update(expires_at=timezone.now() - timedelta(seconds=1))
        status, body = self.call("order_cancel", {"order_id": order["id"], "version": 1,
                                                  "reason_code": "changed_mind"}, actor=self.buyer)
        self.assertEqual((status, body["code"]), (409, "order_expired"))
        self.assertEqual(Order.objects.get(pk=order["id"]).state, "expired")
        self.assertEqual(self.stock(self.general), (0, 0))

    def test_the_team_sees_state_and_total_never_the_buyer(self):
        _, order = self.order(self.held())
        data = {"organizer_id": self.org, "event_id": self.event}
        status, page = self.call("organizer_order_list", data, actor=self.manager)
        self.assertEqual(status, 200)
        self.assertEqual(page["items"], [{"id": order["id"], "event_id": self.event, "state": "pending_payment",
                                          "total": order["total"], "created_at": order["created_at"]}])
        self.assertEqual(self.call("organizer_order_list", data, actor=self.buyer)[0], 404)


class FinanceSnapshotTests(OrderTestCase):
    """DOC-205 p2_get_events_p2orderpricingsnapshot: Finance alone reads the frozen snapshot (DEC-P2-24)."""

    def read(self, order_id, caller="finance"):
        from django.test import RequestFactory
        from service.orders import pricing_snapshot
        request = RequestFactory().get(f"/internal/events/order-pricing/{order_id}")
        request.service_caller = caller
        response = pricing_snapshot(request, order_id)
        return response.status_code, json.loads(response.content)

    def test_finance_reads_the_frozen_snapshot_and_nobody_else_does(self):
        _, order = self.order(self.held((self.general, 2), (self.vip, 1)))
        status, body = self.read(order["id"])
        self.assertEqual(status, 200)
        self.assertEqual(set(body), {"id", "order_id", "event_id", "organizer_id", "payer_account_id",
                                     "reservation_id", "digest", "captured_at", "currency", "lines", "fee_policy_id",
                                     "refund_policy_id"})
        self.assertEqual((body["order_id"], body["payer_account_id"], body["digest"], body["fee_policy_id"]),
                         (order["id"], str(self.buyer), order["pricing_snapshot_hash"], FEE["id"]))
        self.assertEqual(sorted((line["unit_price"]["amount"], line["quantity"]) for line in body["lines"]),
                         [("10.00", 2), ("33.33", 1)])
        for caller in ("gateway", "advertising", None):
            with self.subTest(caller=caller):
                self.assertEqual(self.read(order["id"], caller)[0], 403)
        self.assertEqual(self.read(str(uuid4()))[0], 404)

    def test_finance_may_reach_only_the_snapshot_routes(self):
        from service.service_auth import CALLER_PATHS
        # Issue 319 adds the refund request read Finance makes before it accepts a refund.
        self.assertEqual(CALLER_PATHS["finance"], ("/internal/events/order-pricing/",
                                                   "/internal/events/refund-requests/"))
