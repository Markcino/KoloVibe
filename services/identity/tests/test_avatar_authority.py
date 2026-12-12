"""D-10: Identity answers Content's avatar_profile authority question for the person's own photo only."""
import json
import secrets
import uuid

from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from service import avatar_authority
from service.models import Account, PrivacyRequest
from service.service_auth import CALLER_PATHS


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AvatarAuthorityTests(TestCase):
    def setUp(self):
        self.person = Account.objects.create_user("ama@example.test", secrets.token_urlsafe(32), "Ama")
        self.person.email_verified_at = timezone.now()
        self.person.save(update_fields=["email_verified_at"])

    def call(self, actor=None, subject=None, caller="content", purpose="avatar_profile", **extra):
        body = {"purpose": purpose, "actor_id": str(actor or self.person.id),
                "subject_id": str(subject or self.person.id), **extra}
        request = RequestFactory().post("/internal/avatar/authority", json.dumps(body),
                                        content_type="application/json")
        request.service_caller = caller
        response = avatar_authority.authority(request)
        return response.status_code, json.loads(response.content)

    def test_a_verified_active_person_may_change_their_own_photo_at_the_current_revision(self):
        self.assertEqual(self.call(), (200, {"allowed": True, "subject_revision": 0}))
        self.person.avatar_revision = 3
        self.person.save(update_fields=["avatar_revision"])
        self.assertEqual(self.call(), (200, {"allowed": True, "subject_revision": 3}))

    def test_nobody_may_change_another_persons_photo(self):
        other = Account.objects.create_user("kofi@example.test", secrets.token_urlsafe(32), "Kofi")
        other.email_verified_at = timezone.now()
        other.save(update_fields=["email_verified_at"])
        self.assertEqual(self.call(actor=other.id), (200, {"allowed": False}))
        self.assertEqual(self.call(subject=other.id), (200, {"allowed": False}))
        self.assertEqual(self.call(actor=uuid.uuid4(), subject=uuid.uuid4()), (200, {"allowed": False}))

    def test_unverified_suspended_or_erasing_accounts_are_refused(self):
        self.person.email_verified_at = None
        self.person.save(update_fields=["email_verified_at"])
        self.assertEqual(self.call(), (200, {"allowed": False}))
        self.person.email_verified_at = timezone.now()
        self.person.is_active = False
        self.person.save(update_fields=["email_verified_at", "is_active"])
        self.assertEqual(self.call(), (200, {"allowed": False}))
        self.person.is_active = True
        self.person.save(update_fields=["is_active"])
        PrivacyRequest.objects.create(account=self.person, kind=PrivacyRequest.Kind.DELETION,
                                      status=PrivacyRequest.Status.PROCESSING)
        self.assertEqual(self.call(), (200, {"allowed": False}))

    def test_only_content_may_ask_and_only_for_the_avatar_purpose(self):
        self.assertEqual(self.call(caller="gateway")[0], 403)
        self.assertEqual(self.call(caller=None)[0], 403)
        self.assertEqual(self.call(purpose="business_image")[0], 400)
        self.assertEqual(self.call(extra_field="x")[0], 400)
        self.assertIn("/internal/avatar/authority", CALLER_PATHS["content"])
        request = RequestFactory().post("/internal/avatar/authority", "not json", content_type="application/json")
        request.service_caller = "content"
        self.assertEqual(avatar_authority.authority(request).status_code, 400)

    def test_the_answer_is_never_cached(self):
        request = RequestFactory().post("/internal/avatar/authority", json.dumps(
            {"purpose": "avatar_profile", "actor_id": str(self.person.id), "subject_id": str(self.person.id)}),
            content_type="application/json")
        request.service_caller = "content"
        self.assertIn("no-cache", avatar_authority.authority(request)["Cache-Control"])
