"""#310 / FP-PV-04: the deletion-completion notice is queued before erasure, sent once, only with approved copy."""
import json
import os
import tempfile
import uuid
from datetime import timedelta
from unittest.mock import patch

from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from service import completion_notice, erasure, events, privacy_lifecycle_policy as policy
from service.models import Account, ErasureCompletionNotice, SecurityEvent
from .test_privacy_lifecycle_policy import valid_policy
from .test_privacy_review import PrivacyReviewTests

COPY = {"copy_id": "deletion-complete", "version": 1, "decision": "GD-12-synthetic",
        "subject": "Synthetic completion subject", "body": "Synthetic completion body for tests only."}


class Email:
    name = "smtp"

    def __init__(self, *outcomes):
        self.outcomes, self.sent = list(outcomes), []

    def send_message(self, address, subject, body):
        self.sent.append((address, subject, body))
        return self.outcomes.pop(0) if self.outcomes else "ok"


class Providers:
    def __init__(self, email):
        self.email = email


class Configured:
    """Writes the lifecycle policy and the copy file and points the environment at them."""

    def __init__(self, test, copy=COPY, **overrides):
        directory = tempfile.mkdtemp()
        test.addCleanup(lambda: [os.remove(os.path.join(directory, n)) for n in os.listdir(directory)]
                        or os.rmdir(directory))
        self.policy_path, self.copy_path = (os.path.join(directory, n) for n in ("policy.json", "copy.json"))
        self.write_policy(**({"completion_notice_delivery_enabled": True} | overrides))
        self.write_copy(copy)
        patcher = patch.dict(os.environ, {policy.POLICY_ENV: self.policy_path,
                                          completion_notice.COPY_ENV: self.copy_path, "KOLOVIBE_ENV": "test"})
        patcher.start()
        test.addCleanup(patcher.stop)

    def write_policy(self, **overrides):
        with open(self.policy_path, "w", encoding="utf-8") as handle:
            json.dump(valid_policy(**overrides), handle)

    def write_copy(self, copy):
        with open(self.copy_path, "w", encoding="utf-8") as handle:
            handle.write(copy if isinstance(copy, str) else json.dumps(copy))


