import json
import os
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from django.test import SimpleTestCase

from service import privacy_lifecycle_policy, privacy_recovery_rules
from service.models import PrivacyRequest


NOW = datetime(2026, 12, 5, 18, 0, tzinfo=timezone.utc)
OWNER_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
OTHER_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")
REQUEST_ID = uuid.UUID("33333333-3333-4333-8333-333333333333")


def configured_policy(**overrides):
    value = {
        "policy_id": "synthetic-local",
        "lifecycle_enabled": True,
        "recovery_window_days": 30,
        "permanent_erasure_enabled": False,
        "scheduled_purge_enabled": False,
        "backup_expiry_enabled": False,
        "production_enforcement": False,
        "completion_notice_delivery_enabled": False,
    }
    value.update(overrides)
    return privacy_lifecycle_policy.parse(json.dumps(value))


def plan(**overrides):
    values = {
        "authenticated_account_id": OWNER_ID,
        "request_account_id": OWNER_ID,
        "request_kind": PrivacyRequest.Kind.DELETION,
        "request_status": PrivacyRequest.Status.RECEIVED,
        "decline_code": "",
        "request_id": REQUEST_ID,
        "deactivation_request_id": REQUEST_ID,
        "request_created_at": NOW - timedelta(days=1),
        "lifecycle_policy_id": "synthetic-local",
        "lifecycle_started_at": NOW - timedelta(days=1),
        "now": NOW,
        "policy": configured_policy(),
    }
    values.update(overrides)
    return privacy_recovery_rules.plan_owner_recovery(**values)


class PrivacyRecoveryRulesTests(SimpleTestCase):
    def test_owner_recovery_returns_existing_withdrawn_state_without_side_effects(self):
        decision = plan()
        self.assertTrue(decision.allowed)
        self.assertFalse(hasattr(decision, "account_is_active"))
        self.assertEqual(decision.request_status, PrivacyRequest.Status.DECLINED)
        self.assertEqual(decision.decline_code, PrivacyRequest.Decline.WITHDRAWN)
        self.assertEqual(decision.reason, "")

    def test_request_created_in_the_future_is_refused(self):
        decision = plan(request_created_at=NOW + timedelta(days=1))
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "invalid_request_time")

    def test_invalid_in_memory_policy_is_refused(self):
        invalid_policy = privacy_lifecycle_policy.Policy(
            lifecycle_enabled=True,
            recovery_window_days=True,
            production_enforcement=True,
        )
        decision = plan(request_created_at=NOW, policy=invalid_policy)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "policy_refused")

    def test_in_memory_policy_rejects_boolean_recovery_window(self):
        invalid_policy = privacy_lifecycle_policy.Policy(
            policy_id="synthetic-local",
            lifecycle_enabled=True,
            recovery_window_days=True,
        )
        decision = plan(policy=invalid_policy)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "policy_refused")

    def test_in_memory_policy_cannot_enable_production_enforcement(self):
        invalid_policy = privacy_lifecycle_policy.Policy(
            policy_id="synthetic-local",
            lifecycle_enabled=True,
            recovery_window_days=30,
            production_enforcement=True,
        )
        decision = plan(policy=invalid_policy)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "policy_refused")

    def test_authenticated_non_owner_is_refused(self):
        decision = plan(authenticated_account_id=OTHER_ID)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "owner_mismatch")

    def test_in_review_request_is_recoverable(self):
        decision = plan(request_status=PrivacyRequest.Status.IN_REVIEW)
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.request_status, PrivacyRequest.Status.DECLINED)
        self.assertEqual(decision.decline_code, PrivacyRequest.Decline.WITHDRAWN)

    def test_only_deletion_requests_are_recoverable(self):
        decision = plan(request_kind=PrivacyRequest.Kind.ACCESS)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "not_a_deletion_request")

    def test_only_a_started_lifecycle_with_the_current_policy_is_recoverable(self):
        for fields in (
            {"lifecycle_policy_id": ""},
            {"lifecycle_started_at": None},
            {"lifecycle_policy_id": "older-policy"},
        ):
            with self.subTest(fields=fields):
                decision = plan(**fields)
                self.assertFalse(decision.allowed)
                self.assertIn(decision.reason, {"lifecycle_not_started", "policy_revision_mismatch"})

    def test_only_the_request_that_deactivated_the_account_can_restore_it(self):
        decision = plan(deactivation_request_id=uuid.uuid4())
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "deactivation_provenance_mismatch")

    def test_only_received_or_in_review_requests_are_recoverable(self):
        for state in (PrivacyRequest.Status.PROCESSING, PrivacyRequest.Status.COMPLETED,
                      PrivacyRequest.Status.DECLINED):
            with self.subTest(state=state):
                decision = plan(request_status=state)
                self.assertFalse(decision.allowed)
                self.assertEqual(decision.reason, "request_not_recoverable")

    def test_replayed_withdrawal_is_refused(self):
        decision = plan(request_status=PrivacyRequest.Status.DECLINED,
                        decline_code=PrivacyRequest.Decline.WITHDRAWN)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "recovery_replayed")

    def test_expired_and_boundary_recovery_attempts_are_refused(self):
        policy = configured_policy()
        created_at = NOW - timedelta(days=30)
        for attempt_time in (NOW, NOW + timedelta(microseconds=1)):
            with self.subTest(attempt_time=attempt_time):
                decision = plan(request_created_at=created_at, now=attempt_time, policy=policy)
                self.assertFalse(decision.allowed)
                self.assertEqual(decision.reason, "policy_refused")

    def test_recovery_immediately_before_configured_expiry_is_allowed(self):
        policy = configured_policy()
        created_at = NOW - timedelta(days=30)
        decision = plan(
            request_created_at=created_at,
            now=created_at + timedelta(days=30) - timedelta(microseconds=1),
            policy=policy,
        )
        self.assertTrue(decision.allowed)

    def test_missing_policy_fails_closed_without_a_recovery_window_fallback(self):
        with patch.dict(os.environ, {"KOLOVIBE_ENV": "local"}, clear=True):
            decision = plan(policy=None)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "policy_refused")
        with self.assertRaises(privacy_lifecycle_policy.InvalidPolicy):
            privacy_lifecycle_policy.parse(json.dumps({
                "policy_id": "synthetic-local",
                "lifecycle_enabled": True,
                "permanent_erasure_enabled": False,
                "scheduled_purge_enabled": False,
                "backup_expiry_enabled": False,
                "production_enforcement": False,
                "completion_notice_delivery_enabled": False,
            }))

    def test_invalid_runtime_policy_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "privacy-policy.json")
            with open(path, "w", encoding="utf-8") as file:
                file.write("{")
            with patch.dict(os.environ, {
                "KOLOVIBE_ENV": "local",
                privacy_lifecycle_policy.POLICY_ENV: path,
            }, clear=True):
                decision = plan(policy=None)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "policy_refused")

    def test_naive_or_invalid_timestamps_are_refused(self):
        for created_at, now in ((NOW.replace(tzinfo=None), NOW), (NOW, NOW.replace(tzinfo=None))):
            with self.subTest(created_at=created_at, now=now):
                decision = plan(request_created_at=created_at, now=now)
                self.assertFalse(decision.allowed)
                self.assertEqual(decision.reason, "invalid_request_time")
