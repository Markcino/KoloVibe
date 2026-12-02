"""E2c event cancellation, suspension and restoration: step-up fails closed, versions, reasons, separation of duties."""
from datetime import timedelta
from uuid import uuid4

from django.test import override_settings
from django.utils import timezone

from service.models import AuditEvent, Event, EventEnforcement, EventRevision, Organizer

from .support import POLICY, EventsTestCase, proof

PURPOSE = {"event_cancel": "p2_post_organizers_id_events_event_cancel",
           "event_suspend": "p2_post_admin_events_id_suspend", "event_restore": "p2_post_admin_events_id_restore",
           "event_staff_cancel": "p2_post_admin_events_id_cancel"}


def later(hours):
    return (timezone.now() + timedelta(hours=hours)).isoformat()


class EnforcementTestCase(EventsTestCase):
    def setUp(self):
        super().setUp()
        self.owner, organizer = self.register()
        self.org = organizer["id"]
        self.manager, _ = self.add_member(self.owner, self.org, "manager")
        status, event = self.call("event_create", {"organizer_id": self.org, "title": "Harbour Jazz Night",
                                                   "starts_at": later(48), "ends_at": later(52),
                                                   "timezone": "Africa/Monrovia"}, actor=self.manager)
        self.assertEqual(status, 202, event)
        self.event = event["id"]
        self.moderator, self.admin = uuid4(), uuid4()

    def set_state(self, state):
        Event.objects.filter(pk=self.event).update(state=state)

    def version(self):
        return Event.objects.get(pk=self.event).version

    def cancel(self, actor=None, reason="venue_unavailable", attest=True, **extra):
        data = {"organizer_id": self.org, "event_id": self.event, "version": self.version(), "reason_code": reason,
                **extra}
        step_up = proof(PURPOSE["event_cancel"], self.event, data) if attest else None
        return self.call("event_cancel", data, actor=actor or self.owner, step_up=step_up)

    def staff(self, operation, actor=None, reason="policy_breach", attest=True, **extra):
        data = {"event_id": self.event, "version": self.version(), "reason_code": reason, **extra}
        step_up = proof(PURPOSE[operation], self.event, data) if attest else None
        return self.call(operation, data, actor=actor or self.moderator, role="moderator", mfa=True,
                         step_up=step_up)


class TeamCancellationTests(EnforcementTestCase):
    def test_owner_cancels_with_step_up_and_a_policy_reason(self):
        status, body = self.cancel(attest=False)
        self.assertEqual((status, body["code"]), (403, "step_up_required"))
        status, body = self.cancel()
        self.assertEqual((status, body["state"]), (202, "cancelled"))
        record = EventEnforcement.objects.get()
        self.assertEqual((record.action, record.side, record.from_state, record.reason_code),
                         ("cancel", "team", "draft", "venue_unavailable"))
        self.assertTrue(AuditEvent.objects.filter(kind="events.event_cancelled").exists())
        status, body = self.cancel()
        self.assertEqual((status, body["code"]), (409, "state_conflict"))

    def test_a_proof_for_another_command_does_not_authorize_this_one(self):
        data = {"organizer_id": self.org, "event_id": self.event, "version": self.version(),
                "reason_code": "venue_unavailable"}
        wrong = proof(PURPOSE["event_cancel"], self.event, {**data, "reason_code": "organizer_decision"})
        status, body = self.call("event_cancel", data, actor=self.owner, step_up=wrong)
        self.assertEqual((status, body["code"]), (403, "step_up_required"))

    def test_managers_reasons_versions_and_review_state(self):
        self.assertEqual(self.cancel(actor=self.manager)[0], 404)
        self.assertEqual(self.cancel(reason="made_up")[0], 400)
        status, body = self.cancel(version=self.version() + 1)
        self.assertEqual((status, body["code"]), (409, "stale_version"))
        self.set_state("in_review")
        status, body = self.cancel()
        self.assertEqual((status, body["code"]), (409, "state_conflict"))
        self.set_state("suspended")
        self.assertEqual(self.cancel()[1]["code"], "state_conflict")
        with override_settings(EVENTS_POLICY={k: v for k, v in POLICY.items()
                                              if k != "event_cancellation_reason_codes"}):
            self.assertEqual(self.cancel()[1]["code"], "policy_unavailable")
        self.assertFalse(EventEnforcement.objects.exists())


class StaffEnforcementTests(EnforcementTestCase):
    def publish(self):
        Organizer.objects.filter(pk=self.org).update(state="verified", verification_state="approved")
        EventRevision.objects.filter(event_id=self.event).update(state="approved")
        self.set_state("published")

    def test_every_staff_action_fails_closed_without_step_up(self):
        self.publish()
        for operation in ("event_suspend", "event_restore", "event_staff_cancel"):
            status, body = self.staff(operation, attest=False)
            self.assertEqual((status, body["code"]), (403, "step_up_required"), operation)
        self.assertEqual(Event.objects.get(pk=self.event).state, "published")

    def test_suspend_then_restore_by_another_person_returns_it_to_published(self):
        self.publish()
        status, body = self.staff("event_suspend")
        self.assertEqual((status, body["state"]), (202, "suspended"))
        status, body = self.staff("event_restore")
        self.assertEqual((status, body["code"]), (409, "separation_of_duties"))
        status, body = self.staff("event_restore", actor=self.admin, reason="appeal_upheld")
        self.assertEqual((status, body["state"]), (202, "published"))
        self.assertEqual(list(EventEnforcement.objects.order_by("created_at").values_list("action", "side")),
                         [("suspend", "staff"), ("restore", "staff")])

    def test_restore_goes_to_approved_when_publication_no_longer_holds(self):
        self.publish()
        self.staff("event_suspend")
        Organizer.objects.filter(pk=self.org).update(state="restricted")
        status, body = self.staff("event_restore", actor=self.admin)
        self.assertEqual((status, body["state"]), (202, "approved"))

    def test_staff_cancel_removes_an_open_revision_from_review(self):
        self.set_state("in_review")
        EventRevision.objects.filter(event_id=self.event).update(state="claimed", claimed_by_account_id=self.admin)
        status, body = self.staff("event_staff_cancel")
        self.assertEqual((status, body["state"]), (202, "cancelled"))
        revision = EventRevision.objects.get(event_id=self.event)
        self.assertEqual((revision.state, revision.claimed_by_account_id), ("superseded", None))
        self.assertEqual(self.staff("event_staff_cancel")[1]["code"], "state_conflict")
        self.assertTrue(AuditEvent.objects.filter(kind="events.event_cancelled_by_staff").exists())

    def test_staff_who_belonged_to_the_organizer_and_unknown_events(self):
        self.publish()
        status, body = self.staff("event_suspend", actor=self.manager)
        self.assertEqual((status, body["code"]), (409, "reviewer_conflict"))
        self.assertEqual(self.staff("event_suspend", reason="made_up")[0], 400)
        self.set_state("draft")
        self.assertEqual(self.staff("event_suspend")[1]["code"], "state_conflict")
        self.event = str(uuid4())
        status, _ = self.call("event_suspend", {"event_id": self.event, "version": 1, "reason_code": "policy_breach"},
                              actor=self.moderator, role="moderator", mfa=True,
                              step_up=proof(PURPOSE["event_suspend"], self.event,
                                            {"event_id": self.event, "version": 1, "reason_code": "policy_breach"}))
        self.assertEqual(status, 404)