class CopyTests(SimpleTestCase):
    def test_a_complete_copy_record_parses(self):
        self.assertEqual(completion_notice.parse_copy(json.dumps(COPY)), completion_notice.Copy(**COPY))

    def test_incomplete_or_unsafe_copy_is_refused(self):
        bad = ["{", "[]", json.dumps({k: v for k, v in COPY.items() if k != "decision"}),
               json.dumps(COPY | {"extra": 1}), json.dumps(COPY | {"version": 0}),
               json.dumps(COPY | {"version": True}), json.dumps(COPY | {"decision": ""}),
               json.dumps(COPY | {"copy_id": "has space"}), json.dumps(COPY | {"subject": " "}),
               json.dumps(COPY | {"subject": "two\nlines"}), json.dumps(COPY | {"body": "x" * 4001}),
               json.dumps(COPY | {"body": "Hello {name}"}), json.dumps(COPY | {"body": "Hello {{ name }}"}),
               json.dumps(COPY | {"subject": "Hi %s"})]
        for text in bad:
            with self.subTest(text=text), self.assertRaises(completion_notice.InvalidCopy):
                completion_notice.parse_copy(text)

    def test_no_copy_file_means_no_copy(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(completion_notice.approved_copy())

    def test_the_policy_flag_alone_never_enables_delivery(self):
        configured = policy.parse(json.dumps(valid_policy(completion_notice_delivery_enabled=True)))
        with patch.dict(os.environ, {"KOLOVIBE_ENV": "test"}):
            with self.assertRaisesRegex(policy.PolicyRefused, "approved completion copy"):
                policy.require_completion_notice_delivery(configured)
            self.assertEqual(policy.require_completion_notice_delivery(configured, copy_configured=True), configured)

    def test_delivery_needs_the_lifecycle_and_a_local_or_test_environment(self):
        with self.assertRaises(policy.InvalidPolicy):
            policy.parse(json.dumps(valid_policy(lifecycle_enabled=False, completion_notice_delivery_enabled=True)))
        configured = policy.parse(json.dumps(valid_policy(completion_notice_delivery_enabled=True)))
        for environment in ("staging", "production", ""):
            with self.subTest(environment=environment), patch.dict(os.environ, {"KOLOVIBE_ENV": environment}):
                with self.assertRaises(policy.PolicyRefused):
                    policy.require_completion_notice_delivery(configured, copy_configured=True)
        with patch.dict(os.environ, {"KOLOVIBE_ENV": "test"}), self.assertRaisesRegex(policy.PolicyRefused, "not enabled"):
            policy.require_completion_notice_delivery(policy.parse(json.dumps(valid_policy())), copy_configured=True)


@override_settings(STAGING_PRIVILEGED=True, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class CompletionNoticeTests(TestCase):
    setUp_review, token, call = PrivacyReviewTests.setUp, PrivacyReviewTests.token, PrivacyReviewTests.call

    def setUp(self):
        self.setUp_review()
        self.address = self.person.email
        Account.objects.filter(pk=self.person.pk).update(email_verified_at=timezone.now())

    def complete(self):
        target = str(self.deletion.id)
        self.call("start-review", id=target)
        self.assertEqual(self.call("approve-deletion", id=target)[0], 200)
        for service in events.ERASURE_SERVICES:
            extra = {"creator_id": None} if service == "creators" else {}
            erasure.confirm(str(uuid.uuid4()), {"request_id": target, "account_id": str(self.person.id),
                                                "service": service, "counts": {"rows": 1}, "retained": [], **extra})
        self.deletion.refresh_from_db()
        self.assertEqual(self.deletion.status, "completed")

    def kinds(self):
        return list(SecurityEvent.objects.filter(kind__startswith="account.privacy_completion_notice")
                    .order_by("occurred_at").values_list("kind", flat=True))

    def test_nothing_is_queued_without_configuration(self):
        with patch.dict(os.environ, {"KOLOVIBE_ENV": "test"}):
            os.environ.pop(policy.POLICY_ENV, None)
            os.environ.pop(completion_notice.COPY_ENV, None)
            self.complete()
        self.assertFalse(ErasureCompletionNotice.objects.exists())

    def test_nothing_is_queued_with_the_flag_off_or_without_copy(self):
        settings = Configured(self, completion_notice_delivery_enabled=False)
        self.complete()
        self.assertFalse(ErasureCompletionNotice.objects.exists())
        settings.write_policy(completion_notice_delivery_enabled=True)
        settings.write_copy("{}")
        self.assertIsNone(completion_notice.enabled_copy())

    def test_the_address_is_kept_for_the_notice_only_and_cleared_once_it_is_sent(self):
        Configured(self)
        self.complete()
        notice = ErasureCompletionNotice.objects.get(request=self.deletion)
        self.assertEqual((notice.address, notice.copy_id, notice.copy_version, notice.state),
                         (self.address, "deletion-complete", 1, "queued"))
        self.assertTrue(Account.objects.get(pk=self.person.pk).email.startswith("erased-"),
                        "the account itself is de-identified in the same transaction")
        email = Email()
        self.assertEqual(completion_notice.dispatch_due(Providers(email)), {"sent": 1})
        self.assertEqual(email.sent, [(self.address, COPY["subject"], COPY["body"])])
        notice.refresh_from_db()
        self.assertEqual((notice.state, notice.address, notice.attempts), ("sent", "", 1))
        self.assertEqual(completion_notice.dispatch_due(Providers(email)), {}, "sent exactly once")
        self.assertEqual(self.kinds(), ["account.privacy_completion_notice_queued",
                                        "account.privacy_completion_notice_sent"])

    def test_queueing_again_for_the_same_request_changes_nothing(self):
        Configured(self)
        self.complete()
        account = Account(email="other@example.test", email_verified_at=timezone.now())
        with transaction.atomic():
            completion_notice.queue(self.deletion, account)
        self.assertEqual(ErasureCompletionNotice.objects.get().address, self.address)
        self.assertEqual(self.kinds(), ["account.privacy_completion_notice_queued"])

    def test_an_unverified_address_gets_no_notice(self):
        Configured(self)
        Account.objects.filter(pk=self.person.pk).update(email_verified_at=None)
        self.complete()
        self.assertFalse(ErasureCompletionNotice.objects.exists())

    def test_a_transient_failure_retries_and_the_last_failure_clears_the_address(self):
        Configured(self)
        self.complete()
        email = Email("transient")
        self.assertEqual(completion_notice.dispatch_due(Providers(email)), {"queued": 1})
        notice = ErasureCompletionNotice.objects.get()
        self.assertEqual((notice.state, notice.address, notice.reason), ("queued", self.address, "provider_unavailable"))
        ErasureCompletionNotice.objects.update(attempts=completion_notice.MAX_DELIVERY_ATTEMPTS - 1,
                                               next_attempt_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(completion_notice.dispatch_due(Providers(Email("transient"))), {"failed": 1})
        notice.refresh_from_db()
        self.assertEqual((notice.state, notice.address), ("failed", ""))

    def test_changed_copy_or_disabled_delivery_withholds_the_notice_and_clears_the_address(self):
        for change in ("copy", "flag"):
            with self.subTest(change=change):
                ErasureCompletionNotice.objects.all().delete()
                settings = Configured(self)
                with transaction.atomic():
                    completion_notice.queue(self.deletion, Account.objects.get(pk=self.person.pk))
                if change == "copy":
                    settings.write_copy(COPY | {"version": 2})
                else:
                    settings.write_policy(completion_notice_delivery_enabled=False)
                email = Email()
                self.assertEqual(completion_notice.dispatch_due(Providers(email)), {"withheld": 1})
                self.assertEqual(email.sent, [], "no other or unapproved copy is ever sent")
                notice = ErasureCompletionNotice.objects.get()
                self.assertEqual((notice.state, notice.address), ("withheld", ""))

    def test_the_null_provider_leaves_the_notice_queued(self):
        Configured(self)
        self.complete()
        null = Email()
        null.name = "null"
        self.assertEqual(completion_notice.dispatch_due(Providers(null)), {})
        self.assertEqual(ErasureCompletionNotice.objects.get().state, "queued")

    def test_the_database_refuses_a_finished_notice_that_still_holds_an_address(self):
        Configured(self)
        self.complete()
        with self.assertRaises(IntegrityError), transaction.atomic():
            ErasureCompletionNotice.objects.update(state="sent")
