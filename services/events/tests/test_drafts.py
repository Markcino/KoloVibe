"""E2a venues and event drafts: team-only, policy fail closed, versioned edits, revisions (DR-EV-14, 15, 16)."""
from datetime import timedelta
from uuid import uuid4

from django.test import override_settings
from django.utils import timezone

from service.models import AuditEvent, Event, EventRevision, Organizer

from .support import POLICY, EventsTestCase


def later(hours):
    return (timezone.now() + timedelta(hours=hours)).isoformat()


class DraftTestCase(EventsTestCase):
    def setUp(self):
        super().setUp()
        self.owner, organizer = self.register()
        self.org = organizer["id"]
        self.manager, _ = self.add_member(self.owner, self.org, "manager")

    def venue(self, **extra):
        data = {"organizer_id": self.org, "name": "Centennial Pavilion", "address": "Ashmun Street",
                "county": "montserrado", **extra}
        status, body = self.call("venue_create", data, actor=self.manager)
        self.assertEqual(status, 202, body)
        return body

    def event(self, **extra):
        data = {"organizer_id": self.org, "title": "Harbour Jazz Night", "starts_at": later(48),
                "ends_at": later(52), "timezone": "Africa/Monrovia", **extra}
        return self.call("event_create", data, actor=self.manager)


class VenueTests(DraftTestCase):
    def test_team_creates_lists_and_updates_venues(self):
        venue = self.venue(city="Monrovia")
        self.assertEqual((venue["county"], venue["version"], venue["organizer_id"]), ("montserrado", 1, self.org))
        self.assertNotIn("city", venue)
        status, page = self.call("venue_list", {"organizer_id": self.org}, actor=self.owner)
        self.assertEqual((status, [v["id"] for v in page["items"]]), (200, [venue["id"]]))
        data = {"organizer_id": self.org, "venue_id": venue["id"], "name": "EJS Ministadium", "address": "Paynesville",
                "county": "montserrado", "version": 1}
        status, updated = self.call("venue_update", data, actor=self.owner)
        self.assertEqual((status, updated["name"], updated["version"]), (200, "EJS Ministadium", 2))
        status, body = self.call("venue_update", data, actor=self.owner)
        self.assertEqual((status, body["code"]), (409, "stale_version"))
        self.assertTrue(AuditEvent.objects.filter(kind="events.venue_updated").exists())

    def test_counties_come_from_policy_and_fail_closed(self):
        status, _ = self.call("venue_create", {"organizer_id": self.org, "name": "X", "address": "Y",
                                               "county": "atlantis"}, actor=self.manager)
        self.assertEqual(status, 400)
        with override_settings(EVENTS_POLICY={k: v for k, v in POLICY.items() if k != "counties"}):
            status, body = self.call("venue_create", {"organizer_id": self.org, "name": "X", "address": "Y",
                                                      "county": "bong"}, actor=self.manager)
            self.assertEqual((status, body["code"]), (503, "policy_unavailable"))

    def test_another_organizers_venue_is_invisible(self):
        venue = self.venue()
        other_owner, other = self.register(name="Gbarnga Sounds")
        data = {"organizer_id": other["id"], "venue_id": venue["id"], "name": "X", "address": "Y",
                "county": "bong"}
        self.assertEqual(self.call("venue_update", data, actor=other_owner)[0], 404)
        status, _ = self.call("event_create", {"organizer_id": other["id"], "title": "T", "starts_at": later(48),
                                               "ends_at": later(50), "timezone": "Africa/Monrovia",
                                               "venue_id": venue["id"]}, actor=other_owner)
        self.assertEqual(status, 404)


