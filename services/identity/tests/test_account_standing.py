"""CM-R-020: one standing word for a comment author, read by an MFA reviewer through the Gateway only."""
import json
import os
import secrets
import tempfile
import uuid
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import pyotp
from cryptography.fernet import Fernet
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from service import account_standing, accounts
from service.models import Account, LoginSession, PrivacyRequest, SecurityEvent, TotpFactor


@override_settings(STAGING_PRIVILEGED=True, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AccountStandingTests(TestCase):
    def setUp(self):
        self.now = timezone.now().replace(microsecond=0)
        clock = patch("django.utils.timezone.now", return_value=self.now)
        clock.start()
        self.addCleanup(clock.stop)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.key = Fernet.generate_key()
        path = Path(temporary.name) / "mfa-key"
        path.touch(mode=0o600)
        path.write_bytes(self.key)
        environment = patch.dict(os.environ, {"KOLOVIBE_MFA_ENCRYPTION_KEY_FILE": str(path)})
        environment.start()
        self.addCleanup(environment.stop)
        self.moderator = self.account("mod@example.test", Account.Role.MODERATOR)
        self.access = self.token(self.moderator, "moderator", mfa=self.now)
        self.author = Account.objects.create_user("author@example.test", secrets.token_urlsafe(32), "Author")

    def account(self, email, role):
        account = Account.objects.create_user(email, secrets.token_urlsafe(32), "Staff")
        account.role = role
        account.save()
        TotpFactor.objects.create(account=account, encrypted_secret=Fernet(self.key).encrypt(
            pyotp.random_base32().encode()).decode())
        return account

    def token(self, account, role, mfa=None):
        session = LoginSession.objects.create(account=account, authenticated_role=role, mfa_verified_at=mfa,
                                              expires_at=self.now + timedelta(minutes=15),
                                              refresh_digest=secrets.token_hex(32))
        return accounts._issue(session)["access_token"]

    def call(self, account_id, access=None, caller="gateway", **extra):
        request = RequestFactory().post("/internal/auth/account-standing", json.dumps(
            {"access_token": access or self.access, "account_id": str(account_id), **extra}),
            content_type="application/json")
        request.service_caller = caller
        response = account_standing.lookup(request)
        return response.status_code, json.loads(response.content)

    def test_the_standing_is_one_word_and_each_read_is_audited(self):
        self.assertEqual(self.call(self.author.id), (200, {"account_id": str(self.author.id), "standing": "active"}))
        self.author.is_active = False
        self.author.save(update_fields=["is_active"])
        self.assertEqual(self.call(self.author.id)[1]["standing"], "suspended")
        request = PrivacyRequest.objects.create(account=self.author, kind="deletion")
        self.assertEqual(self.call(self.author.id)[1]["standing"], "suspended", "a request under review is not yet erasure")
        PrivacyRequest.objects.filter(pk=request.pk).update(status=PrivacyRequest.Status.PROCESSING)
        self.assertEqual(self.call(self.author.id)[1]["standing"], "erased")
        self.assertEqual(self.call(uuid.uuid4())[1]["standing"], "erased")
        self.assertEqual(SecurityEvent.objects.filter(kind="account.standing_read", actor_id=self.moderator.id).count(), 5)

    def test_only_the_gateway_and_an_mfa_reviewer_may_read_it(self):
        self.assertEqual(self.call(self.author.id, caller="moderation")[0], 403)
        self.assertIn(self.call(self.author.id, access=self.token(self.moderator, "moderator"))[0], {401, 403})
        viewer = self.token(self.author, "viewer", mfa=self.now)
        self.assertIn(self.call(self.author.id, access=viewer)[0], {401, 403})
        self.assertEqual(self.call(self.author.id, access="not-a-token")[0], 401)
        self.assertTrue(SecurityEvent.objects.filter(kind="account.standing_read_denied").exists())
        self.assertFalse(SecurityEvent.objects.filter(kind="account.standing_read").exists())
        self.assertEqual(self.call("not-a-uuid")[0], 400)
        self.assertEqual(self.call(self.author.id, extra="x")[0], 400)
