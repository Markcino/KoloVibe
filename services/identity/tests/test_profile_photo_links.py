"""D-10 delivery (owner choice A): other people see an approved photo by its id, through a short signed link that
Identity issues only while the photo is still approved and its account is active and outside a deletion."""
import json
import secrets
import uuid
from datetime import timedelta
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError

from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from service import accounts, profile_photo_review, profile_photos
from service.models import Account, LoginSession, ProfilePhoto

LINK = {"url": "https://images.example.test/signed", "expires_in": 300}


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
class ProfilePhotoLinkTests(TestCase):
    def setUp(self):
        self.owner = Account.objects.create_user("ama@example.test", secrets.token_urlsafe(32), "Ama")
        self.viewer = Account.objects.create_user("kofi@example.test", secrets.token_urlsafe(32), "Kofi")
        self.photo = ProfilePhoto.objects.create(account=self.owner, asset_id=uuid.uuid4(),
                                                 derivative_id=uuid.uuid4(), subject_revision=0, state="approved")
        self.access = self.token(self.viewer)
        self.asked = []
        self.content = json.dumps(LINK).encode()

    def token(self, account):
        session = LoginSession.objects.create(account=account, authenticated_role="viewer",
                                              expires_at=timezone.now() + timedelta(minutes=15),
                                              refresh_digest=secrets.token_hex(32))
        return accounts._issue(session)["access_token"]

    def fake_content(self, audience, path, *, method="GET", payload=b"", timeout=5):
        self.asked.append((audience, path, json.loads(payload)))
        if isinstance(self.content, Exception):
            raise self.content
        return Peer(self.content)

    def link(self, derivative=None, variant="small", access=None, caller="gateway", **extra):
        body = {"access_token": access or self.access, "operation": "link",
                "derivative_id": str(derivative or self.photo.derivative_id), "variant": variant, **extra}
        request = RequestFactory().post("/internal/auth/profile-photo", json.dumps(body),
                                        content_type="application/json")
        request.service_caller = caller
        with patch.object(profile_photo_review, "signed_internal_request", self.fake_content):
            response = profile_photos.manage(request)
        return response.status_code, json.loads(response.content)

    def validate(self, account, **flags):
        body = {"access_token": self.token(account), **flags}
        request = RequestFactory().post("/internal/auth/validate", json.dumps(body), content_type="application/json")
        response = accounts.validate_access(request)
        return response.status_code, json.loads(response.content)

    def test_any_signed_in_person_gets_a_short_link_to_an_approved_photo(self):
        self.assertEqual(self.link(), (200, LINK))
        self.assertEqual(self.asked, [("content", "/internal/image-reads", {
            "purpose": "avatar_profile", "asset_id": str(self.photo.asset_id),
            "derivative_id": str(self.photo.derivative_id), "variant": "small"})])
        self.assertEqual(self.link(variant="medium")[0], 200)
        self.assertEqual(self.asked[-1][2]["variant"], "medium")

    def test_every_photo_that_is_not_approved_now_is_the_same_not_found(self):
        for state in ("pending", "rejected", "withdrawn", "replaced", "removed"):
            ProfilePhoto.objects.filter(pk=self.photo.pk).update(state=state)
            self.assertEqual(self.link(), (404, {"detail": "Photo not found", "code": "not_found"}), state)
        self.assertEqual(self.link(derivative=uuid.uuid4())[0], 404)
        self.assertEqual(self.asked, [])  # nothing is asked of Content for a photo nobody may see

    def test_an_inactive_or_deleting_account_shows_no_photo(self):
        Account.objects.filter(pk=self.owner.pk).update(privacy_deactivation_request_id=uuid.uuid4())
        self.assertEqual(self.link()[0], 404)
        Account.objects.filter(pk=self.owner.pk).update(privacy_deactivation_request_id=None, is_active=False)
        self.assertEqual(self.link()[0], 404)
        self.assertEqual(self.asked, [])

    def test_the_request_needs_a_live_session_the_gateway_and_an_allowed_size(self):
        self.assertEqual(self.link(access="nope")[0], 401)
        self.assertEqual(self.link(caller="content")[0], 403)
        for bad in ({"variant": "large"}, {"variant": "original"}, {"derivative": "x"}, {"extra": 1}):
            self.assertEqual(self.link(**bad)[0], 400, bad)
        self.assertEqual(self.asked, [])

    def test_content_outage_is_unavailable_and_a_missing_rendition_is_not_found(self):
        self.content = HTTPError("u", 500, "x", {}, BytesIO())
        self.assertEqual(self.link()[0], 503)
        self.content = b'{"url":"http://plain","expires_in":1}'
        self.assertEqual(self.link()[0], 503)
        self.content = HTTPError("u", 404, "x", {}, BytesIO())
        self.assertEqual(self.link()[0], 404)

    def test_validate_reports_the_approved_photo_only_when_asked(self):
        status, body = self.validate(self.owner)
        self.assertEqual(status, 200)
        self.assertNotIn("profile_photo_id", body)
        self.assertEqual(self.validate(self.owner, include_profile_photo=True)[1]["profile_photo_id"],
                         str(self.photo.derivative_id))
        self.assertIsNone(self.validate(self.viewer, include_profile_photo=True)[1]["profile_photo_id"])
        ProfilePhoto.objects.filter(pk=self.photo.pk).update(state="pending")
        self.assertIsNone(self.validate(self.owner, include_profile_photo=True)[1]["profile_photo_id"])
        self.assertEqual(self.validate(self.owner, include_profile_photo="yes")[0], 401)
