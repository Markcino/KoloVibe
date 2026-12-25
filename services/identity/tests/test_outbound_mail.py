"""E-18: Identity sends no email inside an HTTP request; the mail dispatcher delivers it with bounded retries."""
import io
import json
import re
import secrets
import smtplib
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from django.core import mail
from django.core.management import call_command
from django.db import transaction
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from service import accounts, erasure, legal, outbound_mail
from service.delivery_policy import MAX_DELIVERY_ATTEMPTS
from service.models import Account, EmailVerification, OutboundEmail
from tests.mailbox import outbox

EMAIL = "viewer@example.test"
SLOW_SECONDS = 1.5
State = OutboundEmail.State


def slow_transport(*args, **kwargs):
    time.sleep(SLOW_SECONDS)
    return 1


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
                   EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
                   EMAIL_HOST="smtp.example.test", DEFAULT_FROM_EMAIL="noreply@example.test")
class OutboundMailTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.password = secrets.token_urlsafe(24)

    def post(self, view, data):
        return view(self.factory.post("/", json.dumps(data), content_type="application/json"))

    def register(self, email=EMAIL):
        adult = date.today().replace(year=date.today().year - 30).isoformat()
        return self.post(accounts.register, {"email": email, "password": self.password, "display_name": "Viewer",
                                             "date_of_birth": adult, "accepted": {kind: legal.DOCUMENTS[kind].version for kind in legal.REQUIRED}})

    def verified(self):
        self.register()
        code = re.search(r": ([0-9]{6})\n", outbox()[-1].body).group(1)
        self.assertEqual(self.post(accounts.verify_email, {"email": EMAIL, "code": code}).status_code, 200)
        mail.outbox.clear()
        return Account.objects.get(email=EMAIL)

    def test_registration_answers_at_once_while_the_mail_server_is_slow(self):
        with patch("service.outbound_mail.send_mail", side_effect=slow_transport) as send:
            started = time.monotonic()
            response = self.register()
            elapsed = time.monotonic() - started
            send.assert_not_called()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(set(json.loads(response.content)), {"id", "verification_required"})
        self.assertLess(elapsed, SLOW_SECONDS)
        queued = OutboundEmail.objects.get()
        self.assertEqual((queued.kind, queued.state, queued.address), (OutboundEmail.Kind.VERIFICATION, State.QUEUED,
                                                                        EMAIL))
        self.assertEqual(mail.outbox, [])
        # The dispatcher delivers it, then keeps neither the address nor the body.
        body = outbox()[-1].body
        self.assertRegex(body, r"Your verification code: [0-9]{6}\n")
        queued.refresh_from_db()
        self.assertEqual((queued.state, queued.address, queued.encrypted_body, queued.attempts), (State.SENT, "", "", 1))

    def test_password_reset_answers_at_once_while_the_mail_server_is_slow(self):
        self.verified()
        with patch("service.outbound_mail.send_mail", side_effect=slow_transport) as send:
            started = time.monotonic()
            response = self.post(accounts.request_password_reset, {"email": EMAIL})
            elapsed = time.monotonic() - started
            send.assert_not_called()
        self.assertEqual((response.status_code, response.content), (204, b""))
        self.assertLess(elapsed, SLOW_SECONDS)
        unknown = self.post(accounts.request_password_reset, {"email": "unknown@example.test"})
        self.assertEqual((unknown.status_code, unknown.content), (204, b""))
        self.assertEqual(OutboundEmail.objects.filter(state=State.QUEUED).count(), 1)  # nothing for the unknown address
        self.assertIn("password reset code", outbox()[-1].body)

    def test_code_is_encrypted_at_rest_and_never_logged(self):
        self.register()
        queued = OutboundEmail.objects.get()
        with self.assertNoLogs(level="DEBUG"):
            body = outbox()[-1].body
        code = re.search(r": ([0-9]{6})\n", body).group(1)
        self.register("other@example.test")
        other = OutboundEmail.objects.get(state=State.QUEUED)
        self.assertNotIn(code, queued.encrypted_body)
        self.assertNotIn("verification code", other.encrypted_body)

    def test_transient_failure_is_retried_with_backoff_and_then_delivered_once(self):
        self.register()
        error = smtplib.SMTPServerDisconnected("fixture outage")
        with patch("service.outbound_mail.send_mail", side_effect=error), \
                self.assertLogs("service.outbound_mail", level="WARNING") as logs:
            self.assertEqual(outbound_mail.dispatch_due(), {State.QUEUED: 1})
        item = OutboundEmail.objects.get()
        self.assertEqual((item.state, item.attempts, item.reason), (State.QUEUED, 1, "provider_unavailable"))
        self.assertGreaterEqual(item.next_attempt_at, item.created_at)
        self.assertNotIn(EMAIL, "".join(logs.output))
        self.assertIn("SMTPServerDisconnected", "".join(logs.output))
        # Not due before its backoff ends; due afterwards.
        self.assertEqual(outbound_mail.dispatch_due(now=item.next_attempt_at - timedelta(seconds=1)), {})
        later = item.next_attempt_at + timedelta(seconds=1)
        self.assertEqual(outbound_mail.dispatch_due(now=later), {State.SENT: 1})
        self.assertEqual(outbound_mail.dispatch_due(now=later + timedelta(minutes=1)), {})
        self.assertEqual(len(mail.outbox), 1)
        item.refresh_from_db()
        self.assertEqual((item.state, item.attempts), (State.SENT, 2))

    def test_a_4xx_reply_is_transient_and_a_5xx_reply_or_refused_recipient_is_final(self):
        cases = ((smtplib.SMTPDataError(451, b"try later"), State.QUEUED),
                 (smtplib.SMTPDataError(554, b"rejected"), State.FAILED),
                 (smtplib.SMTPRecipientsRefused({EMAIL: (550, b"no such user")}), State.FAILED),
                 (TimeoutError("fixture"), State.QUEUED))
        for error, expected in cases:
            with self.subTest(error=type(error).__name__):
                OutboundEmail.objects.all().delete()
                with transaction.atomic():
                    outbound_mail.queue(OutboundEmail.Kind.REGISTRATION_NOTICE, EMAIL, "Subject", "Body",
                                        timezone.now() + timedelta(hours=1))
                with patch("service.outbound_mail.send_mail", side_effect=error), \
                        self.assertLogs("service.outbound_mail", level="WARNING"):
                    outbound_mail.dispatch_due()
                item = OutboundEmail.objects.get()
                self.assertEqual(item.state, expected)
                if expected == State.FAILED:
                    self.assertEqual((item.address, item.encrypted_body), ("", ""))

    def test_retries_are_bounded(self):
        with transaction.atomic():
            outbound_mail.queue(OutboundEmail.Kind.REGISTRATION_NOTICE, EMAIL, "Subject", "Body",
                                timezone.now() + timedelta(days=1))
        now = timezone.now()
        with patch("service.outbound_mail.send_mail", side_effect=OSError("fixture")), \
                self.assertLogs("service.outbound_mail", level="WARNING"):
            for _ in range(MAX_DELIVERY_ATTEMPTS):
                now += timedelta(minutes=20)
                outbound_mail.dispatch_due(now=now)
        item = OutboundEmail.objects.get()
        self.assertEqual((item.state, item.attempts, item.reason),
                         (State.FAILED, MAX_DELIVERY_ATTEMPTS, "provider_unavailable"))

    def test_an_unaccepted_message_is_retried(self):
        self.register()
        with patch("service.outbound_mail.send_mail", return_value=0), \
                self.assertLogs("service.outbound_mail", level="WARNING"):
            outbound_mail.dispatch_due()
        self.assertEqual(OutboundEmail.objects.get().state, State.QUEUED)

    def test_an_expired_code_is_never_sent(self):
        self.register()
        item = OutboundEmail.objects.get()
        with patch("service.outbound_mail.send_mail") as send:
            outbound_mail.dispatch_due(now=item.expires_at + timedelta(seconds=1))
            send.assert_not_called()
        item.refresh_from_db()
        self.assertEqual((item.state, item.address, item.encrypted_body), (State.EXPIRED, "", ""))

    def test_a_newer_code_supersedes_the_unsent_email_of_the_older_one(self):
        self.register()
        EmailVerification.objects.update(created_at=timezone.now() - accounts.CODE_RESEND_COOLDOWN
                                         - timedelta(seconds=1))
        self.assertEqual(self.post(accounts.resend_verification, {"email": EMAIL}).status_code, 204)
        states = sorted(OutboundEmail.objects.values_list("state", flat=True))
        self.assertEqual(states, [State.QUEUED, State.SUPERSEDED])
        self.assertEqual(len(outbox()), 1)  # only the code that still works is sent
        code = re.search(r": ([0-9]{6})\n", mail.outbox[0].body).group(1)
        self.assertEqual(self.post(accounts.verify_email, {"email": EMAIL, "code": code}).status_code, 200)

    def test_a_row_another_dispatcher_holds_is_not_sent_twice(self):
        self.register()
        original = outbound_mail.OutboundEmail.objects.select_for_update

        def already_taken(*args, **kwargs):
            return original(*args, **kwargs).none()  # what SKIP LOCKED returns for a row another worker holds

        with patch.object(outbound_mail.OutboundEmail.objects, "select_for_update", side_effect=already_taken), \
                patch("service.outbound_mail.send_mail") as send:
            self.assertEqual(outbound_mail.dispatch_due(), {})
            send.assert_not_called()
        self.assertEqual(OutboundEmail.objects.get().state, State.QUEUED)

    def test_queueing_outside_a_transaction_is_refused(self):
        with self.assertRaises(RuntimeError):
            with patch("service.outbound_mail.transaction.get_connection") as connection:
                connection.return_value.in_atomic_block = False
                outbound_mail.queue(OutboundEmail.Kind.REGISTRATION_NOTICE, EMAIL, "Subject", "Body",
                                    timezone.now() + timedelta(hours=1))

    def test_a_rolled_back_registration_queues_nothing(self):
        with patch("service.accounts.record", side_effect=[None, RuntimeError("fixture")]), \
                self.assertRaises(RuntimeError):
            self.register()
        self.assertFalse(OutboundEmail.objects.exists())
        self.assertFalse(Account.objects.exists())

    def test_an_unreadable_body_fails_without_sending(self):
        self.register()
        with override_settings(SECRET_KEY="k" * 50, SECRET_KEY_FALLBACKS=[]), \
                patch("service.outbound_mail.send_mail") as send:
            outbound_mail.dispatch_due()
            send.assert_not_called()
        item = OutboundEmail.objects.get()
        self.assertEqual((item.state, item.reason), (State.FAILED, "unreadable"))

    def test_a_rotated_secret_key_still_reads_queued_rows(self):
        self.register()
        with self.settings(SECRET_KEY_FALLBACKS=[self.settings_secret()], SECRET_KEY="r" * 50):
            self.assertEqual(outbound_mail.dispatch_due(), {State.SENT: 1})

    def settings_secret(self):
        from django.conf import settings
        return settings.SECRET_KEY

    def test_erasure_removes_queued_email(self):
        account = self.verified()
        self.post(accounts.request_password_reset, {"email": EMAIL})
        self.assertTrue(OutboundEmail.objects.filter(account=account, state=State.QUEUED).exists())
        outbound_mail.erase(account)
        self.assertFalse(OutboundEmail.objects.filter(account=account).exists())
        self.assertIn("OutboundEmail", Path(erasure.__file__).read_text())

    def test_dispatch_command_prints_counts_only(self):
        self.register()
        stdout = io.StringIO()
        call_command("dispatch_identity_mail", "--limit", "10", stdout=stdout)
        self.assertEqual(stdout.getvalue().strip(), "Identity mail batch: sent=1")
        self.assertEqual(len(mail.outbox), 1)

    def test_dispatch_needs_the_configured_sender(self):
        with override_settings(EMAIL_HOST=""), self.assertRaises(RuntimeError):
            outbound_mail.dispatch_due()

    def test_the_worker_role_is_registered_for_the_accounts_switch(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from staging_runtime import roles

        self.assertEqual(roles.ROLES[("identity", "dispatch-mail")], ("accounts", "job", "dispatch_identity_mail", None))

        class Settings:
            ENVIRONMENT, STAGING_CAPABILITIES, STAGING_PRIVILEGED = "production", (), False
            STAGING_ACCOUNTS = True

        roles.require_capability(Settings, "accounts")
        Settings.STAGING_ACCOUNTS = False
        with self.assertRaises(RuntimeError):
            roles.require_capability(Settings, "accounts")
