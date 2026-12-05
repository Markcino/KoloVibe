import json
import os
import tempfile
from datetime import datetime, timezone
from unittest.mock import patch

from django.test import SimpleTestCase

from service import privacy_lifecycle_policy as policy


def valid_policy(**overrides):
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
    return value


class PrivacyLifecyclePolicyTests(SimpleTestCase):
    def test_missing_policy_is_closed_for_all_sensitive_controls(self):
        with patch.dict(os.environ, {}, clear=True):
            current = policy.current()
        self.assertEqual(current, policy.CLOSED)
        with self.assertRaises(policy.PolicyRefused):
            policy.require_lifecycle(current)
        with self.assertRaises(policy.PolicyRefused):
            policy.require_scheduled_purge(current)
        with self.assertRaises(policy.PolicyRefused):
            policy.require_backup_expiry(current)
        with self.assertRaises(policy.PolicyRefused):
            policy.require_completion_notice_delivery(current)

    def test_configured_reversible_lifecycle_has_no_destructive_defaults(self):
        parsed = policy.parse(json.dumps(valid_policy()))
        self.assertTrue(parsed.lifecycle_enabled)
        self.assertEqual(parsed.recovery_window_days, 30)
        self.assertFalse(parsed.permanent_erasure_enabled)
        self.assertFalse(parsed.scheduled_purge_enabled)
        self.assertFalse(parsed.backup_expiry_enabled)
        self.assertFalse(parsed.production_enforcement)
        self.assertFalse(parsed.completion_notice_delivery_enabled)

    def test_recovery_deadline_uses_only_the_configured_window(self):
        parsed = policy.parse(json.dumps(valid_policy()))
        started = datetime(2026, 12, 1, tzinfo=timezone.utc)
        self.assertEqual(policy.recovery_deadline(started, parsed),
                         datetime(2026, 12, 31, tzinfo=timezone.utc))
        self.assertEqual(policy.require_recovery(started, datetime(2026, 12, 30, tzinfo=timezone.utc), parsed),
                         datetime(2026, 12, 31, tzinfo=timezone.utc))
        with self.assertRaisesRegex(policy.PolicyRefused, "expired"):
            policy.require_recovery(started, datetime(2026, 12, 31, tzinfo=timezone.utc), parsed)

    def test_invalid_or_incomplete_policy_is_rejected(self):
        malformed = ["{}", json.dumps(valid_policy(recovery_window_days=True)),
                     json.dumps({**valid_policy(), "unexpected": True})]
        for field in ("permanent_erasure_enabled", "scheduled_purge_enabled", "backup_expiry_enabled",
                      "production_enforcement", "completion_notice_delivery_enabled"):
            # Approval-shaped booleans in arbitrary JSON are deliberately not part of this policy schema.
            malformed.append(json.dumps(valid_policy(
                **{field: True, "legal_review_approved": True, "owner_policy_approved": True})))
        for document in malformed:
            with self.subTest(document=document), self.assertRaises(policy.InvalidPolicy):
                policy.parse(document)

    def test_missing_file_and_invalid_file_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "privacy-policy.json")
            with patch.dict(os.environ, {policy.POLICY_ENV: path}):
                self.assertEqual(policy.current(), policy.CLOSED)
                with open(path, "w", encoding="utf-8") as file:
                    file.write("{")
                self.assertEqual(policy.current(), policy.CLOSED)

    def test_destructive_guards_cannot_be_bypassed_with_an_in_memory_policy(self):
        configured = policy.Policy(
            lifecycle_enabled=True,
            recovery_window_days=30,
            permanent_erasure_enabled=True,
            scheduled_purge_enabled=True,
            backup_expiry_enabled=True,
            production_enforcement=True,
            completion_notice_delivery_enabled=True,
        )
        for guard in (policy.require_permanent_erasure, policy.require_scheduled_purge,
                      policy.require_backup_expiry, policy.require_completion_notice_delivery):
            with self.subTest(guard=guard.__name__), self.assertRaises(policy.PolicyRefused):
                guard(configured)

    def test_completion_copy_identifier_is_not_an_approval_registry(self):
        document = json.dumps({**valid_policy(), "completion_notice_copy_id": "made-up-copy"})
        with self.assertRaises(policy.InvalidPolicy):
            policy.parse(document)

    def test_lifecycle_flag_alone_does_not_enable_staging_or_production(self):
        configured = policy.parse(json.dumps(valid_policy()))
        for environment in ("staging", "production", "prod", ""):
            with self.subTest(environment=environment), patch.dict(
                    os.environ, {"KOLOVIBE_ENV": environment}, clear=False):
                with self.assertRaisesRegex(policy.PolicyRefused, "local/test"):
                    policy.require_lifecycle(configured)

    def test_lifecycle_can_be_enabled_only_in_local_test_environment(self):
        configured = policy.parse(json.dumps(valid_policy()))
        with patch.dict(os.environ, {"KOLOVIBE_ENV": "local"}):
            self.assertIs(policy.require_lifecycle(configured), configured)
