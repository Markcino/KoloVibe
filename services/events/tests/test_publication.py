"""E2b publication review, publish and unpublish (DR-EV-14 fail closed; reviewer independence; versioned commands)."""
from datetime import timedelta
from uuid import uuid4

from django.test import override_settings
from django.utils import timezone
from service.models import (
    AuditEvent,
    EventReviewDecision,
    EventRevision,
    EventsGrant,
    Organizer,
)

from .support import POLICY, EventsTestCase


def later(hours):
    return (timezone.now() + timedelta(hours=hours)).isoformat()


class PublicationTestCase(EventsTestCase):
    def setUp(self):
        super().setUp()
        self.owner, organizer = self.register()
        self.org = organizer["id"]
        self.manager, _ = self.add_member(self.owner, self.org, "manager")
        self.reviewer = uuid4()
        self.grant(self.reviewer)
        status, self.event = self.call("event_create", self.write(), actor=self.manager)
        self.assertEqual(status, 202, self.event)

    def write(self, **extra):
        return {"organizer_id": self.org, "title": "Harbour Jazz Night", "starts_at": later(48),
                "ends_at": later(52), "timezone": "Africa/Monrovia", **extra}

    def grant(self, account, scope=None):
        EventsGrant.objects.create(account_id=account, grant="event_review", scope_id=scope,
                                   reason_code="reviewer_rota", requested_by_account_id=uuid4(),
                                   approved_by_account_id=uuid4())

    def team(self, operation, event=None, actor=None, **extra):
        event = event or self.event
        data = {"organizer_id": self.org, "event_id": event["id"], "version": event["version"], **extra}
        return self.call(operation, data, actor=actor or self.manager)

    def staff(self, operation, data, actor=None, **kwargs):
        return self.call(operation, data, actor=actor or self.reviewer, role="moderator", mfa=True, **kwargs)

    def submitted(self):
        status, self.event = self.team("event_submit")
        self.assertEqual(status, 202, self.event)
        return self.staff("event_review_case", {"revision_id": self.event["revision_id"]})[1]

    def claimed(self, actor=None):
        revision = self.submitted()
        status, body = self.staff("event_review_claim", {"revision_id": revision["id"],
                                                         "version": revision["version"]}, actor)
        self.assertEqual(status, 202, body)
        return body

    def decide(self, revision, outcome, actor=None, **extra):
        data = {"revision_id": revision["id"], "outcome": outcome, "reason_code": "content_acceptable",
                "policy_version": "evt_review_v1", "version": revision["version"], **extra}
        return self.staff("event_review_decide", data, actor)

    def reload(self):
        _, self.event = self.call("event_get", {"organizer_id": self.org, "event_id": self.event["id"]},
                                       actor=self.owner)
        return self.event

    def verify_organizer(self):
        Organizer.objects.filter(pk=self.org).update(state="verified", verification_state="approved")


class ReviewFlowTests(PublicationTestCase):
    def test_submit_claim_approve_publish_and_unpublish(self):
        revision = self.claimed()
        self.assertEqual((revision["state"], revision["claimed_by"]), ("claimed", str(self.reviewer)))
        status, decided = self.decide(revision, "approve")
        self.assertEqual((status, decided["state"]), (202, "approved"))
        self.assertEqual(EventReviewDecision.objects.get().policy_version, "evt_review_v1")
        self.reload()
        self.assertEqual((self.event["state"], self.event["review_state"]), ("approved", "approved"))
        status, body = self.team("event_publish")
        self.assertEqual((status, body["code"]), (409, "organizer_not_verified"))
        self.verify_organizer()
        status, self.event = self.team("event_publish")
        self.assertEqual((status, self.event["state"]), (202, "published"))
        status, self.event = self.team("event_unpublish", actor=self.owner)
        self.assertEqual((status, self.event["state"]), (202, "approved"))
        kinds = set(AuditEvent.objects.values_list("kind", flat=True))
        self.assertTrue({"events.event_submitted", "events.event_review_claimed", "events.event_review_decided",
                         "events.event_published", "events.event_unpublished"} <= kinds)

    def test_the_team_never_learns_who_holds_the_claim(self):
        self.claimed()
        status, page = self.call("revision_list", {"organizer_id": self.org, "event_id": self.event["id"]},
                                 actor=self.owner)
        self.assertEqual((status, page["items"][0]["state"], page["items"][0]["claimed_by"]), (200, "claimed", None))

    def test_changes_requested_then_a_new_revision_is_edited_and_submitted(self):
        self.decide(self.claimed(), "changes_requested")
        first = EventRevision.objects.get()
        self.reload()
        self.assertEqual(self.event["state"], "changes_requested")
        status, self.event = self.call("event_update", {**self.write(title="Harbour Jazz Night (late show)"),
                                                        "event_id": self.event["id"],
                                                        "version": self.event["version"]}, actor=self.manager)
        self.assertEqual((status, self.event["review_state"]), (200, "draft"))
        self.assertNotEqual(self.event["revision_id"], str(first.id))
        first.refresh_from_db()
        self.assertEqual((first.state, first.candidate["title"]), ("changes_requested", "Harbour Jazz Night"))
        self.assertEqual(self.submitted()["revision"], 2)

    def test_rejection_returns_the_event_to_draft_and_keeps_the_decided_revision(self):
        self.decide(self.claimed(), "reject")
        self.assertEqual((self.reload()["state"], self.event["review_state"]), ("draft", "rejected"))
        status, body = self.team("event_submit")
        self.assertEqual((status, body["code"]), (409, "state_conflict"))

    def test_withdraw_before_a_decision(self):
        revision = self.claimed()
        status, self.event = self.team("event_withdraw", event=self.reload())
        self.assertEqual((status, self.event["state"], self.event["review_state"]), (202, "draft", "draft"))
        status, body = self.decide(revision, "approve")
        self.assertEqual((status, body["code"]), (409, "claim_required"))
        self.assertEqual(self.staff("event_review_case", {"revision_id": revision["id"]})[0], 404)

    def test_commands_need_the_current_version_and_the_right_state(self):
        stale = dict(self.event)
        self.team("event_submit")
        status, body = self.team("event_submit", event=stale)
        self.assertEqual((status, body["code"]), (409, "stale_version"))
        for operation in ("event_publish", "event_unpublish", "event_submit"):
            status, body = self.team(operation, event=self.reload())
            self.assertEqual((status, body["code"]), (409, "state_conflict"), operation)

    def test_submission_rechecks_the_schedule_and_policy(self):
        revision = EventRevision.objects.get()
        revision.candidate = {**revision.candidate, "starts_at": later(-2), "ends_at": later(1)}
        revision.save()
        status, body = self.team("event_submit")
        self.assertEqual((status, body["code"]), (409, "event_time_invalid"))
        with override_settings(EVENTS_POLICY={k: v for k, v in POLICY.items() if k != "event_timezones"}):
            status, body = self.team("event_submit")
        self.assertEqual((status, body["code"]), (503, "policy_unavailable"))

    def test_closed_or_suspended_organizers_cannot_submit_but_can_unpublish(self):
        self.decide(self.claimed(), "approve")
        self.verify_organizer()
        status, self.event = self.team("event_publish", event=self.reload())
        Organizer.objects.filter(pk=self.org).update(state="suspended")
        status, self.event = self.team("event_unpublish")
        self.assertEqual((status, self.event["state"]), (202, "approved"))
        status, _ = self.call("event_create", self.write(), actor=self.manager)
        self.assertEqual(status, 409)


