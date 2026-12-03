"""E3a public discovery: the projection follows publication, organizer standing hides events, policy fails closed."""
from datetime import timedelta
from uuid import uuid4

from django.test import override_settings
from django.utils import timezone

from service.models import Event, EventListing, EventRevision, Organizer, Venue

from .support import POLICY, EventsTestCase

NIL = "00000000-0000-0000-0000-000000000000"
CATEGORIES = [{"key": "music", "label": "Music"}, {"key": "sport", "label": "Sport"},
              {"key": "faith", "label": "Faith and community"}]
DISCOVERY = {**POLICY, "event_categories": CATEGORIES, "max_discovery_window_days": 90}


def later(hours):
    return (timezone.now() + timedelta(hours=hours)).isoformat()


@override_settings(EVENTS_POLICY=DISCOVERY)
class DiscoveryTestCase(EventsTestCase):
    def setUp(self):
        super().setUp()
        self.owner, organizer = self.register()
        self.org = organizer["id"]
        Organizer.objects.filter(pk=self.org).update(state="verified", verification_state="approved")

    def anonymous(self, operation, data=None, origin="203.0.113.9"):
        body = {"actor_id": NIL, "role": "anonymous", "mfa_verified": False, "email_verified": False,
                "idempotency_key": None, "origin": origin, "data": data or {}, "step_up": None}
        return self.call(operation, envelope=body)

    def published(self, title="Harbour Jazz Night", hours=48, venue=None):
        """Create an event, approve its revision directly and publish it through the team operation."""
        data = {"organizer_id": self.org, "title": title, "starts_at": later(hours), "ends_at": later(hours + 3),
                "timezone": "Africa/Monrovia", "description": "Live music by the harbour."}
        if venue:
            data["venue_id"] = venue
        status, event = self.call("event_create", data, actor=self.owner)
        self.assertEqual(status, 202, event)
        EventRevision.objects.filter(event_id=event["id"]).update(state="approved")
        Event.objects.filter(pk=event["id"]).update(state="approved")
        status, event = self.call("event_publish", {"organizer_id": self.org, "event_id": event["id"],
                                                    "version": event["version"]}, actor=self.owner)
        self.assertEqual((status, event["state"]), (202, "published"))
        return event


class ProjectionTests(DiscoveryTestCase):
    def test_anyone_reads_published_events_without_private_fields(self):
        _, venue = self.call("venue_create", {"organizer_id": self.org, "name": "Centennial Pavilion",
                                                   "address": "Ashmun Street", "county": "montserrado"},
                                  actor=self.owner)
        event = self.published(venue=venue["id"])
        status, page = self.anonymous("public_event_list")
        self.assertEqual((status, [item["id"] for item in page["items"]], page["next_cursor"]),
                         (200, [event["id"]], None))
        item = page["items"][0]
        self.assertEqual(set(item), {"id", "state", "version", "title", "description", "starts_at", "ends_at",
                                     "timezone", "venue"})
        self.assertEqual(item["venue"]["county"], "montserrado")
        status, one = self.call("public_event_get", {"event_id": event["id"]}, role="viewer")
        self.assertEqual((status, one), (200, item))

    def test_drafts_and_unpublished_events_are_never_public(self):
        _, draft = self.call("event_create", {"organizer_id": self.org, "title": "Draft", "starts_at": later(5),
                                              "ends_at": later(6), "timezone": "Africa/Monrovia"},
                             actor=self.owner)
        self.assertEqual(self.anonymous("public_event_get", {"event_id": draft["id"]})[0], 404)
        event = self.published()
        status, _ = self.call("event_unpublish", {"organizer_id": self.org, "event_id": event["id"],
                                                  "version": event["version"]}, actor=self.owner)
        self.assertEqual(status, 202)
        self.assertFalse(EventListing.objects.exists())
        self.assertEqual(self.anonymous("public_event_get", {"event_id": event["id"]})[0], 404)

    def test_organizer_standing_hides_events_at_once(self):
        event = self.published()
        for state in ("restricted", "suspended", "closed"):
            with self.subTest(state=state):
                Organizer.objects.filter(pk=self.org).update(state=state)
                self.assertEqual(self.anonymous("public_event_get", {"event_id": event["id"]})[0], 404)
                self.assertEqual(self.anonymous("public_event_list")[1]["items"], [])

    def test_a_venue_edit_does_not_reach_the_public_until_republished(self):
        _, venue = self.call("venue_create", {"organizer_id": self.org, "name": "Centennial Pavilion",
                                              "address": "Ashmun Street", "county": "montserrado"}, actor=self.owner)
        event = self.published(venue=venue["id"])
        Venue.objects.filter(pk=venue["id"]).update(name="Somewhere Else")
        self.assertEqual(self.anonymous("public_event_get", {"event_id": event["id"]})[1]["venue"]["name"],
                         "Centennial Pavilion")


