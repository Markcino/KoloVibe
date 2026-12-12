"""D-10 profile photo review in Moderation, with Identity replaced by a fake that keeps photo state as Identity does."""
import json
from unittest.mock import patch
from uuid import UUID, uuid4

from django.test import RequestFactory, TestCase, override_settings

from service import photo_review
from service.models import AuditEvent, ModeratorAssignment, ProfilePhotoDecision
from service.workflow import moderation_workflow


class FakeIdentity:
    def __init__(self):
        self.photos, self.decided, self.calls, self.down = {}, {}, [], False

    def add(self, state="pending"):
        photo = str(uuid4())
        self.photos[photo] = state
        return photo

    def __call__(self, body):
        self.calls.append(body)
        if self.down:
            raise photo_review.IdentityUnavailable
        if body["operation"] == "list":
            return 200, {"items": [{"id": p, "state": s, "submitted_at": "2026-12-12T10:00:00+00:00"}
                                   for p, s in sorted(self.photos.items()) if s == "pending"], "next_cursor": None}
        photo = body["photo_id"]
        if photo not in self.photos:
            return 404, None
        if body["operation"] == "read":
            return 200, {"id": photo, "state": self.photos[photo], "submitted_at": "2026-12-12T10:00:00+00:00",
                         "preview_url": "https://r2.example/signed", "expires_in": 120}
        if self.decided.get(photo) == body["decision_id"]:
            return 200, {"applied": True, "id": photo, "state": self.photos[photo]}
        if self.photos[photo] != "pending":
            return 409, None
        self.photos[photo] = "approved" if body["action"] == "approve" else "rejected"
        self.decided[photo] = body["decision_id"]
        return 200, {"applied": True, "id": photo, "state": self.photos[photo]}


