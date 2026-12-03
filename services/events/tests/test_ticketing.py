"""E4 sandbox ticketing: ticket types, exact money, atomic holds, limits, expiry and fail-closed policy."""
from datetime import timedelta
from io import StringIO
from uuid import uuid4

from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone

from service.models import AuditEvent, Event, EventRevision, Organizer, Reservation, TicketType

from .support import POLICY, EventsTestCase

NIL = "00000000-0000-0000-0000-000000000000"


def later(hours):
    return (timezone.now() + timedelta(hours=hours)).isoformat()


class TicketingTestCase(EventsTestCase):
    def setUp(self):
        super().setUp()
        self.owner, organizer = self.register()
        self.org = organizer["id"]
        self.manager, _ = self.add_member(self.owner, self.org, "manager")
        Organizer.objects.filter(pk=self.org).update(state="verified", verification_state="approved")
        status, event = self.call("event_create", {"organizer_id": self.org, "title": "Harbour Jazz Night",
                                                   "starts_at": later(48), "ends_at": later(52),
                                                   "timezone": "Africa/Monrovia"}, actor=self.manager)
        self.assertEqual(status, 202, event)
        self.event = event["id"]
        self.buyer = uuid4()

    def publish(self):
        EventRevision.objects.filter(event_id=self.event).update(state="approved")
        Event.objects.filter(pk=self.event).update(state="approved")
        version = Event.objects.get(pk=self.event).version
        status, body = self.call("event_publish", {"organizer_id": self.org, "event_id": self.event,
                                                   "version": version}, actor=self.owner)
        self.assertEqual(status, 202, body)

    def ticket_type(self, name="General", amount="10.00", currency="USD", total=5, **extra):
        data = {"organizer_id": self.org, "event_id": self.event, "name": name, "quantity_total": total,
                "price": {"amount": amount, "currency": currency}, **extra}
        return self.call("ticket_type_create", data, actor=self.manager)

    def reserve(self, *lines, actor=None, verified=True):
        items = [{"ticket_type_id": ticket_type["id"], "quantity": quantity} for ticket_type, quantity in lines]
        return self.call("reservation_create", {"event_id": self.event, "items": items}, actor=actor or self.buyer,
                         verified=verified)

    def stock(self, ticket_type):
        row = TicketType.objects.get(pk=ticket_type["id"])
        return row.quantity_reserved, row.quantity_sold


