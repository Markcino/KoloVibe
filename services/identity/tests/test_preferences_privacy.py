import json
import os
import re
import secrets
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from service import accounts, legal, preferences_privacy, privacy_lifecycle_policy
from service.models import Account, LoginSession, NotificationPreferences, PrivacyRequest, SecurityEvent
from tests.mailbox import outbox

ADULT = "1990-01-01"
ACCEPTED = {kind: legal.DOCUMENTS[kind].version for kind in legal.REQUIRED}


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
                   EMAIL_HOST="smtp.example.test",
                   DEFAULT_FROM_EMAIL="noreply@example.test")

class PreferencesPrivacyTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.password = secrets.token_urlsafe(24)
        self.first = self._account("first@example.test")
        self.second = self._account("second@example.test")

    def _post(self, view, body):
        if view is accounts.register and "accepted" not in body:
            body = {**body, "accepted": ACCEPTED}  # Decision B: callers accept the current required versions
        if view is accounts.register and "date_of_birth" not in body:
            body = {**body, "date_of_birth": ADULT}  # O12: an adult date of birth unless a test says otherwise
        return view(self.factory.post("/internal/test", json.dumps(body),
                                      content_type="application/json"))

    def _account(self, email):
        self._post(accounts.register, {"email": email, "password": self.password,
                                       "display_name": "Viewer"})
        code = re.search(r": ([0-9]{6})\n", outbox()[-1].body).group(1)
        self._post(accounts.verify_email, {"email": email, "code": code})
        session = self._post(accounts.login, {"email": email, "password": self.password})
        return json.loads(session.content)["access_token"]

    def test_preferences_are_owned_and_fields_are_strict_booleans(self):
        # FP-NT: the legacy switches are derived from the category matrix, whose approved defaults enable the optional
        # email and push channels (push still needs a registered device and the operating system's permission).
        self.assertEqual(json.loads(self._post(preferences_privacy.preferences, {
            "access_token": self.first, "operation": "get"}).content),
            {"email_notifications": True, "push_notifications": True})
        response = self._post(preferences_privacy.preferences, {
            "access_token": self.first, "operation": "patch",
            "email_notifications": True, "push_notifications": False})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(self._post(preferences_privacy.preferences, {
            "access_token": self.second, "operation": "get"}).content)["push_notifications"], True)
        self.assertEqual(self._post(preferences_privacy.preferences, {
            "access_token": self.first, "operation": "patch",
            "email_notifications": 1, "push_notifications": False}).status_code, 400)
        self.assertEqual(NotificationPreferences.objects.count(), 1)

    def test_privacy_receipt_requires_reauthentication_and_never_deletes(self):
        fields = {"access_token": self.first, "operation": "create",
                  "kind": "deletion", "current_password": self.password}
        self.assertEqual(self._post(preferences_privacy.privacy_requests,
                                    {**fields, "current_password": self.password + "!wrong"}).status_code, 400)
        first = self._post(preferences_privacy.privacy_requests, fields)
        self.assertEqual(first.status_code, 201)
        duplicate = self._post(preferences_privacy.privacy_requests, fields)
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(json.loads(duplicate.content)["code"], "request_open")
        self.assertEqual(PrivacyRequest.objects.count(), 1)
        self.assertEqual(PrivacyRequest.objects.get().status, "received")
        self.assertEqual(Account.objects.count(), 2)
        self.assertEqual(json.loads(self._post(preferences_privacy.privacy_requests,
            {"access_token": self.second, "operation": "list"}).content)["items"], [])
        self.assertEqual(SecurityEvent.objects.filter(kind="account.privacy_request_received").count(), 1)

    def test_privacy_request_rejects_unknown_fields_and_expired_session(self):
        self.assertEqual(self._post(preferences_privacy.privacy_requests, {
            "access_token": self.first, "operation": "create", "kind": "deletion",
            "current_password": self.password, "delete_now": True}).status_code, 400)
        self.assertEqual(self._post(accounts.revoke,
            {"access_token": self.first}).status_code, 204)
        self.assertEqual(self._post(preferences_privacy.privacy_requests, {
            "access_token": self.first, "operation": "list"}).status_code, 401)

    def test_enabled_deletion_lifecycle_disables_and_owner_can_recover_once(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "policy.json"
            path.write_text(json.dumps({
                "policy_id": "synthetic-local",
                "lifecycle_enabled": True,
                "recovery_window_days": 30,
                "permanent_erasure_enabled": False,
                "scheduled_purge_enabled": False,
                "backup_expiry_enabled": False,
                "production_enforcement": False,
                "completion_notice_delivery_enabled": False,
            }), encoding="utf-8")
            with patch.dict(os.environ, {
                "KOLOVIBE_ENV": "test",
                privacy_lifecycle_policy.POLICY_ENV: str(path),
            }):
                response = self._post(preferences_privacy.privacy_requests, {
                    "access_token": self.first,
                    "operation": "create",
                    "kind": "deletion",
                    "current_password": self.password,
                })
                self.assertEqual(response.status_code, 201)
                receipt = json.loads(response.content)
                item = PrivacyRequest.objects.get(pk=receipt["id"])
                person = Account.objects.get(email="first@example.test")
                self.assertFalse(person.is_active)
                self.assertEqual(person.privacy_deactivation_request_id, item.id)
                self.assertFalse(LoginSession.objects.filter(
                    account=person, revoked_at__isnull=True).exists())
                self.assertEqual(item.lifecycle_policy_id, "synthetic-local")
                self.assertIsNotNone(item.lifecycle_started_at)
                self.assertIsNone(accounts._session_for_access(self.first))

                recovered = self._post(preferences_privacy.privacy_recovery, {
                    "email": "first@example.test",
                    "current_password": self.password,
                    "request_id": receipt["id"],
                })
                self.assertEqual(recovered.status_code, 200)
                self.assertEqual(json.loads(recovered.content)["status"], "recovered")
                person.refresh_from_db()
                item.refresh_from_db()
                self.assertTrue(person.is_active)
                self.assertIsNone(person.privacy_deactivation_request_id)
                self.assertEqual((item.status, item.decline_code), ("declined", "WITHDRAWN"))
                self.assertIsNotNone(item.recovered_at)
                self.assertFalse(LoginSession.objects.filter(
                    account=person, revoked_at__isnull=True).exists(),
                    "recovery requires a fresh login and never restores old sessions",
                )

                replay = self._post(preferences_privacy.privacy_recovery, {
                    "email": "first@example.test",
                    "current_password": self.password,
                    "request_id": receipt["id"],
                })
                self.assertEqual(replay.status_code, 409)
                self.assertEqual(SecurityEvent.objects.filter(
                    kind="account.privacy_lifecycle_started", actor_id=person.id).count(), 1)
                self.assertEqual(SecurityEvent.objects.filter(
                    kind="account.privacy_recovery_succeeded", actor_id=person.id).count(), 1)
                self.assertEqual(SecurityEvent.objects.filter(
                    kind="account.privacy_recovery_denied", actor_id=person.id).count(), 1)

    def test_lifecycle_recovery_refuses_wrong_owner_and_expired_window(self):
        request = PrivacyRequest.objects.create(
            account=Account.objects.get(email="first@example.test"),
            kind=PrivacyRequest.Kind.DELETION,
            lifecycle_policy_id="synthetic-local",
            lifecycle_started_at=timezone.now() - timedelta(days=31),
        )
        PrivacyRequest.objects.filter(pk=request.pk).update(
            created_at=timezone.now() - timedelta(days=31))
        policy = privacy_lifecycle_policy.parse(json.dumps({
            "policy_id": "synthetic-local",
            "lifecycle_enabled": True,
            "recovery_window_days": 30,
            "permanent_erasure_enabled": False,
            "scheduled_purge_enabled": False,
            "backup_expiry_enabled": False,
            "production_enforcement": False,
            "completion_notice_delivery_enabled": False,
        }))
        with patch.object(preferences_privacy.privacy_recovery_rules.privacy_lifecycle_policy,
                          "current", return_value=policy), patch.dict(os.environ, {
                              "KOLOVIBE_ENV": "test",
                          }):
            wrong_owner = self._post(preferences_privacy.privacy_recovery, {
                "email": "second@example.test",
                "current_password": self.password,
                "request_id": str(request.id),
            })
            expired = self._post(preferences_privacy.privacy_recovery, {
                "email": "first@example.test",
                "current_password": self.password,
                "request_id": str(request.id),
            })
        self.assertEqual(wrong_owner.status_code, 401)
        self.assertEqual(expired.status_code, 409)
        request.refresh_from_db()
        self.assertEqual(request.status, PrivacyRequest.Status.RECEIVED)