@override_settings(ENVIRONMENT="local")
class PhotoReviewTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.fake = FakeIdentity()
        patcher = patch("service.photo_review.identity", side_effect=self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.moderator, self.admin = uuid4(), uuid4()
        ModeratorAssignment.objects.create(moderator_id=self.moderator, queue_scope="photos", target_id=UUID(int=0))
        self.photo = self.fake.add()

    def call(self, operation, data, actor=None, role="moderator", mfa=True):
        request = self.factory.post("/internal/moderation/" + operation, {
            "actor_id": str(actor or self.moderator), "role": role, "data": data, "mfa_verified": mfa},
            content_type="application/json")
        request.service_caller = "gateway"
        response = moderation_workflow(request, operation)
        return response.status_code, json.loads(response.content)

    def decide(self, action="approve", reason=None, key=None, photo=None, **kwargs):
        return self.call("photo_decision", {"target_id": photo or self.photo, "action": action, "reason_code": reason,
                                            "policy_version": "photos_v1", "key": key or uuid4().hex}, **kwargs)

    def test_an_assigned_moderator_sees_the_queue_and_a_preview_and_the_read_is_audited(self):
        self.fake.add(state="approved")
        status, body = self.call("photo_queue", {"cursor": None})
        self.assertEqual((status, [item["id"] for item in body["items"]]), (200, [self.photo]))
        status, body = self.call("photo_context", {"target_id": self.photo})
        self.assertEqual((status, body["preview_url"]), (200, "https://r2.example/signed"))
        self.assertTrue(AuditEvent.objects.filter(kind="moderation.reviewer_read", subject_type="profile_photo",
                                                  subject_id=UUID(self.photo)).exists())

    def test_without_a_photos_grant_or_mfa_or_reviewer_role_nothing_is_shown(self):
        stranger = uuid4()
        self.assertEqual(self.call("photo_queue", {"cursor": None}, actor=stranger)[1]["code"], "assignment_required")
        self.assertEqual(self.call("photo_queue", {"cursor": None}, mfa=False)[0], 403)
        self.assertEqual(self.call("photo_queue", {"cursor": None}, role="viewer")[0], 403)
        self.assertEqual(self.call("photo_queue", {"cursor": None}, actor=self.admin, role="administrator")[0], 200)
        self.assertEqual(self.decide(actor=stranger)[0], 403)
        self.assertEqual(self.fake.photos[self.photo], "pending")

    def test_a_decision_is_recorded_then_applied_once_and_replays_answer_the_same(self):
        key = uuid4().hex
        status, body = self.decide(action="reject", reason="harmful", key=key)
        self.assertEqual((status, body["status"]), (200, "applied"))
        self.assertEqual(self.fake.photos[self.photo], "rejected")
        self.assertEqual(self.decide(action="reject", reason="harmful", key=key)[0], 200)
        self.assertEqual(self.decide(action="approve", key=key)[1]["code"], "idempotency_conflict")
        self.assertEqual(ProfilePhotoDecision.objects.count(), 1)
        kinds = set(AuditEvent.objects.values_list("kind", flat=True))
        self.assertLessEqual({"moderation.decision_recorded", "moderation.decision_applied"}, kinds)

    def test_a_photo_that_changed_meanwhile_is_a_conflict_not_a_decision(self):
        self.fake.photos[self.photo] = "removed"
        status, body = self.decide()
        self.assertEqual((status, body["code"]), (409, "photo_changed"))
        self.assertEqual(ProfilePhotoDecision.objects.get().status, "conflict")
        self.assertTrue(AuditEvent.objects.filter(kind="moderation.decision_conflicted").exists())

    def test_identity_outage_leaves_the_decision_pending_for_a_replay(self):
        self.fake.down = True
        key = uuid4().hex
        self.assertEqual(self.decide(key=key)[0], 503)
        self.assertEqual(ProfilePhotoDecision.objects.get().status, "pending")
        self.assertEqual(self.decide(key=uuid4().hex)[1]["code"], "decision_in_progress")
        self.fake.down = False
        self.assertEqual(self.decide(key=key)[1]["status"], "applied")

    def test_malformed_decisions_are_refused(self):
        for action, reason, policy in (("approve", "harmful", "v1"), ("reject", None, "v1"),
                                       ("reject", "rude", "v1"), ("hide", None, "v1"), ("approve", None, "V 1")):
            status, _ = self.call("photo_decision", {"target_id": self.photo, "action": action, "reason_code": reason,
                                                     "policy_version": policy, "key": uuid4().hex})
            self.assertEqual(status, 400, (action, reason, policy))
        self.assertEqual(self.call("photo_decision", {"target_id": self.photo, "action": "approve",
                                                      "reason_code": None, "policy_version": "v1",
                                                      "key": "short"})[0], 400)

    @override_settings(ENVIRONMENT="staging")
    def test_staging_stays_closed(self):
        self.assertEqual(self.call("photo_queue", {"cursor": None})[0], 404)

    def test_an_administrator_grants_the_whole_photo_queue_only(self):
        from service.operations import assignments
        response = assignments("assignment_set", self.admin, {"scope": "photos", "target_id": str(uuid4()),
                                                               "moderator_id": str(uuid4()), "active": True}, None)
        self.assertEqual(response.status_code, 404)
        response = assignments("assignment_set", self.admin, {"scope": "photos", "target_id": str(UUID(int=0)),
                                                               "moderator_id": str(uuid4()), "active": True}, None)
        self.assertEqual(response.status_code, 200)


class IdentityDoorTests(TestCase):
    """The one signed call: 200, 404 and 409 are answers; everything else closes as unavailable."""

    def call_with(self, outcome):
        from io import BytesIO
        from urllib.error import HTTPError

        class Peer:
            status = 200

            def read(self, limit):
                return outcome[:limit]

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake(audience, path, *, method="GET", payload=b"", timeout=5):
            assert (audience, path, method) == ("identity", "/internal/moderation/profile-photos", "POST")
            if isinstance(outcome, int):
                raise HTTPError("u", outcome, "x", {}, BytesIO())
            if isinstance(outcome, Exception):
                raise outcome
            return Peer()

        with patch("service.photo_review.signed_internal_request", fake):
            return photo_review.identity({"operation": "list", "cursor": None})

    def test_answers_and_failures(self):
        self.assertEqual(self.call_with(b'{"items":[]}'), (200, {"items": []}))
        self.assertEqual(self.call_with(404), (404, None))
        self.assertEqual(self.call_with(409), (409, None))
        for outcome in (500, OSError("down"), b"not json", b"[]", b'{"a":1}' + b" " * 17000):
            with self.subTest(outcome=outcome), self.assertRaises(photo_review.IdentityUnavailable):
                self.call_with(outcome)
