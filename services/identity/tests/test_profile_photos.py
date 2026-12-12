"""D-10: a person submits, reads and removes their own profile photo; Content vouches for the image."""
import json
import secrets
import uuid
from datetime import timedelta
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from service import accounts, erasure, profile_photos
from service.models import Account, LoginSession, ProfilePhoto, SecurityEvent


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
class ProfilePhotoTests(TestCase):
    def setUp(self):
        self.person = Account.objects.create_user("ama@example.test", secrets.token_urlsafe(32), "Ama")
        self.person.email_verified_at = timezone.now()
        self.person.save(update_fields=["email_verified_at"])
        self.access = self.token(self.person)
        self.calls = []
        self.content = None  # None: answer with a valid binding for the asked asset

    def token(self, account):
        session = LoginSession.objects.create(account=account, authenticated_role="viewer",
                                              expires_at=timezone.now() + timedelta(minutes=15),
                                              refresh_digest=secrets.token_hex(32))
        return accounts._issue(session)["access_token"]

    def fake_content(self, audience, path, *, method="GET", payload=b"", timeout=5):
        asked = json.loads(payload)
        self.calls.append((audience, path, asked))
        if isinstance(self.content, Exception):
            raise self.content
        if self.content is not None:
            return Peer(self.content)
        return Peer(json.dumps({"asset_id": asked["asset_id"], "derivative_id": str(uuid.uuid5(
            uuid.NAMESPACE_URL, asked["asset_id"])), "author_id": asked["subject_id"],
            "subject_revision": asked["subject_revision"]}).encode())

    def call(self, operation, access=None, caller="gateway", **extra):
        body = {"access_token": access or self.access, "operation": operation, **extra}
        request = RequestFactory().post("/internal/auth/profile-photo", json.dumps(body),
                                        content_type="application/json")
        request.service_caller = caller
        with patch.object(profile_photos, "signed_internal_request", self.fake_content):
            response = profile_photos.manage(request)
        return response.status_code, json.loads(response.content)

    def test_a_submitted_photo_is_pending_and_private_until_reviewed(self):
        asset = uuid.uuid4()
        status, body = self.call("submit", asset_id=str(asset))
        self.assertEqual(status, 201)
        self.assertIsNone(body["photo"])
        self.assertEqual(body["review"]["state"], "pending")
        self.assertEqual(self.calls, [("content", "/internal/image-attachments", {
            "purpose": "avatar_profile", "asset_id": str(asset), "subject_id": str(self.person.id),
            "subject_revision": 0})])
        self.person.refresh_from_db()
        self.assertEqual(self.person.avatar_revision, 1)
        self.assertEqual(self.call("get"), (200, body))
        self.assertTrue(SecurityEvent.objects.filter(kind="account.profile_photo_submitted").exists())

    def test_a_newer_submission_withdraws_the_pending_one_and_an_image_is_used_once(self):
        first, second = uuid.uuid4(), uuid.uuid4()
        self.call("submit", asset_id=str(first))
        self.call("submit", asset_id=str(second))
        self.assertEqual(self.calls[1][2]["subject_revision"], 1)
        states = dict(ProfilePhoto.objects.values_list("asset_id", "state"))
        self.assertEqual(states, {first: "withdrawn", second: "pending"})
        self.assertEqual(self.call("submit", asset_id=str(first))[1]["code"], "image_used")

    def test_content_refusal_or_outage_attaches_nothing(self):
        self.content = HTTPError("u", 404, "nf", {}, BytesIO())
        self.assertEqual(self.call("submit", asset_id=str(uuid.uuid4()))[0], 409)
        for failure in (HTTPError("u", 500, "x", {}, BytesIO()), URLError("down"), b"not json", b"{}",
                        json.dumps({"asset_id": str(uuid.uuid4()), "derivative_id": str(uuid.uuid4()),
                                    "author_id": str(self.person.id), "subject_revision": 0}).encode()):
            self.content = failure
            self.assertEqual(self.call("submit", asset_id=str(uuid.uuid4()))[0], 503, failure)
        self.content = None
        asked = uuid.uuid4()
        self.content = json.dumps({"asset_id": str(asked), "derivative_id": str(uuid.uuid4()),
                                   "author_id": str(uuid.uuid4()), "subject_revision": 0}).encode()
        self.assertEqual(self.call("submit", asset_id=str(asked))[0], 503)  # someone else's upload
        self.assertFalse(ProfilePhoto.objects.exists())
        self.person.refresh_from_db()
        self.assertEqual(self.person.avatar_revision, 0)

    def test_removal_takes_the_pending_and_approved_photos_down_at_once(self):
        self.call("submit", asset_id=str(uuid.uuid4()))
        ProfilePhoto.objects.update(state="approved")
        self.call("submit", asset_id=str(uuid.uuid4()))
        status, body = self.call("remove")
        self.assertEqual((status, body), (200, {"photo": None, "review": None}))
        self.assertEqual(set(ProfilePhoto.objects.values_list("state", flat=True)), {"removed"})
        self.person.refresh_from_db()
        self.assertEqual(self.person.avatar_revision, 3)
        self.assertTrue(SecurityEvent.objects.filter(kind="account.profile_photo_removed").exists())

    def test_only_a_verified_active_person_through_the_gateway(self):
        self.assertEqual(self.call("get", caller="content")[0], 403)
        self.assertEqual(self.call("get", access="nope")[0], 401)
        self.person.email_verified_at = None
        self.person.save(update_fields=["email_verified_at"])
        self.assertEqual(self.call("submit", asset_id=str(uuid.uuid4()))[0], 403)
        self.assertEqual(self.calls, [])

    def test_malformed_requests_are_refused(self):
        for operation, extra in (("submit", {}), ("submit", {"asset_id": "nope"}), ("get", {"asset_id": str(
                uuid.uuid4())}), ("approve", {}), ("remove", {"account_id": str(self.person.id)})):
            self.assertEqual(self.call(operation, **extra)[0], 400, (operation, extra))

    def test_erasure_removes_every_photo_record(self):
        self.call("submit", asset_id=str(uuid.uuid4()))
        erasure.deidentify(self.person)
        self.assertFalse(ProfilePhoto.objects.filter(account=self.person).exists())