class SearchTests(DiscoveryTestCase):
    def test_soonest_first_with_signed_cursors_bound_to_the_filters(self):
        ids = [self.published(title=f"Night {n}", hours=24 * n)["id"] for n in (3, 1, 2)]
        _, first = self.anonymous("public_event_list", {"limit": "2"})
        self.assertEqual([item["id"] for item in first["items"]], [ids[1], ids[2]])
        _, second = self.anonymous("public_event_list", {"limit": "2", "cursor": first["next_cursor"]})
        self.assertEqual(([item["id"] for item in second["items"]], second["next_cursor"]), ([ids[0]], None))
        self.assertEqual(self.anonymous("public_event_list", {"q": "Night", "cursor": first["next_cursor"]})[0], 400)
        forged = first["next_cursor"][:-1] + ("0" if first["next_cursor"][-1] != "0" else "1")
        self.assertEqual(self.anonymous("public_event_list", {"cursor": forged})[0], 400)

    def test_filters_and_the_policy_window(self):
        self.published(title="Gospel Evening", hours=24)
        self.published(title="Football Final", hours=24 * 40)
        page = self.anonymous("public_event_list", {"q": "gospel"})[1]
        self.assertEqual([item["title"] for item in page["items"]], ["Gospel Evening"])
        page = self.anonymous("public_event_list", {"to": later(24 * 2)})[1]
        self.assertEqual([item["title"] for item in page["items"]], ["Gospel Evening"])
        self.assertEqual(self.anonymous("public_event_list", {"county": "montserrado"})[1]["items"], [])
        status, body = self.anonymous("public_event_list", {"from": later(1), "to": later(24 * 120)})
        self.assertEqual((status, body["code"]), (400, "date_range_invalid"))
        status, body = self.anonymous("public_event_list", {"category": "music"})
        self.assertEqual((status, body["code"]), (400, "field_not_supported"))
        self.assertEqual(self.anonymous("public_event_list", {"sort": "price"})[0], 400)
        with override_settings(EVENTS_POLICY=POLICY):
            self.assertEqual(self.anonymous("public_event_list")[1]["code"], "policy_unavailable")

    def test_ended_events_drop_out(self):
        event = self.published()
        EventListing.objects.filter(event_id=event["id"]).update(starts_at=timezone.now() - timedelta(hours=5),
                                                                  ends_at=timezone.now() - timedelta(hours=1))
        self.assertEqual(self.anonymous("public_event_list")[1]["items"], [])


class CategoryAndAccessTests(DiscoveryTestCase):
    def test_categories_come_from_policy_and_page_by_signed_cursor(self):
        status, first = self.anonymous("event_category_list", {"limit": "2"})
        self.assertEqual((status, first["items"]), (200, CATEGORIES[:2]))
        status, rest = self.anonymous("event_category_list", {"cursor": first["next_cursor"]})
        self.assertEqual((rest["items"], rest["next_cursor"]), (CATEGORIES[2:], None))
        for broken in ([], [{"key": "Music", "label": "x"}], [{"key": "a", "label": "x"}, {"key": "a", "label": "y"}]):
            with self.subTest(categories=broken), override_settings(EVENTS_POLICY={**DISCOVERY,
                                                                                   "event_categories": broken}):
                self.assertEqual(self.anonymous("event_category_list")[1]["code"], "policy_unavailable")

    def test_anonymous_callers_reach_only_public_reads(self):
        for operation in ("organizer_list_mine", "event_list", "venue_list"):
            self.assertEqual(self.anonymous(operation, {"organizer_id": self.org})[0], 403, operation)

    def test_anonymous_reads_are_throttled_per_client_address(self):
        from service.limits import BUDGETS
        saved, BUDGETS["public_read"] = BUDGETS["public_read"], (2, timedelta(hours=1))
        try:
            self.assertEqual([self.anonymous("event_category_list")[0] for _ in range(3)], [200, 200, 429])
            self.assertEqual(self.anonymous("event_category_list", origin="198.51.100.7")[0], 200)
        finally:
            BUDGETS["public_read"] = saved

    def test_unknown_events_are_404(self):
        self.assertEqual(self.anonymous("public_event_get", {"event_id": str(uuid4())})[0], 404)


class EnforcementProjectionTests(DiscoveryTestCase):
    def test_suspension_removes_the_listing_and_restoration_rewrites_it(self):
        from .support import proof
        event = self.published()

        def staff(operation, purpose, actor):
            data = {"event_id": event["id"], "version": Event.objects.get(pk=event["id"]).version,
                    "reason_code": "policy_breach"}
            return self.call(operation, data, actor=actor, role="moderator", mfa=True,
                             step_up=proof(purpose, event["id"], data))

        self.assertEqual(staff("event_suspend", "p2_post_admin_events_id_suspend", uuid4())[0], 202)
        self.assertFalse(EventListing.objects.exists())
        self.assertEqual(staff("event_restore", "p2_post_admin_events_id_restore", uuid4())[1]["state"], "published")
        self.assertEqual(self.anonymous("public_event_get", {"event_id": event["id"]})[0], 200)
        self.assertEqual(staff("event_staff_cancel", "p2_post_admin_events_id_cancel", uuid4())[0], 202)
        self.assertFalse(EventListing.objects.exists())