class ReviewerIndependenceTests(PublicationTestCase):
    def test_reviewers_need_a_covering_grant_and_no_affiliation(self):
        revision = self.submitted()
        outsider, scoped_elsewhere = uuid4(), uuid4()
        self.grant(scoped_elsewhere, scope=uuid4())
        self.grant(self.manager)  # a member of the organizer, even with a grant
        for account in (outsider, scoped_elsewhere, self.manager):
            with self.subTest(account=account):
                status, _ = self.staff("event_review_case", {"revision_id": revision["id"]}, account)
                self.assertEqual(status, 404)
        status, body = self.staff("event_review_queue", {}, outsider)
        self.assertEqual((status, body["code"]), (403, "review_grant_required"))
        status, page = self.staff("event_review_queue", {}, self.manager)
        self.assertEqual((status, page["items"]), (200, []))
        status, page = self.staff("event_review_queue", {"assignment": "unclaimed"})
        self.assertEqual([item["id"] for item in page["items"]], [revision["id"]])

    def test_the_submitter_cannot_review_after_leaving_the_team(self):
        submitter = uuid4()
        self.grant(submitter)
        revision = self.submitted()
        EventRevision.objects.filter(pk=revision["id"]).update(submitted_by_account_id=submitter)
        self.assertEqual(self.staff("event_review_case", {"revision_id": revision["id"]}, submitter)[0], 404)

    def test_draft_revisions_are_not_visible_to_reviewers(self):
        self.assertEqual(self.staff("event_review_case", {"revision_id": self.event["revision_id"]})[0], 404)

    def test_decisions_need_the_own_claim_current_version_and_policy(self):
        revision = self.claimed()
        other = uuid4()
        self.grant(other)
        status, body = self.decide(revision, "approve", actor=other)
        self.assertEqual((status, body["code"]), (409, "claim_required"))
        status, body = self.decide({**revision, "version": revision["version"] - 1}, "approve")
        self.assertEqual((status, body["code"]), (409, "stale_version"))
        status, body = self.decide(revision, "approve", policy_version="evt_review_v0")
        self.assertEqual((status, body["code"]), (409, "policy_version_mismatch"))
        self.assertEqual(self.decide(revision, "approve", reason_code="made_up")[0], 400)
        self.assertEqual(self.decide(revision, "dismiss")[0], 400)
        for name in ("event_review_reason_codes", "event_review_policy_version"):
            with self.subTest(missing=name), override_settings(EVENTS_POLICY={k: v for k, v in POLICY.items()
                                                                              if k != name}):
                status, body = self.decide(revision, "approve")
                self.assertEqual((status, body["code"]), (503, "policy_unavailable"))
        self.assertFalse(EventReviewDecision.objects.exists())

    def test_a_second_claim_is_refused(self):
        revision = self.claimed()
        other = uuid4()
        self.grant(other)
        status, body = self.staff("event_review_claim", {"revision_id": revision["id"],
                                                         "version": revision["version"]}, other)
        self.assertEqual((status, body["code"]), (409, "state_conflict"))
