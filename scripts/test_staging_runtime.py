"""Fail-closed staging configuration and deployment candidate regression tests."""

import copy
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts.validate_staging_stack import ROOT, SERVICES, load_stack, validate

sys.path.insert(0, str(ROOT / "services"))
from staging_runtime import configure, database_options, json_file, secret
import staging_runtime


class StagingConfigurationTests(unittest.TestCase):
    def test_secrets_require_owner_only_nonempty_files(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "key"
            path.touch(mode=0o600)
            path.write_text(secrets.token_urlsafe(48))
            with patch.dict(os.environ, {"TEST_KEY_FILE": str(path)}, clear=True):
                self.assertGreaterEqual(len(secret("TEST_KEY_FILE")), 32)
                path.chmod(0o644)
                with self.assertRaisesRegex(RuntimeError, "owner-only"):
                    secret("TEST_KEY_FILE")
                path.chmod(0o600)
                path.write_text("")
                with self.assertRaisesRegex(RuntimeError, "Empty"):
                    secret("TEST_KEY_FILE")

    def test_missing_secret_does_not_fall_back_to_environment_value(self):
        with patch.dict(os.environ, {"DJANGO_SECRET_KEY": secrets.token_urlsafe(48)}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "Missing"):
                secret("DJANGO_SECRET_KEY_FILE")

    def test_json_object_is_required(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config"
            for value in ("broken", "[]", '"not-an-object"'):
                path.write_text(value)
                with patch.dict(os.environ, {"CONFIG": str(path)}, clear=True):
                    with self.assertRaises(RuntimeError):
                        json_file("CONFIG")

    def test_wrong_service_debug_hosts_and_sqlite_are_rejected(self):
        settings = {"KOLOVIBE_SERVICE_NAME": "content",
                    "DATABASES": {"default": {"ENGINE": "django.db.backends.sqlite3"}}}
        environment = {"KOLOVIBE_SERVICE_NAME": "content", "KOLOVIBE_ALLOWED_HOSTS": "content"}
        for changes in ({"KOLOVIBE_SERVICE_NAME": "identity"}, {"DJANGO_DEBUG": "1"},
                        {"KOLOVIBE_ALLOWED_HOSTS": "*"}, {"KOLOVIBE_ALLOWED_HOSTS": "testserver"},
                        {"KOLOVIBE_ALLOWED_HOSTS": "content:8000"}, {}):
            with patch.dict(os.environ, dict(environment, **changes), clear=True):
                with self.assertRaises(RuntimeError):
                    configure(copy.deepcopy(settings))

    def test_mutating_caller_keys_after_startup_is_not_cached(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "callers"
            path.touch(mode=0o600)
            with patch.dict(os.environ, {"CALLERS": str(path)}, clear=True):
                old, new = secrets.token_urlsafe(48), secrets.token_urlsafe(48)
                path.write_text(json.dumps({"gateway": old}))
                self.assertEqual(json_file("CALLERS", private=True)["gateway"], old)
                path.write_text(json.dumps({"gateway": new}))
                self.assertEqual(json_file("CALLERS", private=True)["gateway"], new)


class ProductionProfileGuardTests(unittest.TestCase):
    """B-1: production reuses the staging controls and refuses development-only inputs before reading anything."""

    def test_local_only_flags_and_inline_credentials_are_refused_by_name(self):
        for name in ("KOLOVIBE_LOCAL_FINANCE_ENABLED", "KOLOVIBE_LOCAL_ADVERTISING_ENABLED", "KOLOVIBE_LOCAL_X",
                     "DJANGO_SECRET_KEY", "KOLOVIBE_RABBITMQ_URL", "KOLOVIBE_CALLER_GATEWAY_KEY"):
            with self.subTest(name), self.assertRaisesRegex(RuntimeError, name):
                staging_runtime.production_guard({name: "0"})
        staging_runtime.production_guard({"KOLOVIBE_RABBITMQ_URL_FILE": "/run/secrets/x", "KOLOVIBE_ENV": "production"})

    def test_configure_runs_the_guard_first_in_production_only(self):
        settings = {"KOLOVIBE_SERVICE_NAME": "finance", "ENVIRONMENT": "production"}
        with patch.dict(os.environ, {"KOLOVIBE_LOCAL_FINANCE_ENABLED": "1"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "local-only"):
                configure(dict(settings))
            with self.assertRaisesRegex(RuntimeError, "Missing"):  # staging keeps its old behaviour
                configure(dict(settings, ENVIRONMENT="staging"))

    def test_money_and_advertising_stay_closed(self):
        caps = frozenset()
        staging_runtime.production_closed({"KOLOVIBE_SERVICE_NAME": "gateway"}, caps)
        for switch in staging_runtime.MONEY_AND_ADVERTISING_SWITCHES:
            with self.subTest(switch), self.assertRaisesRegex(RuntimeError, "money and advertising"):
                staging_runtime.production_closed({"KOLOVIBE_SERVICE_NAME": "gateway", switch: True}, caps)
        with self.assertRaisesRegex(RuntimeError, "money and advertising"):
            staging_runtime.production_closed({"KOLOVIBE_SERVICE_NAME": "finance"}, frozenset({"media"}))
        from staging_runtime import capabilities
        with patch.dict(capabilities.APPLICABLE, {"advertising": frozenset({"media"})}):
            with self.assertRaisesRegex(RuntimeError, "money and advertising"):
                staging_runtime.production_closed({"KOLOVIBE_SERVICE_NAME": "gateway"}, caps)

    def test_money_and_advertising_may_carry_only_the_erasure_worker_capability(self):
        # E-09: `privacy_erasure` opens no route; anything beside it stays refused.
        for service in staging_runtime.MONEY_AND_ADVERTISING_SERVICES:
            with self.subTest(service):
                staging_runtime.production_closed({"KOLOVIBE_SERVICE_NAME": service}, frozenset({"privacy_erasure"}))
                with self.assertRaisesRegex(RuntimeError, "money and advertising"):
                    staging_runtime.production_closed({"KOLOVIBE_SERVICE_NAME": service},
                                                      frozenset({"privacy_erasure", "business"}))

    def test_production_secret_key_needs_fifty_characters(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "key"
            path.touch(mode=0o600)
            path.write_text("k" + secrets.token_hex(24))  # 49 characters
            with patch.dict(os.environ, {"DJANGO_SECRET_KEY_FILE": str(path)}, clear=True):
                self.assertEqual(len(staging_runtime.django_secret_key("staging")), 49)
                with self.assertRaisesRegex(RuntimeError, "50"):
                    staging_runtime.django_secret_key("production")


class DatabaseOptionsTests(unittest.TestCase):
    """D11-002: only the migration job may act as the role that owns a service's tables."""

    def test_a_runtime_connection_only_sets_the_schema(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("KOLOVIBE_DB_MIGRATION_ROLE", None)
            self.assertEqual(database_options("points"), "-c search_path=points")

    def test_the_migration_job_acts_as_its_own_schema_owner_and_no_other(self):
        with patch.dict(os.environ, {"KOLOVIBE_DB_MIGRATION_ROLE": "kolovibe_points"}):
            self.assertEqual(database_options("points"), "-c search_path=points -c role=kolovibe_points")
            with self.assertRaises(RuntimeError):
                database_options("audit")  # another service's owner role is refused

    def test_an_injected_or_unknown_role_is_refused(self):
        for bad in ("postgres", "kolovibe_points_rt", "kolovibe_points -c search_path=public", "kolovibe_points\n", "KOLOVIBE_POINTS"):
            with patch.dict(os.environ, {"KOLOVIBE_DB_MIGRATION_ROLE": bad}):
                with self.assertRaises(RuntimeError, msg=bad):
                    database_options("points")


class StagingManifestTests(unittest.TestCase):
    def setUp(self):
        self.environment = {
            "STAGING_DB_NAME": "fixture", "STAGING_DB_HOST": "db.example.test",
            "STAGING_PRIVATE_NETWORK": "fixture-private", "GATEWAY_HOSTS": "gateway",
            **{name.upper() + "_DB_USER": "runtime_" + name
               for name in SERVICES},
            "KOLOVIBE_IMAGE": "ghcr.io/markcino/kolovibe/services@sha256:" + "a" * 64,
            "API_MEMORY_LIMIT": "128M", "API_MEMORY_RESERVATION": "64M",
            "RABBITMQ_DHI_IMAGE": "dhi.io/rabbitmq@sha256:" + "b" * 64,
            "RABBITMQ_MEMORY_LIMIT": "128M",
        }
        self.stack = load_stack(ROOT / "infra/swarm/staging.yml", self.environment)

    def test_reviewed_candidate_shape(self):
        validate(self.stack)
        self.assertEqual(set(self.stack["services"]), SERVICES | {"rabbitmq"})
        self.assertIn("business", self.stack["services"])
        self.assertEqual(
            self.stack["services"]["gateway"]["deploy"]["placement"]["constraints"],
            ["node.labels.kolovibe.workloads == true"])
        for service in SERVICES:
            self.assertNotIn("KOLOVIBE_STAGING_CAPABILITIES", self.stack["services"][service]["environment"])
        self.assertFalse((ROOT / "infra/rabbitmq/stack.yml").exists())
        self.assertEqual(sorted(str(path.relative_to(ROOT / "infra")) for path in
                                (ROOT / "infra").rglob("*.yml")),
                         ["observability/stack.logs.yml", "observability/stack.traces.yml", "observability/stack.yml",
                          "production/stack/data-relay.yml", "production/stack/migrations.yml",
                      "production/stack/production.yml",
                          "swarm/staging-aws.yml", "swarm/staging.yml", "swarm/web-aws.yml"])
        # Oracle candidate + AWS R1 workers + VM2 web; the proposed production collector stack with its two
        # off-by-default overrides (scripts/test_observability.py); the production stacks (own validator).

    def test_every_api_service_drops_all_capabilities(self):
        """SEC-08: the Oracle candidate matches the AWS stacks' capability hardening."""
        for service in SERVICES:
            self.assertEqual(self.stack["services"][service]["cap_drop"], ["ALL"], service)
            self.assertEqual(self.stack["services"][service]["security_opt"], ["no-new-privileges:true"], service)
            for key, value in (("cap_drop", None), ("cap_drop", ["NET_RAW"]), ("security_opt", None)):
                stack = copy.deepcopy(self.stack)
                if value is None:
                    del stack["services"][service][key]
                else:
                    stack["services"][service][key] = value
                with self.assertRaises(ValueError):
                    validate(stack)

    def test_memory_activation_and_cross_service_secrets_are_rejected(self):
        for service in SERVICES:
            stack = copy.deepcopy(self.stack)
            stack["services"][service]["deploy"]["replicas"] = 1
            with self.assertRaises(ValueError):
                validate(stack)
            stack = copy.deepcopy(self.stack)
            stack["services"][service]["secrets"][0]["source"] = "other_django"
            with self.assertRaises(ValueError):
                validate(stack)
        for changes in ({"limits": {"memory": "0"}},
                        {"reservations": {"memory": "256M"}}):
            stack = copy.deepcopy(self.stack)
            stack["services"]["gateway"]["deploy"]["resources"].update(changes)
            with self.assertRaises(ValueError):
                validate(stack)

    def test_worker_only_placement_cannot_be_removed_or_redirected(self):
        expected = ["node.labels.kolovibe.workloads == true"]
        for service in SERVICES:
            self.assertEqual(
                self.stack["services"][service]["deploy"]["placement"]["constraints"],
                expected)
            for constraints in ([], ["node.role == manager"],
                                ["node.labels.kolovibe.workloads == false"]):
                with self.subTest(service=service, constraints=constraints):
                    stack = copy.deepcopy(self.stack)
                    stack["services"][service]["deploy"]["placement"]["constraints"] = constraints
                    with self.assertRaises(ValueError):
                        validate(stack)

        broker = self.stack["services"]["rabbitmq"]
        self.assertEqual(broker["deploy"]["placement"]["constraints"], [
            "node.labels.kolovibe.workloads == true",
            "node.labels.kolovibe.rabbitmq == true"])
        for constraints in (["node.labels.kolovibe.rabbitmq == true"],
                            ["node.labels.kolovibe.workloads == true"],
                            ["node.role == manager"]):
            with self.subTest(broker_constraints=constraints):
                stack = copy.deepcopy(self.stack)
                stack["services"]["rabbitmq"]["deploy"]["placement"]["constraints"] = constraints
                with self.assertRaises(ValueError):
                    validate(stack)

    def test_broker_digest_network_and_activation_are_rejected(self):
        for changes in ({"image": "dhi.io/rabbitmq:latest"},
                        {"ports": ["5671:5671"]}, {"networks": ["private"]}):
            stack = copy.deepcopy(self.stack)
            stack["services"]["rabbitmq"].update(changes)
            with self.assertRaises(ValueError):
                validate(stack)
        stack = copy.deepcopy(self.stack)
        stack["services"]["rabbitmq"]["deploy"]["replicas"] = 1
        with self.assertRaises(ValueError):
            validate(stack)

    def test_missing_environment_inputs_cannot_render(self):
        with self.assertRaises(ValueError):
            load_stack(ROOT / "infra/swarm/staging.yml", {})

    def test_mutable_images_credentials_ports_and_account_flags_cannot_pass(self):
        for changes in (
            {"image": "ghcr.io/markcino/kolovibe/services:latest"},
            {"image": "ghcr.io/markcino/kolovibe/services@sha256:" + "b" * 64},
            {"ports": ["8000:8000"]}, {"user": "root"}, {"read_only": False},
            {"volumes": ["/:/host"]},
        ):
            stack = copy.deepcopy(self.stack)
            stack["services"]["gateway"].update(changes)
            with self.assertRaises(ValueError):
                validate(stack)
        # Build this invalid environment key without a literal credential-looking
        # assignment: detect-secrets otherwise flags this synthetic negative test.
        invalid_key = "_".join(("KOLOVIBE", "DB", "PASSWORD"))
        for changes in ({"KOLOVIBE_ENV": "local"}, {"KOLOVIBE_STAGING_ACCOUNTS": "1"},
                        {"KOLOVIBE_STAGING_PRIVILEGED": "1"},
                        {invalid_key: "not-allowed"}):
            stack = copy.deepcopy(self.stack)
            stack["services"]["gateway"]["environment"].update(changes)
            with self.assertRaises(ValueError):
                validate(stack)

    def test_nginx_does_not_expose_internal_or_accounts_and_verifies_tls(self):
        config = (ROOT / "infra/nginx/staging.conf.template").read_text()
        self.assertIn("proxy_ssl_verify on;", config)
        self.assertIn('proxy_set_header X-Forwarded-Proto "";', config)
        self.assertIn("location / { return 403; }", config)
        self.assertNotIn("/auth", config)
        self.assertNotIn("proxy_ssl_verify off", config)

    def test_image_has_shared_service_launcher_without_build_selector(self):
        config = (ROOT / "infra/docker/Dockerfile.service").read_text()
        self.assertIn('"staging_runtime.launch"', config)
        self.assertIn("services/ /app/services/", config)
        self.assertNotIn("ARG SERVICE", config)
        self.assertNotIn("runserver", config)


if __name__ == "__main__":
    unittest.main()