class TicketTypeTests(TicketingTestCase):
    def test_team_creates_lists_and_updates_with_exact_money(self):
        status, general = self.ticket_type(amount="12.5")
        self.assertEqual((status, general["price"], general["availability_band"]),
                         (202, {"amount": "12.50", "currency": "USD"}, "available"))
        for amount in ("12.345", "-1", "1e3", "01", 12):
            with self.subTest(amount=amount):
                self.assertEqual(self.ticket_type(amount=amount)[0], 400)
        self.assertEqual(self.ticket_type(currency="EUR")[0], 400)
        status, page = self.call("ticket_type_list", {"organizer_id": self.org, "event_id": self.event},
                                 actor=self.owner)
        self.assertEqual([item["id"] for item in page["items"]], [general["id"]])
        data = {"organizer_id": self.org, "event_id": self.event, "ticket_type_id": general["id"], "version": 1,
                "name": "General admission", "quantity_total": 8, "price": {"amount": "15", "currency": "USD"}}
        status, updated = self.call("ticket_type_update", data, actor=self.owner)
        self.assertEqual((status, updated["name"], updated["price"]["amount"], updated["version"]),
                         (200, "General admission", "15.00", 2))
        self.assertEqual(self.call("ticket_type_update", data, actor=self.owner)[1]["code"], "stale_version")
        self.assertTrue(AuditEvent.objects.filter(kind="events.ticket_type_updated").exists())

    def test_sales_window_must_close_by_the_event_end(self):
        status, body = self.ticket_type(sales_start=later(10), sales_end=later(5))
        self.assertEqual((status, body["code"]), (409, "sales_window_invalid"))
        status, body = self.ticket_type(sales_end=later(60))
        self.assertEqual((status, body["code"]), (409, "sales_window_invalid"))
        status, future = self.ticket_type(sales_start=later(10))
        self.assertEqual((status, future["availability_band"]), (202, "not_open"))

    def test_policy_fails_closed_and_cancelled_events_take_no_tickets(self):
        with override_settings(EVENTS_POLICY={k: v for k, v in POLICY.items() if k != "ticket_currencies"}):
            self.assertEqual(self.ticket_type()[1]["code"], "policy_unavailable")
        with override_settings(EVENTS_POLICY={**POLICY, "ticket_currencies": [{"code": "usd", "exponent": 2}]}):
            self.assertEqual(self.ticket_type()[1]["code"], "policy_unavailable")
        Event.objects.filter(pk=self.event).update(state="cancelled")
        self.assertEqual(self.ticket_type()[1]["code"], "state_conflict")

    def test_pause_keeps_holds_and_stops_new_ones(self):
        self.publish()
        _, general = self.ticket_type()
        self.assertEqual(self.reserve((general, 2))[0], 202)
        status, paused = self.call("ticket_type_pause", {"organizer_id": self.org, "event_id": self.event,
                                                         "ticket_type_id": general["id"], "version": 1},
                                   actor=self.manager)
        self.assertEqual((status, paused["state"], paused["availability_band"]), (202, "paused", "paused"))
        self.assertEqual(self.stock(general), (2, 0))
        self.assertEqual(self.reserve((general, 1), actor=uuid4())[1]["code"], "ticket_type_unavailable")

    def test_held_inventory_locks_the_price_and_the_floor(self):
        self.publish()
        _, general = self.ticket_type()
        self.reserve((general, 3))
        data = {"organizer_id": self.org, "event_id": self.event, "ticket_type_id": general["id"], "version": 1,
                "name": "General", "quantity_total": 5, "price": {"amount": "11.00", "currency": "USD"}}
        self.assertEqual(self.call("ticket_type_update", data, actor=self.owner)[1]["code"], "price_locked")
        data.update(price={"amount": "10.00", "currency": "USD"}, quantity_total=2)
        self.assertEqual(self.call("ticket_type_update", data, actor=self.owner)[1]["code"],
                         "quantity_below_committed")
        data.update(quantity_total=3)
        self.assertEqual(self.call("ticket_type_update", data, actor=self.owner)[0], 200)


class PublicAvailabilityTests(TicketingTestCase):
    def anonymous_list(self):
        body = {"actor_id": NIL, "role": "anonymous", "mfa_verified": False, "email_verified": False,
                "idempotency_key": None, "origin": None, "data": {"event_id": self.event}, "step_up": None}
        return self.call("public_ticket_type_list", envelope=body)

    def test_bands_only_for_listed_events(self):
        _, general = self.ticket_type(total=2)
        self.assertEqual(self.anonymous_list()[0], 404)
        self.publish()
        status, page = self.anonymous_list()
        self.assertEqual((status, page["items"][0]["availability_band"]), (200, "available"))
        self.assertNotIn("quantity_total", page["items"][0])
        self.reserve((general, 2))
        self.assertEqual(self.anonymous_list()[1]["items"][0]["availability_band"], "sold_out")


