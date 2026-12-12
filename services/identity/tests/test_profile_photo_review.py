"""D-10: Moderation lists, previews and decides pending profile photos through one signed Identity door."""
import json
import secrets
import uuid
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError

from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from service import profile_photo_review
from service.models import Account, ProfilePhoto, SecurityEvent
from service.service_auth import CALLER_PATHS


class Peer:
    def __init__(self, body, status=200):
        self.body, self.status = body, status

    def read(self, limit):
        return self.body[:limit]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ProfilePhotoReviewTests(TestCase):
    def setUp(self):
        self.person = Account.objects.create_user("ama@example.test", secrets.token_urlsafe(32), "Ama")
        self.photo = self.submit()
        self.content = b'{"url":"https://r2.example/signed","expires_in":120}'
        self.asked = []

    def submit(self, state="pending"):
        return ProfilePhoto.objects.create(account=self.person, asset_id=uuid.uuid4(), derivative_id=uuid.uuid4(),
                                           subject_revision=0, state=state)

    def fake_content(self, audience, path, *, method="GET", payload=b"", timeout=5):
        self.asked.append((audience, path, json.loads(payload)))
        if isinstance(self.content, Exception):
            raise self.content
        return Peer(self.content)

    def call(self, caller="moderation", **body):
        request = RequestFactory().post("/internal/moderation/profile-photos", json.dumps(body),
                                        content_type="application/json")
        request.service_caller = caller
        with patch.object(profile_photo_review, "signed_internal_request", self.fake_content):
            response = profile_photo_review.review(request)
        return response.status_code, json.loads(response.content)

    def decide(self, action="approve", reason=None, decision=None, photo=None):
        return self.call(operation="apply", photo_id=str((photo or self.photo).id),
                         decision_id=str(decision or uuid.uuid4()), action=action, reason_code=reason)

    def test_the_queue_lists_pending_photos_without_saying_whose(self):
        self.submit(state="approved")
        status, body = self.call(operation="list", cursor=None)
        self.assertEqual(status, 200)
        self.assertEqual([item["id"] for item in body["items"]], [str(self.photo.id)])
        self.assertEqual(set(body["items"][0]), {"id", "state", "submitted_at"})
        self.assertNotIn(str(self.person.id), json.dumps(body))

    def test_a_reviewer_preview_is_a_short_signed_read_of_the_medium_rendition(self):
        status, body = self.call(operation="read", photo_id=str(self.photo.id))
        self.assertEqual((status, body["preview_url"], body["expires_in"]), (200, "https://r2.example/signed", 120))
        self.assertEqual(self.asked, [("content", "/internal/image-reads", {
            "purpose": "avatar_profile", "asset_id": str(self.photo.asset_id),
            "derivative_id": str(self.photo.derivative_id), "variant": "medium"})])
        for failure in (HTTPError("u", 500, "x", {}, BytesIO()), b"nope", b'{"url":"http://x","expires_in":1}'):
            self.content = failure
            self.assertEqual(self.call(operation="read", photo_id=str(self.photo.id))[0], 503)
        self.content = HTTPError("u", 404, "x", {}, BytesIO())
        self.assertIsNone(self.call(operation="read", photo_id=str(self.photo.id))[1]["preview_url"])
        self.assertEqual(self.call(operation="read", photo_id=str(uuid.uuid4()))[0], 404)

    def test_approval_makes_it_the_photo_and_replaces_the_previous_one(self):
        old = self.submit(state="approved")
        decision = uuid.uuid4()
        status, body = self.decide(decision=decision)
        self.assertEqual((status, body["applied"], body["state"]), (200, True, "approved"))
        old.refresh_from_db()
        self.assertEqual(old.state, "replaced")
        self.assertEqual(self.decide(decision=decision)[0], 200)  # replay answers the same
        self.assertEqual(self.decide(action="reject", reason="harmful", decision=decision)[1]["code"],
                         "idempotency_conflict")
        self.assertEqual(self.decide()[1]["code"], "photo_changed")  # a second decision cannot land
        self.assertTrue(SecurityEvent.objects.filter(kind="account.profile_photo_approved").exists())

    def test_rejection_keeps_the_reason_and_a_removed_photo_cannot_be_decided(self):
        status, body = self.decide(action="reject", reason="harmful")
        self.assertEqual((status, body["state"]), (200, "rejected"))
        self.photo.refresh_from_db()
        self.assertEqual(self.photo.reason_code, "harmful")
        removed = self.submit()
        ProfilePhoto.objects.filter(pk=removed.pk).update(state="removed", decided_at=timezone.now())
        self.assertEqual(self.decide(photo=removed)[0], 409)
        self.assertTrue(SecurityEvent.objects.filter(kind="account.profile_photo_rejected").exists())

    def test_only_moderation_and_only_well_formed_decisions(self):
        self.assertEqual(self.call(caller="gateway", operation="list", cursor=None)[0], 403)
        self.assertIn("/internal/moderation/profile-photos", CALLER_PATHS["moderation"])
        for action, reason in (("approve", "harmful"), ("reject", None), ("reject", "Bad Reason"), ("hide", None)):
            self.assertEqual(self.decide(action=action, reason=reason)[0], 400, (action, reason))
        self.assertEqual(self.call(operation="list")[0], 400)
        self.assertEqual(self.call(operation="list", cursor="x")[0], 400)
        self.assertEqual(self.call(operation="read", photo_id=str(self.photo.id), cursor=None)[0], 400)