class EventDraftTests(DraftTestCase):
    def test_create_get_list_and_the_first_revision(self):
        venue = self.venue()
        status, event = self.event(venue_id=venue["id"], description="Live jazz by the harbour.")
        self.assertEqual((status, event["state"], event["review_state"]), (202, "draft", "draft"))
        self.assertEqual(event["venue"], {"name": "Centennial Pavilion", "address": "Ashmun Street",
                                          "county": "montserrado"})
        status, fetched = self.call("event_get", {"organizer_id": self.org, "event_id": event["id"]}, actor=self.owner)
        self.assertEqual((status, fetched), (200, event))
        status, page = self.call("event_list", {"organizer_id": self.org}, actor=self.owner)
        self.assertEqual([e["id"] for e in page["items"]], [event["id"]])
        status, revisions = self.call("revision_list", {"organizer_id": self.org, "event_id": event["id"]},
                                      actor=self.owner)
        revision = revisions["items"][0]
        self.assertEqual((revision["revision"], revision["state"], revision["submitted_by"], revision["claimed_by"]),
                         (1, "draft", str(self.manager), None))
        self.assertEqual(revision["candidate"]["venue_id"], venue["id"])
        status, one = self.call("revision_get", {"organizer_id": self.org, "event_id": event["id"],
                                                 "revision_id": revision["id"]}, actor=self.owner)
        self.assertEqual((status, one), (200, revision))

    def test_draft_edits_need_the_current_version(self):
        _, event = self.event()
        data = {"organizer_id": self.org, "event_id": event["id"], "title": "Harbour Jazz Night II",
                "starts_at": later(72), "ends_at": later(75), "timezone": "Africa/Monrovia", "version": 1}
        status, updated = self.call("event_update", data, actor=self.owner)
        self.assertEqual((status, updated["title"], updated["version"]), (200, "Harbour Jazz Night II", 2))
        self.assertEqual(EventRevision.objects.get().version, 2)
        status, body = self.call("event_update", data, actor=self.owner)
        self.assertEqual((status, body["code"]), (409, "stale_version"))
        Event.objects.filter(pk=event["id"]).update(state="published")
        status, body = self.call("event_update", {**data, "version": 2}, actor=self.owner)
        self.assertEqual((status, body["code"]), (409, "state_conflict"))

    def test_time_rules_and_policy(self):
        same = later(5)
        cases = [{"starts_at": later(-1), "ends_at": later(2)}, {"starts_at": same, "ends_at": same},
                 {"starts_at": later(5), "ends_at": later(4)}, {"starts_at": later(5), "ends_at": later(80)}]
        for times in cases:
            with self.subTest(times=times):
                status, body = self.event(**times)
                self.assertEqual((status, body["code"]), (409, "event_time_invalid"))
        status, _ = self.event(timezone="Europe/London")
        self.assertEqual(status, 400)
        self.assertEqual(self.event(starts_at="2027-01-01T10:00:00")[0], 400)  # no offset
        for name in ("event_timezones", "max_event_length_hours"):
            with self.subTest(missing=name), override_settings(EVENTS_POLICY={k: v for k, v in POLICY.items()
                                                                              if k != name}):
                status, body = self.event()
                self.assertEqual((status, body["code"]), (503, "policy_unavailable"))
        with override_settings(EVENTS_POLICY={**POLICY, "event_timezones": ["Not/AZone"]}):
            self.assertEqual(self.event()[1]["code"], "policy_unavailable")

    def test_unsupported_fields_are_refused_not_ignored(self):
        for field in ("category_id", "image_asset_id"):
            status, body = self.event(**{field: str(uuid4())})
            self.assertEqual((status, body["code"]), (400, "field_not_supported"), field)
        self.assertEqual(self.event(state="published")[0], 400)
        self.assertEqual(Event.objects.count(), 0)

    def test_checkin_staff_strangers_and_closed_organizers(self):
        checkin, _ = self.add_member(self.owner, self.org, "checkin")
        _, event = self.event()
        for account in (checkin, uuid4()):
            self.assertEqual(self.call("event_get", {"organizer_id": self.org, "event_id": event["id"]},
                                       actor=account)[0], 404)
        Organizer.objects.filter(pk=self.org).update(state="suspended")
        status, body = self.event()
        self.assertEqual((status, body["code"]), (409, "organizer_suspended"))