class ReservationTests(TicketingTestCase):
    def setUp(self):
        super().setUp()
        self.publish()
        _, self.general = self.ticket_type(total=4)
        _, self.vip = self.ticket_type(name="VIP", amount="25.00", total=2)

    def test_hold_snapshot_total_and_release(self):
        status, hold = self.reserve((self.general, 2), (self.vip, 1))
        self.assertEqual((status, hold["state"], hold["total"]), (202, "active", {"amount": "45.00",
                                                                                  "currency": "USD"}))
        self.assertRegex(hold["pricing_snapshot_hash"], "^[0-9a-f]{64}$")
        self.assertEqual((self.stock(self.general), self.stock(self.vip)), ((2, 0), (1, 0)))
        self.assertEqual(self.call("reservation_get", {"reservation_id": hold["id"]}, actor=uuid4())[0], 404)
        self.assertEqual(self.call("reservation_get", {"reservation_id": hold["id"]}, actor=self.buyer)[1], hold)
        self.assertEqual(self.call("reservation_release", {"reservation_id": hold["id"]}, actor=self.buyer)[0], 204)
        self.assertEqual((self.stock(self.general), self.stock(self.vip)), ((0, 0), (0, 0)))
        status, body = self.call("reservation_release", {"reservation_id": hold["id"]}, actor=self.buyer)
        self.assertEqual((status, body["code"]), (409, "state_conflict"))
        self.assertTrue(AuditEvent.objects.filter(kind="events.reservation_released").exists())

    def test_never_oversold_and_limits_from_policy(self):
        self.assertEqual(self.reserve((self.vip, 3))[1]["code"], "sold_out")
        self.assertEqual(self.reserve((self.general, 4), (self.vip, 2), actor=uuid4())[0], 202)  # exactly 6
        self.assertEqual(self.reserve((self.general, 1), actor=uuid4())[1]["code"], "sold_out")
        with override_settings(EVENTS_POLICY={**POLICY, "max_tickets_per_order": 2}):
            self.assertEqual(self.reserve((self.general, 3))[1]["code"], "order_limit")
        for name in ("reservation_hold_minutes", "max_tickets_per_order", "max_tickets_per_account_per_event"):
            with self.subTest(missing=name), override_settings(EVENTS_POLICY={k: v for k, v in POLICY.items()
                                                                              if k != name}):
                self.assertEqual(self.reserve((self.general, 1))[1]["code"], "policy_unavailable")

    def test_per_account_limit_counts_active_holds(self):
        with override_settings(EVENTS_POLICY={**POLICY, "max_tickets_per_account_per_event": 3}):
            self.assertEqual(self.reserve((self.general, 2))[0], 202)
            self.assertEqual(self.reserve((self.general, 2))[1]["code"], "account_limit")
            self.assertEqual(self.reserve((self.general, 1))[0], 202)

    def test_requests_are_checked(self):
        self.assertEqual(self.reserve((self.general, 1), verified=False)[0], 403)
        self.assertEqual(self.reserve((self.general, 1), (self.general, 1))[0], 400)
        self.assertEqual(self.reserve(({"id": str(uuid4())}, 1))[0], 404)
        _, other = self.call("event_create", {"organizer_id": self.org, "title": "Other", "starts_at": later(30),
                                              "ends_at": later(31), "timezone": "Africa/Monrovia"},
                             actor=self.manager)
        self.event, foreign = other["id"], self.general
        self.assertEqual(self.reserve((foreign, 1))[0], 404)  # not listed, and the type is not this event's

    def test_one_currency_per_reservation(self):
        _, local = self.ticket_type(name="Local", amount="1500", currency="LRD")
        self.assertEqual(self.reserve((self.general, 1), (local, 1))[1]["code"], "currency_mismatch")

    def test_expiry_is_lazy_swept_and_never_revives(self):
        _, hold = self.reserve((self.general, 2))
        Reservation.objects.filter(pk=hold["id"]).update(expires_at=timezone.now() - timedelta(seconds=1))
        status, body = self.call("reservation_get", {"reservation_id": hold["id"]}, actor=self.buyer)
        self.assertEqual((status, body["state"]), (200, "expired"))
        self.assertEqual(self.stock(self.general), (0, 0))
        status, body = self.call("reservation_release", {"reservation_id": hold["id"]}, actor=self.buyer)
        self.assertEqual(body["code"], "state_conflict")
        _, second = self.reserve((self.general, 4), actor=uuid4())
        Reservation.objects.filter(pk=second["id"]).update(expires_at=timezone.now() - timedelta(seconds=1))
        out = StringIO()
        call_command("expire_reservations", stdout=out)
        self.assertEqual((out.getvalue().strip(), self.stock(self.general)), ("Expired reservations: 1", (0, 0)))

    def test_a_late_release_records_the_expiry(self):
        _, hold = self.reserve((self.general, 1))
        Reservation.objects.filter(pk=hold["id"]).update(expires_at=timezone.now() - timedelta(seconds=1))
        status, body = self.call("reservation_release", {"reservation_id": hold["id"]}, actor=self.buyer)
        self.assertEqual((status, body["code"]), (409, "reservation_expired"))
        self.assertEqual((Reservation.objects.get(pk=hold["id"]).state, self.stock(self.general)), ("expired", (0, 0)))

    def test_unpublished_events_take_no_holds(self):
        version = Event.objects.get(pk=self.event).version
        self.call("event_unpublish", {"organizer_id": self.org, "event_id": self.event, "version": version},
                  actor=self.owner)
        self.assertEqual(self.reserve((self.general, 1))[0], 404)
