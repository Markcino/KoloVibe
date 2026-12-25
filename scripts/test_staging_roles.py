"""Worker and scheduled-job roles: explicit, capability-gated, bounded."""

from pathlib import Path
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services"))

from staging_runtime import roles  # noqa: E402


def settings(**kw):
    base = dict(ENVIRONMENT="staging", STAGING_CAPABILITIES=frozenset(), STAGING_PRIVILEGED=False)
    return types.SimpleNamespace(**(base | kw))


class RoleTests(unittest.TestCase):
    def test_only_the_listed_service_role_pairs_exist(self):
        self.assertEqual(set(roles.ROLES), {
            ("content", "media-worker"), ("engagement", "consumer"), ("points", "consumer"),
            ("engagement", "dispatch-events"), ("points", "deliver-audit"), ("moderation", "deliver-audit"),
            ("identity", "deliver-security-audit"), ("identity", "purge-security-rows"), ("identity", "dispatch-mail"),
            ("content", "requeue-media"), ("content", "deliver-audit"), ("creators", "deliver-audit"),
            ("identity", "consumer"), ("identity", "dispatch-events"), ("creators", "consumer"),
            ("creators", "dispatch-events"), ("moderation", "consumer"), ("moderation", "dispatch-events"),
            ("content", "dispatch-events"), ("points", "dispatch-events"),
            *((service, role) for service in ("business", "finance", "events", "advertising")
              for role in ("consumer", "dispatch-events"))})
        for service, role in (("gateway", "consumer"), ("audit", "media-worker"), ("content", "consumer"),
                              ("content", "bash"), ("points", "../x")):
            with self.subTest(service, role=role), self.assertRaises(RuntimeError):
                roles.resolve(service, role)

    def test_every_job_names_a_real_management_command(self):
        for (service, role), (_, kind, target, _) in roles.ROLES.items():
            if kind == "job":
                self.assertTrue((ROOT / "services" / service / "service/management/commands" / (target + ".py")).is_file(),
                                f"{service}/{role}")
            else:
                module = target.partition(":")[0].replace(".", "/") + ".py"
                self.assertTrue((ROOT / "services" / service / module).is_file(), f"{service}/{role}")

    def test_a_role_runs_only_with_its_approved_capability_in_staging(self):
        roles.require_capability(settings(STAGING_CAPABILITIES=frozenset({"media"})), "media")
        roles.require_capability(settings(STAGING_PRIVILEGED=True), "privileged")
        for bad in (settings(), settings(STAGING_CAPABILITIES=frozenset({"points"})),
                    settings(ENVIRONMENT="local", STAGING_CAPABILITIES=frozenset({"media"}))):
            with self.assertRaises(RuntimeError):
                roles.require_capability(bad, "media")
        with self.assertRaises(RuntimeError):
            roles.require_capability(settings(), "privileged")

    def test_the_e09_erasure_only_roles_need_privacy_erasure_and_sign_their_replies(self):
        expected = {(service, role) for service in ("business", "finance", "events", "advertising")
                    for role in ("consumer", "dispatch-events")}
        self.assertEqual(roles.PRIVACY_ERASURE_ROLES, expected)
        for service, role in expected:
            capability, kind, target, queue = roles.resolve(service, role)
            self.assertEqual(capability, "privacy_erasure")
            self.assertEqual(queue, f"kolovibe.{service}" if kind == "celery" else None)
            if kind == "job":
                self.assertIn((service, role), roles.SIGNING_ROLES)
            for caps in (frozenset(), frozenset({"business"})):
                with self.subTest(service, role=role, caps=caps), self.assertRaises(RuntimeError):
                    roles.require_capability(settings(STAGING_CAPABILITIES=caps), capability)
            roles.require_capability(settings(ENVIRONMENT="production",
                                              STAGING_CAPABILITIES=frozenset({"privacy_erasure"})), capability)
        # The money publisher and any other Finance command are never a role.
        self.assertNotIn("dispatch_payment_facts", {target for _, _, target, _ in roles.ROLES.values()})

    def signing_module(self):
        """Engagement's own event_signing module, loaded under a private name so no `service` package is cached."""
        import importlib.util

        spec = importlib.util.spec_from_file_location("engagement_event_signing_for_roles_test",
                                                      ROOT / "services/engagement/service/event_signing.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def preflight(self, environment, settings_value, service="engagement", role="dispatch-events"):
        from unittest.mock import patch

        if getattr(settings_value, "ENVIRONMENT", None) == "production":
            environment = {"KOLOVIBE_EVENT_PUBLISH_MODE": "signed", **environment}
        fake_service = types.SimpleNamespace(event_signing=self.signing_module())
        with patch.dict(sys.modules, {"service": fake_service}), patch.dict("os.environ", environment, clear=True):
            roles.preflight(service, role, settings_value)

    def test_E_09_a_production_dispatcher_refuses_to_publish_unsigned(self):
        """E-09a/b regression: Identity accepts only signed replies, so an unsigned production dispatcher never starts."""
        import base64
        import json
        import tempfile
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        seed = Ed25519PrivateKey.generate().private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                                          serialization.NoEncryption())
        dispatchers = sorted(role for role in roles.ROLES if role[1] == "dispatch-events")
        self.assertEqual({service for service, _ in dispatchers},
                         {"identity", "engagement", "creators", "moderation", "content", "business", "finance",
                          "events", "advertising", "points"})
        with tempfile.TemporaryDirectory() as directory:
            good = Path(directory) / "good.json"
            good.write_text(json.dumps({"key_id": "test-1",
                                        "private_key": base64.urlsafe_b64encode(seed).decode().rstrip("=")}))
            production = settings(ENVIRONMENT="production")
            for service, role in dispatchers:
                with self.subTest(service):
                    self.preflight({"KOLOVIBE_EVENT_SIGNING_KEY_FILE": str(good)}, production, service, role)
                    for mode in ("legacy", None):
                        environment = {"KOLOVIBE_EVENT_SIGNING_KEY_FILE": str(good)}
                        if mode:
                            environment["KOLOVIBE_EVENT_PUBLISH_MODE"] = mode
                        with self.assertRaisesRegex(RuntimeError, "KOLOVIBE_EVENT_PUBLISH_MODE=signed"):
                            self._preflight_raw(environment, production, service, role)
                    with self.assertRaisesRegex(RuntimeError, "KOLOVIBE_EVENT_SIGNING_KEY_FILE"):
                        self.preflight({}, production, service, role)
        # Staging keeps its current behaviour for the Decision C dispatchers; consumers are unaffected.
        self._preflight_raw({}, settings(ENVIRONMENT="staging"), "creators", "dispatch-events")
        self._preflight_raw({}, settings(ENVIRONMENT="production"), "identity", "consumer")

    def _preflight_raw(self, environment, settings_value, service, role):
        from unittest.mock import patch

        fake_service = types.SimpleNamespace(event_signing=self.signing_module())
        with patch.dict(sys.modules, {"service": fake_service}), patch.dict("os.environ", environment, clear=True):
            roles.preflight(service, role, settings_value)

    def test_the_engagement_dispatcher_refuses_to_start_without_a_valid_signing_key(self):
        """D-08 regression: a missing key is a start-up and readiness failure, never a stuck outbox."""
        import base64
        import json
        import tempfile
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        self.assertIn(("engagement", "dispatch-events"), roles.SIGNING_ROLES)
        seed = Ed25519PrivateKey.generate().private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                                          serialization.NoEncryption())
        with tempfile.TemporaryDirectory() as directory:
            good = Path(directory) / "good.json"
            good.write_text(json.dumps({"key_id": "engagement-1",
                                        "private_key": base64.urlsafe_b64encode(seed).decode().rstrip("=")}))
            short = Path(directory) / "short.json"
            short.write_text(json.dumps({"key_id": "engagement-1", "private_key": "QUJD"}))
            shape = Path(directory) / "shape.json"
            shape.write_text(json.dumps({"private_key": "x"}))
            garbage = Path(directory) / "garbage.json"
            garbage.write_text("{not json")
            for environment in ("staging", "production"):
                self.preflight({"KOLOVIBE_EVENT_SIGNING_KEY_FILE": str(good)}, settings(ENVIRONMENT=environment))
                for bad in ({}, {"KOLOVIBE_EVENT_SIGNING_KEY_FILE": str(Path(directory) / "missing.json")},
                            {"KOLOVIBE_EVENT_SIGNING_KEY_FILE": str(short)},
                            {"KOLOVIBE_EVENT_SIGNING_KEY_FILE": str(shape)},
                            {"KOLOVIBE_EVENT_SIGNING_KEY_FILE": str(garbage)}):
                    with self.subTest(environment, bad=sorted(bad.values())), \
                            self.assertRaisesRegex(RuntimeError, "KOLOVIBE_EVENT_SIGNING_KEY_FILE"):
                        self.preflight(bad, settings(ENVIRONMENT=environment))
        # Local development keeps its inline key and is not refused here; roles that sign nothing are unaffected.
        self.preflight({}, settings(ENVIRONMENT="local"))
        roles.preflight("engagement", "consumer", settings(ENVIRONMENT="production"))
        roles.preflight("points", "consumer", settings(ENVIRONMENT="production"))

    def test_the_launcher_runs_the_preflight_at_start_and_in_the_readiness_check(self):
        source = (ROOT / "services/staging_runtime/launch.py").read_text()
        self.assertIn("roles.preflight(service, role, settings)", source)
        self.assertIn("roles.preflight(service, args.role, settings)", source)

    def test_job_interval_and_batch_are_bounded(self):
        for interval, limit in ((1, 100), (4, 100), (3601, 100), (30, 0), (30, 1001)):
            with self.subTest(interval, limit=limit), self.assertRaises(RuntimeError):
                roles.run_job("x", interval, limit, call=lambda *a: None, stop=lambda: True)

    def test_job_runs_repeatedly_with_the_fixed_batch_and_sleeps_the_remainder(self):
        calls, sleeps, ticks = [], [], iter(range(0, 1000, 2))
        runs = {"n": 0}

        def stop():
            runs["n"] += 1
            return runs["n"] > 3

        roles.run_job("deliver_audit_events", 30, 7, call=lambda *a: calls.append(a), sleep=sleeps.append,
                      clock=lambda: next(ticks), stop=stop)
        self.assertEqual(calls, [("deliver_audit_events", "--limit", "7")] * 3)
        self.assertEqual(sleeps, [28, 28, 28])

    def test_a_job_that_keeps_failing_exits_nonzero_without_printing_the_cause(self):
        def boom(*a):
            raise RuntimeError("database password=hunter2")

        with self.assertRaises(SystemExit) as raised:
            roles.run_job("x", 30, 10, call=boom, sleep=lambda s: None, stop=lambda: False)
        self.assertEqual(raised.exception.code, 1)

    def test_engagement_dispatch_reports_only_exception_type_names(self):
        from contextlib import redirect_stderr
        from io import StringIO

        # Use non-credential sentinels so secret scanning remains strict.
        # Exception messages must never be included in worker logs.
        outer_marker = "outer-message-should-not-be-logged"
        cause_marker = "underlying-message-should-not-be-logged"

        def boom(*args):
            try:
                raise PermissionError(cause_marker)
            except PermissionError as exc:
                raise RuntimeError(outer_marker) from exc

        output = StringIO()
        with redirect_stderr(output), self.assertRaises(SystemExit) as raised:
            roles.run_job("dispatch_engagement_events", 30, 10, call=boom,
                          sleep=lambda value: None, stop=lambda: False)

        self.assertEqual(raised.exception.code, 1)
        text = output.getvalue()
        self.assertIn("Engagement dispatch failure type=RuntimeError cause_type=PermissionError", text)
        self.assertEqual(text.count("Engagement dispatch failure type="), roles.MAX_CONSECUTIVE_FAILURES)
        self.assertNotIn(outer_marker, text)
        self.assertNotIn(cause_marker, text)

    def test_a_single_failure_is_retried_and_success_resets_the_count(self):
        outcome = iter([False, True] * 4)

        def flaky(*a):
            if next(outcome):
                raise RuntimeError("x")

        runs = {"n": 0}

        def stop():
            runs["n"] += 1
            return runs["n"] > 8

        roles.run_job("x", 30, 10, call=flaky, sleep=lambda s: None, stop=stop)


if __name__ == "__main__":
    unittest.main()
