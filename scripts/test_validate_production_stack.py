"""Production stack invariants (OVHcloud Option B): offline, deterministic, no Docker daemon or provider contacted."""

import contextlib
import copy
import io
import ipaddress
import json
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import unquote
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "scripts/ops")]

import production_broker_definitions as broker  # noqa: E402
import production_migrate as migrate  # noqa: E402
import production_release_manifest as manifest  # noqa: E402
import production_secrets as bootstrap  # noqa: E402
import render_production_stack as renderer  # noqa: E402
import render_production_templates as templates  # noqa: E402
import validate_production_stack as v  # noqa: E402

PRODUCTION = ROOT / "infra/production"


def stack():
    return v.load_stack(v.STACK, v.sample_inputs())


def jobs():
    return v.load_stack(v.MIGRATIONS, v.sample_inputs())


def relay():
    return v.load_stack(v.DATA_RELAY, v.sample_inputs())


class GeneratedFiles(unittest.TestCase):
    def test_committed_stack_files_are_the_renderer_output(self):
        self.assertEqual(renderer.main(["--check"]), 0)

    def test_committed_broker_template_is_current_and_carries_no_password(self):
        self.assertEqual(broker.main(["--check"]), 0)
        document = json.loads((PRODUCTION / "rabbitmq/definitions.template.json").read_text())
        self.assertTrue(document["users"])
        for user in document["users"]:
            self.assertEqual(set(user), {"name", "tags"})


class StackInvariants(unittest.TestCase):
    def test_structure_passes_with_every_api_worker_and_infrastructure_service(self):
        services = v.validate(stack())
        self.assertEqual(len(services), 12 + 19 + 8 + 1 + 6)  # APIs, staging roles, E-09 erasure-only, points-dispatch, infra
        self.assertEqual(v.validate_migrations(jobs())[0], "migrate-identity")
        self.assertEqual(len(jobs()["services"]), 11 + 1)
        self.assertEqual(v.validate_data_relay(relay()), ["db-relay"])

    def test_raw_text_refuses_latest_tags_defaults_and_literal_images(self):
        for text in ("image: x:latest\n", "a: ${X:-fallback}\n", "a: ${X}\n", "image: ghcr.io/x/y@sha256:" + "a" * 64,
                     "a: ${X:?owner-approved value}\n"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                v.check_raw(text, "test")

    def test_only_allowlisted_inputs_may_be_set_empty(self):
        v.check_raw("a: ${PROD_POINTS_CAPABILITIES?owner activation decision, empty keeps it closed}\n", "test")
        for text in ("a: ${PROD_DB_NAME?approved name}\n", "a: ${PROD_POINTS_CAPABILITIES-}\n"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                v.check_raw(text, "test")
        values = v.sample_inputs()
        values.pop("PROD_POINTS_CAPABILITIES")
        with self.assertRaisesRegex(ValueError, "PROD_POINTS_CAPABILITIES"):
            v.load_stack(v.STACK, values)
        values = v.sample_inputs()
        values["PROD_ACCOUNTS_ENABLED"] = ""
        with self.assertRaisesRegex(ValueError, "PROD_ACCOUNTS_ENABLED"):
            v.load_stack(v.STACK, values)

    def test_console_moderation_inputs_are_explicit_and_runtime_only(self):
        settings = {
            "COMMENT_POLICY_VERSION": "on",  # valid policy identifier, a YAML boolean when unquoted
            "PHOTO_POLICY_VERSION": "photo_review_v1",
            "IMAGE_PREVIEW_ORIGIN": "https://preview.example.test",
        }
        values = v.sample_inputs()
        for name, value in settings.items():
            values[f"PROD_{name}"] = value
        document = v.load_stack(v.STACK, values)
        web = document["services"]["web"]["environment"]
        for name, value in settings.items():
            with self.subTest(setting=name):
                key = f"KOLOVIBE_{name}"
                self.assertEqual(web[key], value)
                self.assertFalse(any(key in service.get("environment", {}) for service_name, service
                                     in document["services"].items() if service_name != "web"))
                owner_input = f"PROD_{name}"
                values.pop(owner_input)
                with self.assertRaisesRegex(ValueError, owner_input):
                    v.load_stack(v.STACK, values)
                self.assertNotIn(key, v.load_stack(v.MIGRATIONS, values)["services"]["migrate-web"]["environment"])
                values[owner_input] = ""
        closed = v.load_stack(v.STACK, values)["services"]["web"]["environment"]
        self.assertTrue(all(closed[f"KOLOVIBE_{name}"] == "" for name in settings))

    def test_a_malformed_policy_version_is_refused_with_the_consoles_own_rule(self):
        """E-16: `LOCAL-TEST-comment-v0` passed here, then the console called it "not configured"."""
        rule = v.policy_versions()
        for name in ("COMMENT_POLICY_VERSION", "PHOTO_POLICY_VERSION"):
            for bad in ("LOCAL-TEST-comment-v0", "Comment_v1", "comment-v1", "1comment", "a" * 81, "comment.v1"):
                with self.subTest(name=name, value=bad):
                    self.assertEqual(rule.state(bad), rule.MISCONFIGURED)
                    values = v.sample_inputs()
                    values[f"PROD_{name}"] = bad
                    with self.assertRaisesRegex(ValueError, f"KOLOVIBE_{name} is malformed"):
                        v.validate(v.load_stack(v.STACK, values))
            for good in ("", "comment_policy_v1", "a" * 80):
                with self.subTest(name=name, value=good):
                    values = v.sample_inputs()
                    values[f"PROD_{name}"] = good
                    v.validate(v.load_stack(v.STACK, values))

    def test_every_image_is_a_digest_and_no_file_mentions_latest(self):
        for path in (v.STACK, v.MIGRATIONS, v.DATA_RELAY):
            self.assertNotIn(":latest", path.read_text())
        for definition in stack()["services"].values():
            self.assertRegex(definition["image"], v.DIGEST + "$")

    def test_app_release_inputs_keep_scope_and_preserve_app_store_url_queries(self):
        values = v.sample_inputs()
        values.update(PROD_API_HOSTNAME="api.example.test", PROD_APP_LINK_ORIGIN="https://api.example.test",
                      PROD_APP_LINK_IOS_APP_ID="ABCDE12345.test.example.kolovibe",
                      PROD_APP_LINK_ANDROID_PACKAGE="test.example.kolovibe",
                      PROD_APP_LINK_ANDROID_SHA256=":".join(["AB"] * 32),
                      PROD_APP_MIN_VERSION_ANDROID="1.2.3", PROD_APP_LATEST_VERSION_ANDROID="1.2.4",
                      PROD_APP_STORE_URL_ANDROID="https://play.google.com/store/apps/details?id=test.example.kolovibe&hl=en",
                      PROD_EXPORT_RETRIEVAL_SECONDS="120")
        document = v.load_stack(v.STACK, values)
        v.validate(document)
        for name, definition in document["services"].items():
            env = definition.get("environment", {})
            self.assertEqual(env.get("KOLOVIBE_APP_STORE_URL_ANDROID"),
                             values["PROD_APP_STORE_URL_ANDROID"] if name == "gateway" else None)
            self.assertEqual(env.get("KOLOVIBE_EXPORT_RETRIEVAL_SECONDS"),
                             "120" if name in {"identity", "identity-consumer"} else None)
        gateway = document["services"]["gateway"]["environment"]
        self.assertEqual(gateway["KOLOVIBE_APP_LINK_ANDROID_SHA256"], values["PROD_APP_LINK_ANDROID_SHA256"])
        self.assertEqual(gateway["KOLOVIBE_APP_MIN_VERSION_ANDROID"], "1.2.3")
        self.assertNotIn("KOLOVIBE_EXPORT_RETRIEVAL_SECONDS", jobs()["services"]["migrate-identity"]["environment"])
        self.assert_refused(lambda s: s["services"]["gateway"]["environment"].update(
            KOLOVIBE_APP_LINK_ORIGIN="https://unrouted.example.test"), "API hostname")

    def test_public_api_ingress_only_adds_the_three_app_link_routes(self):
        source = (PRODUCTION / "nginx/kolovibe-production.conf.template").read_text()
        locations = re.findall(r'^\s+location ~ "?([^" ]+)"? \{', source, re.M)
        ingress, = locations
        for path in ("/api/v1/me", "/health/ready", "/.well-known/apple-app-site-association",
                     "/.well-known/assetlinks.json", "/open/videos/13dbb200-aaaa-4bbb-cccc-123456789abc"):
            self.assertRegex(path, ingress)
        for path in ("/", "/admin/", "/.well-known/anything", "/.well-known/assetlinks.json/",
                     "/open/videos/13dbb200-aaaa-4bbb-cccc-123456789abc/extra"):
            self.assertNotRegex(path, ingress)
        self.assertIn("location / { return 404; }", source)

    def assert_refused(self, mutate, message=None, target=None):
        document = copy.deepcopy(target or stack())
        mutate(document)
        with self.assertRaises(ValueError) as caught:
            (v.validate_migrations if target else v.validate)(document)
        if message:
            self.assertIn(message, str(caught.exception))

    def test_every_service_needs_a_healthcheck(self):
        self.assert_refused(lambda s: s["services"]["finance"].pop("healthcheck"), "healthcheck")
        self.assert_refused(lambda s: s["services"]["points-consumer"].update(healthcheck={"disable": True}),
                            "healthcheck")

    def test_every_service_needs_limits_and_reservations(self):
        self.assert_refused(lambda s: s["services"]["gateway"]["deploy"]["resources"].pop("limits"), "limits")
        self.assert_refused(lambda s: s["services"]["web"]["deploy"]["resources"]["reservations"].update(memory="9G"),
                            "reservation exceeds")

    def test_credentials_are_never_environment_literals(self):
        self.assert_refused(lambda s: s["services"]["identity"]["environment"].update(
            KOLOVIBE_SMTP_PASSWORD=secrets.token_urlsafe(12)), "credential")
        self.assert_refused(lambda s: s["services"]["content"]["environment"].update(
            KOLOVIBE_RABBITMQ_URL="amqps://x"), "credential")
        self.assert_refused(lambda s: s["services"]["audit"]["environment"].update(
            KOLOVIBE_DB_PASSWORD_FILE="/etc/password"), "/run/secrets")

    def test_runtime_hardening_is_required(self):
        self.assert_refused(lambda s: s["services"]["events"].pop("cap_drop"), "cap_drop")
        self.assert_refused(lambda s: s["services"]["business"].update(read_only=False), "read-only")
        self.assert_refused(lambda s: s["services"]["gateway"].update(user="0:0"), "non-root")
        self.assert_refused(lambda s: s["services"]["gateway"].update(ports=["443:8000"]), "ports")
        self.assert_refused(lambda s: s["services"]["advertising"].update(privileged=True), "privileged")

    def test_rollout_rolls_back_on_failure(self):
        self.assert_refused(lambda s: s["services"]["finance"]["deploy"]["update_config"].update(
            failure_action="pause"), "roll back")

    def test_secret_mounts_are_owner_only_and_declared_exactly(self):
        self.assert_refused(lambda s: s["services"]["finance"]["secrets"][0].update(mode=0o444), "0400")
        self.assert_refused(lambda s: s["secrets"].update(prod_unused_v1={"external": True}), "same set")
        self.assert_refused(lambda s: s["services"]["points"]["secrets"][0].update(source="prod_identity_django_v1"),
                            "its own service")

    def test_network_zones(self):
        self.assert_refused(lambda s: s["services"]["finance"]["networks"].append("egress"), "egress")
        self.assert_refused(lambda s: s["services"]["points-consumer"]["networks"].append("r2"), "R2")

    def test_placement_and_broker_quorum_spread(self):
        self.assert_refused(lambda s: s["services"]["rabbitmq-2"]["deploy"]["placement"].update(
            constraints=["node.labels.kolovibe.node == m1"]), "three different nodes")
        self.assert_refused(lambda s: s["services"]["identity"]["deploy"].pop("placement"), "kolovibe.node")

    def test_workers_are_exactly_the_reviewed_roles(self):
        self.assert_refused(lambda s: s["services"].pop("identity-purge"), "reviewed roles")
        self.assert_refused(lambda s: s["services"].pop("identity-mail"), "reviewed roles")
        self.assert_refused(lambda s: s["services"]["identity-mail"]["networks"].remove("egress"),
                            "Identity mail dispatcher")
        self.assert_refused(lambda s: s["services"]["media-worker"]["deploy"].update(replicas=2), "one concurrent")

    def test_the_media_image_is_separate_from_the_shared_image(self):
        shared = stack()["services"]["gateway"]["image"]
        self.assert_refused(lambda s: s["services"]["media-worker"].update(image=shared), "media")

    def test_activation_is_an_owner_input_that_opens_nothing_by_default(self):
        document = stack()
        for name in v.API_SERVICES:
            environment = document["services"][name]["environment"]
            self.assertEqual(str(environment["KOLOVIBE_STAGING_ACCOUNTS"]), "0")
            self.assertEqual(environment["KOLOVIBE_STAGING_CAPABILITIES"], "")
        raw = v.STACK.read_text()
        for name in ("PROD_ACCOUNTS_ENABLED", "PROD_PRIVILEGED_ENABLED", "PROD_CREATOR_ONBOARDING_ENABLED"):
            self.assertIn("${" + name + ":?", raw)
        for service in ("finance", "events", "advertising"):
            self.assertNotIn(f"PROD_{service.upper()}_CAPABILITIES", raw)
        self.assert_refused(lambda s: s["services"]["finance"]["environment"].pop("KOLOVIBE_STAGING_ACCOUNTS"), "0 or 1")
        self.assert_refused(lambda s: s["services"]["points"]["environment"].pop("KOLOVIBE_STAGING_CAPABILITIES"),
                            "must be set")
        self.assert_refused(lambda s: s["services"]["points"]["environment"].update(KOLOVIBE_STAGING_ACCOUNTS="1"),
                            "accepted only on")
        self.assert_refused(lambda s: s["services"]["points"]["environment"].update(
            KOLOVIBE_STAGING_CAPABILITIES="unknown"), "capability inputs refused")
        self.assert_refused(lambda s: s["services"]["finance"]["environment"].update(
            KOLOVIBE_STAGING_CAPABILITIES="points"), "capability inputs refused")
        self.assert_refused(lambda s: s["services"]["points-consumer"]["environment"].update(
            KOLOVIBE_STAGING_CAPABILITIES="points"), "same activation inputs")

    def test_owner_activation_values_flow_through_and_name_the_trusted_peers(self):
        values = v.sample_inputs()
        values.update(PROD_GATEWAY_CAPABILITIES="engagement,points", PROD_ENGAGEMENT_CAPABILITIES="engagement,points",
                      PROD_POINTS_CAPABILITIES="points")
        document = v.load_stack(v.STACK, values)
        v.validate(document)
        self.assertEqual(document["services"]["points-consumer"]["environment"]["KOLOVIBE_STAGING_CAPABILITIES"],
                         "points")
        peers = v.trusted_peer_requirements(document)
        self.assertEqual(peers["gateway"], ["content", "creators", "engagement", "points"])
        self.assertEqual(peers["points"], ["audit"])
        values["PROD_GATEWAY_CAPABILITIES"] = "points"  # points needs engagement on the Gateway's whole set
        with self.assertRaisesRegex(ValueError, "capability inputs refused"):
            v.validate(v.load_stack(v.STACK, values))

    def test_identity_peer_requirement_is_the_runtime_union_of_audit_and_notifications(self):
        """D-11 regression: the validator names the very set the runtime accepts (one shared rule)."""
        values = v.sample_inputs()
        values.update(PROD_ACCOUNTS_ENABLED="1", PROD_PRIVILEGED_ENABLED="1",
                      PROD_IDENTITY_CAPABILITIES="account_management,notifications")
        document = v.load_stack(v.STACK, values)
        peers = v.trusted_peer_requirements(document)
        self.assertEqual(peers["identity"], ["audit", "engagement"])
        sys.path.insert(0, str(ROOT / "services"))
        from staging_runtime import capabilities

        self.assertEqual(set(peers["identity"]), capabilities.trusted_peers(
            "identity", frozenset({"account_management", "notifications"}), accounts=True, privileged=True))
        values["PROD_PRIVILEGED_ENABLED"] = "0"
        self.assertEqual(v.trusted_peer_requirements(v.load_stack(v.STACK, values))["identity"], ["engagement"])

    def test_gateway_answers_to_its_service_name_for_the_console(self):
        hosts = stack()["services"]["gateway"]["environment"]["KOLOVIBE_ALLOWED_HOSTS"].split(",")
        self.assertEqual(hosts, ["gateway", "SAMPLE"])  # its own name first: the loopback probe presents it (D-04)
        self.assertEqual(stack()["services"]["web"]["environment"]["KOLOVIBE_GATEWAY_URL"], "https://gateway:8000")
        self.assert_refused(lambda s: s["services"]["gateway"]["environment"].update(KOLOVIBE_ALLOWED_HOSTS="SAMPLE"),
                            "gateway")

    def test_console_carries_its_production_profile_and_an_https_probe(self):
        web = stack()["services"]["web"]
        for key in v.WEB_ENVIRONMENT:
            self.assertTrue(web["environment"].get(key), key)
        self.assertEqual(web["environment"]["KOLOVIBE_WEB_DB_USER"], "kolovibe_web_app")
        self.assertEqual(web["healthcheck"]["test"], v.WEB_HEALTH)
        for key in ("KOLOVIBE_WEB_ALLOWED_HOSTS", "KOLOVIBE_WEB_DB_NAME", "KOLOVIBE_WEB_DB_HOST", "KOLOVIBE_WEB_DB_USER"):
            self.assert_refused(lambda s, key=key: s["services"]["web"]["environment"].pop(key), key)
        self.assert_refused(lambda s: s["services"]["web"]["healthcheck"].update(
            test=["CMD", "python", "-c", "pass"]), "approved Host")
        self.assert_refused(lambda s: s["services"]["web"]["environment"].update(
            KOLOVIBE_WEB_DB_CA_FILE="/run/secrets/unmounted"), "no secret mounts")

    def test_image_healthcheck_names_no_host(self):
        dockerfile = (ROOT / "infra/docker/Dockerfile.web").read_text()
        health = dockerfile[dockerfile.index("HEALTHCHECK"):dockerfile.index("ENTRYPOINT")]
        self.assertIn('CMD ["python", "-m", "web.healthcheck"]', health)
        self.assertNotRegex(health, r"[a-z0-9-]+\.[a-z]{2,}\b(?!\.)(?<!web\.healthcheck)")
        self.assertTrue((ROOT / "apps/web_django/web/healthcheck.py").is_file())

    def test_step_up_keys_are_mounted_on_their_api_process_only(self):
        document = stack()
        identity = {s["target"]: s["source"] for s in document["services"]["identity"]["secrets"]}
        finance = {s["target"]: s["source"] for s in document["services"]["finance"]["secrets"]}
        self.assertEqual(identity["step_up_signing_key"], "prod_identity_step_up_signing_v1")
        self.assertEqual(document["services"]["identity"]["environment"]["KOLOVIBE_STEP_UP_SIGNING_KEY_FILE"],
                         "/run/secrets/step_up_signing_key")
        self.assertEqual(finance["step_up_trust"], "prod_finance_step_up_trust_v1")
        self.assertEqual(document["services"]["finance"]["environment"]["KOLOVIBE_STEP_UP_TRUST_FILE"],
                         "/run/secrets/step_up_trust")
        for name, definition in document["services"].items():
            if name not in ("identity", "finance"):
                self.assertFalse({s["target"] for s in definition.get("secrets", ())} &
                                 {"step_up_signing_key", "step_up_trust"}, name)
        self.assert_refused(lambda s: s["services"]["identity-consumer"]["secrets"].append(
            dict(s["services"]["identity"]["secrets"][-3])), "SEC-02")
        self.assert_refused(lambda s: s["services"]["finance"]["environment"].pop("KOLOVIBE_STEP_UP_TRUST_FILE"),
                            "SEC-02")

    def test_migration_jobs_mount_what_the_production_profile_loads(self):
        for name, definition in jobs()["services"].items():
            environment = definition["environment"]
            targets = {s["target"] for s in definition["secrets"]}
            self.assertEqual(targets, set(v.WEB_MIGRATION_SECRETS) if name == "migrate-web" else v.MIGRATION_TARGETS)
            for key, value in environment.items():
                if key.endswith("_FILE"):
                    self.assertIn(value.removeprefix("/run/secrets/"), targets, key)
        self.assert_refused(lambda j: j["services"]["migrate-finance"]["secrets"].pop(2), "no secret mounts", jobs())
        self.assert_refused(lambda j: j["services"]["migrate-finance"]["secrets"][0].update(
            source="prod_audit_django_v1"), "profile files", jobs())

    def test_migration_jobs_use_only_their_own_owner_role(self):
        target = jobs()
        self.assert_refused(lambda j: j["services"]["migrate-finance"]["environment"].update(
            KOLOVIBE_DB_MIGRATION_ROLE="kolovibe_audit"), "owner role", target)
        self.assert_refused(lambda j: j["services"]["migrate-audit"]["deploy"].update(
            restart_policy={"condition": "on-failure"}), "never restarted", target)
        self.assert_refused(lambda j: j["x-migration-order"].pop(), "exactly once", target)

    def test_D_01_the_database_relay_is_its_own_stack_deployed_first(self):
        self.assertNotIn("db-relay", stack()["services"])
        definition = relay()["services"]["db-relay"]
        self.assertEqual(definition["networks"]["data"], {"aliases": ["kolovibe-db"]})
        self.assert_refused(lambda s: s["services"].update(db_relay_copy=copy.deepcopy(definition)))
        for mutate, message in ((lambda r: r["services"]["db-relay"]["networks"]["data"].update(aliases=[]), "alias"),
                                (lambda r: r["services"].update(extra=copy.deepcopy(definition)), "nothing else"),
                                (lambda r: r["services"]["db-relay"]["deploy"]["restart_policy"].update(
                                    condition="on-failure"), "any exit")):
            document = relay()
            mutate(document)
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                v.validate_data_relay(document)
        runbook = (ROOT / "docs/operations/Production_Deploy_and_Rollback_Runbook.md").read_text()
        deploy = runbook[runbook.index("## 5. Deploy"):runbook.index("## 6.")]
        self.assertLess(deploy.index("data-relay.yml"), deploy.index("production_migrate.py"))
        self.assertLess(deploy.index("production_migrate.py"), deploy.index("-c production.yml"))

    def test_D_02_the_console_has_its_own_migration_job_and_schema(self):
        web = jobs()["services"]["migrate-web"]
        self.assertEqual(jobs()["x-migration-order"][-1], "migrate-web")
        self.assertEqual(web["environment"]["KOLOVIBE_WEB_DB_MIGRATION_ROLE"], "kolovibe_web")
        self.assertEqual(web["entrypoint"], ["python", "/app/web/manage.py"])
        target = jobs()
        self.assert_refused(lambda j: j["services"]["migrate-web"]["environment"].update(
            KOLOVIBE_WEB_DB_USER="kolovibe_web_app"), "migration login", target)
        self.assert_refused(lambda j: j["services"]["migrate-web"]["secrets"][2].update(source="prod_internal_ca_v1"),
                            "migration login and the CAs", target)
        self.assert_refused(lambda j: j["x-migration-order"].insert(0, j["x-migration-order"].pop()), "last", target)
        isolation = (ROOT / "infra/postgres/schema_isolation.sql").read_text()
        for statement in ("CREATE SCHEMA IF NOT EXISTS web AUTHORIZATION kolovibe_web",
                          "GRANT USAGE ON SCHEMA web TO kolovibe_web_rt",
                          "ALTER DEFAULT PRIVILEGES FOR ROLE kolovibe_web IN SCHEMA web"):
            self.assertIn(statement, isolation)
        self.assertNotRegex(isolation, r"GRANT kolovibe_web\b")  # role membership is the DBA's, per login

    def test_D_03_writable_paths_are_tmpfs_volumes_never_the_ignored_tmpfs_key(self):
        for name, definition in list(stack()["services"].items()) + list(jobs()["services"].items()) + \
                list(relay()["services"].items()):
            with self.subTest(name=name):
                self.assertNotIn("tmpfs", definition)
                self.assertIn({"type": "tmpfs", "target": v.CONTAINER_TMP}, definition["volumes"])
        self.assertEqual([v_["target"] for v_ in stack()["services"]["r2-proxy"]["volumes"]],
                         list(v.TMPFS_TARGETS["r2-proxy"]))
        self.assertEqual(v.TMPFS_TARGETS["r2-proxy"][1:], renderer.SQUID_TMPFS)
        self.assert_refused(lambda s: s["services"]["points"].update(tmpfs=[v.CONTAINER_TMP]), "ignores the tmpfs key")
        self.assert_refused(lambda s: s["services"]["points"].update(volumes=[]), "tmpfs volumes")
        self.assert_refused(lambda s: s["services"]["points"]["volumes"].append({"type": "tmpfs", "target": "/app"}),
                            "tmpfs volumes")
        self.assert_refused(lambda s: s["services"]["points"]["volumes"].append(
            {"type": "bind", "source": "/srv", "target": "/srv"}), "no volumes")
        self.assert_refused(lambda s: s["services"]["edge-bridge"]["volumes"].append(
            {"type": "tmpfs", "target": "/var/run/squid"}), "tmpfs volumes")
        self.assert_refused(lambda j: j["services"]["migrate-points"]["volumes"].append("data:/data"),
                            "no volumes", jobs())
        argv = dict(migrate.plan(jobs()))["migrate-web"]
        self.assertEqual(argv[argv.index("--mount") + 1], "type=tmpfs,destination=/tmp")

    def test_D_06_long_running_tasks_restart_on_any_exit_without_giving_up(self):
        for name, definition in stack()["services"].items():
            with self.subTest(name=name):
                self.assertEqual(definition["deploy"]["restart_policy"], {"condition": "any", "delay": "10s"})
        self.assert_refused(lambda s: s["services"]["gateway"]["deploy"]["restart_policy"].update(
            condition="on-failure"), "any exit")
        self.assert_refused(lambda s: s["services"]["gateway"]["deploy"]["restart_policy"].update(max_attempts=5),
                            "give-up limit")
        self.assert_refused(lambda s: s["services"]["rabbitmq-1"]["deploy"]["restart_policy"].pop("delay"),
                            "after a delay")

    def test_D_08_broker_processes_hold_their_own_event_signing_key_and_trust(self):
        document = stack()
        holders = set()
        for name, definition in document["services"].items():
            targets = {s["target"]: s["source"] for s in definition.get("secrets", ())}
            if "rabbitmq_url" in targets:
                service = definition["environment"]["KOLOVIBE_SERVICE_NAME"]
                holders.add(service)
                self.assertEqual(targets["event_signing_key"], f"prod_{service}_event_signing_v1", name)
                self.assertEqual(targets["event_trust"], f"prod_{service}_event_trust_v1", name)
                self.assertEqual(definition["environment"]["KOLOVIBE_EVENT_SIGNING_KEY_FILE"],
                                 "/run/secrets/event_signing_key")
            else:
                self.assertFalse({"event_signing_key", "event_trust"} & set(targets), name)
        self.assertEqual(holders, set(renderer.broker_services()))
        self.assertEqual(holders, {"content", "creators", "engagement", "identity", "moderation", "points",
                                   "business", "finance", "events", "advertising"})
        self.assert_refused(lambda s: s["services"]["engagement-dispatch"]["secrets"].pop(), "KOLOVIBE_EVENT_TRUST_FILE")
        self.assert_refused(lambda s: [m.update(source="prod_points_event_signing_v1")
                                       for m in s["services"]["engagement-dispatch"]["secrets"]
                                       if m["target"] == "event_signing_key"], "own service")
        self.assert_refused(lambda s: s["services"]["finance"]["environment"].update(
            KOLOVIBE_EVENT_SIGNING_KEY_FILE="/run/secrets/caller_keys"), "event_signing_key")
        trust = renderer.event_trust()
        self.assertEqual(trust["engagement"], ["engagement", "identity"])
        self.assertEqual(trust["identity"], ["advertising", "business", "content", "creators", "engagement", "events",
                                             "finance", "moderation", "points"])
        # E-09: an erasure-only worker trusts Identity alone (not Finance's payment-fact key, while money is closed).
        for service in v.PRIVACY_ERASURE_SERVICES:
            self.assertEqual(trust[service], ["identity"], service)


class ErasureRoundTrip(unittest.TestCase):
    """E-09a to E-09d and E-10 (local retest of 21 to 25 December 2026): an approved deletion or export reaches every
    participant the event contract names, and every answer reaches Identity and is believed."""

    assert_refused = StackInvariants.assert_refused

    @staticmethod
    def identity_participants():
        """Identity's own fan-out list (services/identity/service/events.py), read without importing Django."""
        import ast

        tree = ast.parse((ROOT / "services/identity/service/events.py").read_text())
        values = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                name, value = node.targets[0].id, node.value
                if isinstance(value, ast.Tuple):
                    values[name] = tuple(ast.literal_eval(value))
                elif isinstance(value, ast.BinOp):
                    values[name] = values[value.left.id] + values[value.right.id]
        return values["ERASURE_SERVICES"], values["AFTER_CREATORS"]

    def test_identity_asks_exactly_the_contract_participants(self):
        contract = v.erasure_contract()
        services, after_creators = self.identity_participants()
        self.assertEqual(sorted(services), sorted(contract))
        self.assertEqual(len(contract), 9)
        self.assertLessEqual(set(after_creators), set(contract))
        self.assertEqual(contract["content"][0], "kolovibe.content.media")

    def test_the_committed_stack_completes_the_round_trip(self):
        document = json.loads((PRODUCTION / "rabbitmq/definitions.template.json").read_text())
        self.assertEqual(v.check_erasure_roundtrip(stack(), document), sorted(v.erasure_contract()))

    def test_E_09a_b_every_broker_process_publishes_signed(self):
        for name, definition in stack()["services"].items():
            broker = "rabbitmq_url" in {m["target"] for m in definition.get("secrets", ())}
            self.assertEqual(definition.get("environment", {}).get("KOLOVIBE_EVENT_PUBLISH_MODE"),
                             "signed" if broker else None, name)
        for name in ("engagement-dispatch", "creators-dispatch", "business-dispatch", "moderation-dispatch",
                     "content-dispatch", "identity-dispatch", "points-dispatch"):
            self.assert_refused(lambda s, n=name: s["services"][n]["environment"].pop("KOLOVIBE_EVENT_PUBLISH_MODE"),
                                "publishes signed")
        self.assert_refused(lambda s: s["services"]["creators-dispatch"]["environment"].update(
            KOLOVIBE_EVENT_PUBLISH_MODE="legacy"), "publishes signed")
        self.assert_refused(lambda s: s["services"]["identity-consumer"]["environment"].update(
            KOLOVIBE_LEGACY_EVENT_TYPES="privacy.erasure_confirmed"), "cut-over")

    def test_E_09c_points_runs_a_least_privilege_reply_dispatcher(self):
        services = stack()["services"]
        dispatch = services["points-dispatch"]
        self.assertEqual(dispatch["command"], ["--role", "dispatch-events"] + services["creators-dispatch"]["command"][2:])
        self.assertEqual(dispatch["networks"], ["services", "data", "messaging"])
        targets = {m["target"]: m["source"] for m in dispatch["secrets"]}
        self.assertEqual(targets["rabbitmq_url"], "prod_points_rabbitmq_url_v1")
        self.assertEqual(dispatch["environment"]["KOLOVIBE_STAGING_CAPABILITIES"],
                         services["points-consumer"]["environment"]["KOLOVIBE_STAGING_CAPABILITIES"])
        document = json.loads((PRODUCTION / "rabbitmq/definitions.template.json").read_text())
        grants = {p["user"]: p for p in document["permissions"]}
        self.assertEqual(grants["kolovibe_points"]["write"], r"^(kolovibe\.points|kolovibe\.identity)$")
        sys.path[:0] = [str(ROOT / "services")]
        from staging_runtime import roles

        self.assertEqual(roles.ROLES[("points", "dispatch-events")], ("points", "job", "dispatch_privacy_replies", None))
        self.assertIn(("points", "dispatch-events"), roles.SIGNING_ROLES)

    def test_a_broken_round_trip_is_refused(self):
        document = json.loads((PRODUCTION / "rabbitmq/definitions.template.json").read_text())
        trust = renderer.event_trust()

        def refused(change_stack=None, change_document=None, change_trust=None, message=""):
            s, d, t = stack(), copy.deepcopy(document), copy.deepcopy(trust)
            for change, value in ((change_stack, s), (change_document, d), (change_trust, t)):
                if change:
                    change(value)
            with self.assertRaisesRegex(ValueError, message):
                v.check_erasure_roundtrip(s, d, trust=t)

        refused(lambda s: s["services"].pop("points-dispatch"), message="points: no running dispatcher")
        refused(lambda s: s["services"].pop("creators-consumer"), message="creators: no running worker")
        refused(lambda s: s["services"].pop("identity-consumer"), message="identity: no running worker")
        refused(lambda s: s["services"].pop("identity-dispatch"), message="identity: no running dispatcher")
        refused(change_document=lambda d: [p.update(write=r"^kolovibe\.business$") for p in d["permissions"]
                                           if p["user"] == "kolovibe_business"], message="business: its broker")
        refused(change_document=lambda d: [p.update(write=r"^kolovibe\.identity$") for p in d["permissions"]
                                           if p["user"] == "kolovibe_identity"], message="Identity's broker account")
        refused(change_trust=lambda t: t["identity"].remove("engagement"), message="engagement: Identity's event trust")
        refused(change_trust=lambda t: t.update(creators=[]), message="creators: Identity's event trust")
        # A participant added to the contract but not deployed is refused too (the contract is the source).
        contract = dict(v.erasure_contract(), audit=("kolovibe.audit",) * 2 + ("kolovibe.identity",) * 2)
        with self.assertRaisesRegex(ValueError, "audit"):
            v.check_erasure_roundtrip(stack(), document, trust=trust, contract=contract)

    def test_E_04_identity_trusts_engagement_for_notification_facts_and_lookups(self):
        """Identity's event trust names Engagement (its notification facts), and with notifications on Identity's
        trusted-peers file must name Engagement (the recipient lookup Identity makes)."""
        self.assertIn("engagement", renderer.event_trust()["identity"])
        policy = v.capability_policy()
        self.assertIn("engagement", policy.trusted_peers("identity", {"account_management", "notifications"},
                                                         accounts=True, privileged=False))


class ErasureOnlyWorkers(unittest.TestCase):
    """E-09 (owner decision of 21 December 2026, "Add erasure-only workers")."""

    assert_refused = StackInvariants.assert_refused

    def test_the_four_services_each_run_a_hardened_erasure_worker_and_dispatcher(self):
        document = stack()
        services = document["services"]
        for service in v.PRIVACY_ERASURE_SERVICES:
            for name, role in ((f"{service}-consumer", "consumer"), (f"{service}-dispatch", "dispatch-events")):
                with self.subTest(name):
                    definition = services[name]
                    environment = definition["environment"]
                    self.assertEqual(definition["command"][:2], ["--role", role])
                    self.assertEqual(environment["KOLOVIBE_SERVICE_NAME"], service)
                    self.assertEqual(environment["KOLOVIBE_STAGING_CAPABILITIES"], "privacy_erasure")
                    self.assertEqual(definition["user"], "10001:10001")
                    self.assertIs(definition["read_only"], True)
                    self.assertEqual(definition["cap_drop"], ["ALL"])
                    self.assertEqual(definition["volumes"], [{"type": "tmpfs", "target": v.CONTAINER_TMP}])
                    self.assertEqual(definition["networks"], ["services", "data", "messaging"])
                    self.assertEqual(definition["deploy"]["restart_policy"], {"condition": "any", "delay": "10s"})
                    self.assertEqual(definition["healthcheck"]["test"][-2:], ["--role", role])
                    targets = {m["target"]: m["source"] for m in definition["secrets"]}
                    self.assertEqual(targets["rabbitmq_url"], f"prod_{service}_rabbitmq_url_v1")
                    self.assertEqual(targets["db_password"], f"prod_{service}_db_v1")
                    self.assertFalse({"outbound_key", "trusted_peers", "step_up_trust"} & set(targets))
                    self.assertTrue(all(m["mode"] == 0o400 for m in definition["secrets"]))
                    timeouts = {k for k in environment if k.startswith("KOLOVIBE_BROKER_") and k.endswith("_SECONDS")}
                    self.assertEqual(timeouts, set(v.BROKER_TIMEOUTS) if service in v.MONEY_AND_ADVERTISING else set())
            # The API process keeps every feature closed and never carries the worker-only capability.
            self.assertNotIn("privacy_erasure", str(services[service]["environment"]["KOLOVIBE_STAGING_CAPABILITIES"]))
            self.assertNotIn("rabbitmq_url", {m["target"] for m in services[service]["secrets"]})
        # The dispatcher reuses the reviewed Decision C interval and batch limit.
        self.assertEqual(services["finance-dispatch"]["command"][2:], services["creators-dispatch"]["command"][2:])

    def test_the_validator_refuses_a_missing_or_widened_erasure_process(self):
        self.assert_refused(lambda s: s["services"].pop("finance-consumer"), "reviewed roles")
        self.assert_refused(lambda s: s["services"]["events-consumer"]["environment"].update(
            KOLOVIBE_STAGING_CAPABILITIES=""), "exactly privacy_erasure")
        self.assert_refused(lambda s: s["services"]["business-consumer"]["environment"].update(
            KOLOVIBE_STAGING_CAPABILITIES="business,privacy_erasure"), "exactly privacy_erasure")
        self.assert_refused(lambda s: s["services"]["finance"]["environment"].update(
            KOLOVIBE_STAGING_CAPABILITIES="privacy_erasure"), "only to the erasure-only processes")
        self.assert_refused(lambda s: s["services"]["points-consumer"]["environment"].update(
            KOLOVIBE_STAGING_CAPABILITIES="privacy_erasure"), "capability inputs refused")
        self.assert_refused(lambda s: s["services"]["advertising-consumer"]["networks"].append("egress"),
                            "egress overlay")
        self.assert_refused(lambda s: s["services"]["advertising-dispatch"]["networks"].remove("services"), "joins exactly")
        self.assert_refused(lambda s: s["services"]["finance-consumer"].update(command=["--role", "dispatch-events"]),
                            "reviewed roles")
        self.assert_refused(lambda s: s["services"]["events-consumer"]["environment"].pop(
            "KOLOVIBE_BROKER_CONFIRM_TIMEOUT_SECONDS"), "broker timeouts")
        self.assert_refused(lambda s: s["services"]["events-consumer"]["environment"].update(
            KOLOVIBE_BROKER_CONNECT_TIMEOUT_SECONDS="0"), "positive whole number")
        self.assert_refused(lambda s: s["services"]["events-consumer"]["environment"].update(
            KOLOVIBE_DEAD_LETTER_MODE="publish"), "dead-letter")
        self.assert_refused(lambda s: [m.update(source="prod_identity_rabbitmq_url_v1")
                                       for m in s["services"]["business-dispatch"]["secrets"]
                                       if m["target"] == "rabbitmq_url"], "own service")
        self.assert_refused(lambda s: s["services"]["business-consumer"].pop("healthcheck"), "healthcheck")
        self.assert_refused(lambda s: s["services"]["finance-dispatch"].update(read_only=False), "read-only")
        self.assert_refused(lambda s: s["services"]["finance-dispatch"]["deploy"]["restart_policy"].update(
            condition="on-failure"), "restarts on any exit")

    def test_broker_grants_are_least_privilege_and_never_reach_a_money_route(self):
        document = json.loads((PRODUCTION / "rabbitmq/definitions.template.json").read_text())
        grants = v.check_broker_grants(document)
        for service in v.PRIVACY_ERASURE_SERVICES:
            configure, write, read = grants["kolovibe_" + service]
            for resource in (f"kolovibe.{service}",):
                self.assertTrue(re.fullmatch(read, resource) and re.fullmatch(configure, resource))
            self.assertTrue(re.fullmatch(write, "kolovibe.identity"))
            for other in ("kolovibe.identity", "kolovibe.events", "kolovibe.finance", "kolovibe.points",
                          f"kolovibe.{service}.deadletter", "amq.default", ""):
                if other != f"kolovibe.{service}":
                    self.assertFalse(re.fullmatch(read, other), (service, other))
                    self.assertFalse(re.fullmatch(configure, other), (service, other))
            for other in ("kolovibe.events", "kolovibe.finance", "kolovibe.advertising", "kolovibe.points"):
                if other != f"kolovibe.{service}":
                    self.assertFalse(re.fullmatch(write, other), (service, other))
        widened = copy.deepcopy(document)
        for permission in widened["permissions"]:
            if permission["user"] == "kolovibe_finance":
                permission["write"] = r"^(kolovibe\.events|kolovibe\.identity|kolovibe\.finance)$"
        with self.assertRaisesRegex(ValueError, "kolovibe_finance"):
            v.check_broker_grants(widened)

    def test_secrets_bootstrap_creates_the_new_broker_accounts_and_event_keys(self):
        table = bootstrap.inventory()
        for service in v.PRIVACY_ERASURE_SERVICES:
            self.assertEqual(table[f"prod_{service}_rabbitmq_url_v1"], "broker-url")
            self.assertEqual(table[f"prod_{service}_event_signing_v1"], "event-key")
            self.assertEqual(table[f"prod_{service}_event_trust_v1"], "event-key")
        self.assertEqual(v.main(["--structure-only"]), 0)

    def test_D_12_the_edge_bridge_resolves_upstreams_at_run_time(self):
        v.check_edge_config()
        text = v.EDGE_CONFIG.read_text()
        for bad, message in ((text.replace("init-addr none", "init-addr last,libc"), "init-addr"),
                             (text.replace("init-addr none", "init-addr last,libc,none"), "init-addr"),
                             (text.replace("resolvers docker resolve-prefer", "resolve-prefer"), "resolvers docker"),
                             (text.replace("nameserver swarm 127.0.0.11:53", "nameserver swarm 127.0.0.53:53"),
                              "embedded DNS"),
                             (text.replace("gateway:8000 check", "gateway:8000 init-addr libc check"), "override")):
            with self.subTest(message=message), tempfile.NamedTemporaryFile("w", suffix=".cfg") as handle:
                handle.write(bad)
                handle.flush()
                with self.assertRaisesRegex(ValueError, message):
                    v.check_edge_config(handle.name)

    def test_missing_or_placeholder_inputs_are_refused(self):
        values = v.sample_inputs()
        values["PROD_DB_NAME"] = templates.PLACEHOLDER
        with self.assertRaisesRegex(ValueError, "PROD_DB_NAME"):
            v.load_stack(v.STACK, values)
        values.pop("PROD_DB_NAME")
        with self.assertRaisesRegex(ValueError, "PROD_DB_NAME"):
            v.load_stack(v.STACK, values)

    @unittest.skipUnless(shutil.which("docker"), "Docker CLI not installed")
    def test_docker_own_compose_loader_accepts_both_files(self):
        """`docker stack config` only parses and interpolates (client side); it contacts no daemon or cluster."""
        environment = {"PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": tempfile.gettempdir(),
                       **v.sample_inputs()}
        rendered = PRODUCTION / "rendered"
        created = not rendered.exists()
        rendered.mkdir(exist_ok=True)
        try:
            for name in ("rabbitmq.conf", "db-relay-haproxy.cfg", "r2-proxy-squid.conf"):
                if not (rendered / name).exists():
                    (rendered / name).write_text("# test placeholder\n")
            for path in (v.STACK, v.MIGRATIONS, v.DATA_RELAY):
                result = subprocess.run(["docker", "stack", "config", "-c", path.name], cwd=path.parent,
                                        env=environment, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
            unset = {k: val for k, val in environment.items() if k != "PROD_POINTS_CAPABILITIES"}
            result = subprocess.run(["docker", "stack", "config", "-c", v.STACK.name], cwd=v.STACK.parent,
                                    env=unset, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0, "Docker accepted an unset capability list")
            self.assertIn("PROD_POINTS_CAPABILITIES", result.stderr)
        finally:
            if created:
                shutil.rmtree(rendered)


class OwnerInputs(unittest.TestCase):
    def test_one_list_names_exactly_the_inputs_the_artifacts_use(self):
        self.assertEqual(v.owner_input_names(), templates.referenced_names())

    def test_every_listed_value_is_an_owner_placeholder(self):
        for line in v.OWNER_INPUTS.read_text().splitlines():
            if re.match(r"[A-Z]", line):
                self.assertRegex(line, r"^[A-Z0-9_]+=<OWNER_VALUE>(\s|$)", line)

    def test_no_real_addresses_in_production_artifacts(self):
        for path in PRODUCTION.rglob("*"):
            if path.is_file() and "rendered" not in path.parts and "__pycache__" not in path.parts:
                text = path.read_text()
                for address in re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", text):
                    parsed = ipaddress.ip_address(address)
                    # Only loopback and the unspecified (listen-on-all) address may be written in a file.
                    self.assertTrue(parsed.is_loopback or parsed.is_unspecified, f"{path}: {address}")


class Templates(unittest.TestCase):
    def test_render_substitutes_only_upper_case_inputs(self):
        text = templates.render("listen ${PORT}; set $remote_addr; ${distro_id}", {"PORT": "80"})
        self.assertEqual(text, "listen 80; set $remote_addr; ${distro_id}")

    def test_render_refuses_unset_placeholder_or_multiline_values(self):
        for values in ({}, {"A": templates.PLACEHOLDER}, {"A": "x\ny"}, {"A": ""}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                templates.render("${A}", values)

    def test_inputs_file_parser_handles_quotes_and_comments(self):
        with tempfile.NamedTemporaryFile("w", suffix=".env", delete=False) as handle:
            handle.write('# c\nA=one   # note\nB="two words"\nC="\'\'"\n')
        self.assertEqual(templates.read_inputs(handle.name), {"A": "one", "B": "two words", "C": "''"})
        Path(handle.name).unlink()

    def test_stack_configs_are_content_addressed(self):
        values = {name: "1" for name in templates.referenced_names()}
        with tempfile.TemporaryDirectory() as directory:
            first = templates.stack_configs(values, Path(directory))
            values["DB_RELAY_MAX_CONNECTIONS"] = "2"
            second = templates.stack_configs(values, Path(directory))
        self.assertEqual(first["RABBITMQ_CONF_VERSION"], second["RABBITMQ_CONF_VERSION"])
        self.assertNotEqual(first["DB_RELAY_CONF_VERSION"], second["DB_RELAY_CONF_VERSION"])

    def test_firewall_never_flushes_docker_rules_and_hosts_default_to_check(self):
        nft = (PRODUCTION / "host/files/nftables-kolovibe.conf.template").read_text()
        self.assertFalse([l for l in nft.splitlines() if l.strip().startswith("flush ruleset")])
        self.assertIn("policy drop", nft)
        self.assertIn("KV_MODE=check", (PRODUCTION / "host/lib.sh").read_text())

    def test_pg_hba_is_tls_and_scram_only(self):
        lines = [l.split() for l in (PRODUCTION / "postgres/pg_hba.conf.template").read_text().splitlines()
                 if l.strip() and not l.startswith("#")]
        for fields in lines:
            self.assertNotIn(fields[-1], ("trust", "password", "md5"))
            if fields[0] == "host":
                self.assertEqual(fields[-1], "reject")

    def test_shell_scripts_parse(self):
        for path in sorted(PRODUCTION.rglob("*.sh")):
            with self.subTest(path=path.name):
                self.assertEqual(subprocess.run(["bash", "-n", str(path)]).returncode, 0)


class FakeDocker:
    def __init__(self, existing=()):
        self.existing, self.created = set(existing), {}

    def exists(self, name):
        return name in self.existing or name in self.created

    def create(self, name, value):
        self.created[name] = value


class SecretsBootstrap(unittest.TestCase):
    def test_every_stack_secret_has_a_reviewed_source(self):
        table = bootstrap.inventory()
        self.assertEqual(set(table), {s["source"] for d in list(stack()["services"].values()) +
                                      list(jobs()["services"].values()) for s in d.get("secrets", ())})
        self.assertEqual(table["prod_rmq_definitions_v1"], "definitions")

    def test_create_generates_unique_values_and_matching_broker_hashes(self):
        table = bootstrap.inventory()
        docker = FakeDocker()
        lines, files = [], []
        created = bootstrap.create(docker, table, line=lambda n: lines.append(n) or secrets.token_urlsafe(24),
                                   file=lambda n: files.append(n) or "-----BEGIN TEST-----")
        self.assertEqual(set(created), set(table))
        random = [docker.created[n] for n, k in table.items() if k == "random"]
        self.assertEqual(len(set(random)), len(random))
        definitions = json.loads(docker.created["prod_rmq_definitions_v1"])
        stored = {u["name"]: u["password"] for u in definitions["users"]}
        self.assertFalse(any("password_hash" in u for u in definitions["users"]))
        for name, kind in table.items():
            if kind != "broker-url":
                continue
            uri = docker.created[name]
            user, password = re.fullmatch(r"amqps://([a-z_]+):([^@]+)@kolovibe-rabbitmq:5671/%2Fkolovibe", uri).groups()
            self.assertEqual(stored[user], unquote(password))
        self.assertEqual(sorted(lines), sorted(n for n, k in table.items() if k == "operator"))

    def test_every_django_key_is_generated_long_enough_for_production(self):
        table = bootstrap.inventory()
        django = [name for name in table if name.endswith("_django_v1")]
        self.assertIn("prod_web_django_v1", django)
        self.assertEqual(len(django), 12 + 1)  # every API service and the console
        docker = FakeDocker()
        bootstrap.create(docker, table, line=lambda n: secrets.token_urlsafe(24), file=lambda n: "-----BEGIN TEST-----")
        for name in django:
            self.assertEqual(table[name], "random", name)
            self.assertGreaterEqual(len(docker.created[name]), 50, name)

    def test_step_up_pair_signs_and_verifies_in_the_service_formats(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

        table = bootstrap.inventory()
        self.assertEqual(table[bootstrap.STEP_UP_SIGNING], "step-up")
        self.assertEqual(table[bootstrap.STEP_UP_TRUST], "step-up")
        docker = FakeDocker()
        bootstrap.create(docker, table, line=lambda n: secrets.token_urlsafe(24), file=lambda n: "-----BEGIN TEST-----")
        signing = json.loads(docker.created[bootstrap.STEP_UP_SIGNING])
        trust = json.loads(docker.created[bootstrap.STEP_UP_TRUST])
        self.assertEqual(set(signing), {"key_id", "private_key"})
        self.assertRegex(signing["key_id"], r"[A-Za-z0-9_.-]{1,64}")
        self.assertEqual(set(trust), {"identity"})
        self.assertEqual(set(trust["identity"]), {signing["key_id"]})
        self.assertNotIn(signing["private_key"], docker.created[bootstrap.STEP_UP_TRUST])

        def decode(value):
            import base64
            return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))

        private = Ed25519PrivateKey.from_private_bytes(decode(signing["private_key"]))
        public = Ed25519PublicKey.from_public_bytes(decode(trust["identity"][signing["key_id"]]))
        message = secrets.token_bytes(16)
        public.verify(private.sign(message), message)  # raises if the pair does not match

    def test_D_08_event_keys_sign_and_verify_with_the_services_own_module(self):
        import importlib.util
        import os
        from unittest import mock

        table = bootstrap.inventory()
        events = sorted(n for n, k in table.items() if k == "event-key")
        self.assertEqual(len(events), 2 * len(renderer.broker_services()))
        docker = FakeDocker()
        bootstrap.create(docker, table, line=lambda n: secrets.token_urlsafe(24), file=lambda n: "-----BEGIN TEST-----")
        trust = {service: json.loads(docker.created[f"prod_{service}_event_trust_v1"])
                 for service in renderer.broker_services()}
        self.assertEqual({s: sorted(t) for s, t in trust.items()}, renderer.event_trust())
        for service in renderer.broker_services():
            signing = json.loads(docker.created[f"prod_{service}_event_signing_v1"])
            for consumer, producers in trust.items():
                if service in producers:
                    self.assertNotIn(signing["private_key"], json.dumps(producers))
        spec = importlib.util.spec_from_file_location("kv_event_signing",
                                                      ROOT / "services/engagement/service/event_signing.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as directory:
            key, trusted = Path(directory) / "key", Path(directory) / "trust"
            key.write_text(docker.created["prod_engagement_event_signing_v1"])
            trusted.write_text(docker.created["prod_points_event_trust_v1"])
            with mock.patch.dict(os.environ, {"KOLOVIBE_EVENT_SIGNING_KEY_FILE": str(key),
                                              "KOLOVIBE_EVENT_TRUST_FILE": str(trusted)}):
                header = module.sign(str(__import__("uuid").uuid4()), "engagement.liked", {"n": 1},
                                     producer="engagement", audience="points")
                public = module._trusted("engagement", header["key_id"])
                self.assertTrue(public)
                with self.assertRaises(module.UnverifiedEvent):
                    module._trusted("content", header["key_id"])  # Points does not trust Content's events

    def test_partial_event_key_set_is_refused(self):
        table = bootstrap.inventory()
        existing = {n for n, k in table.items() if k in ("broker-url", "definitions", "step-up")}
        existing.add("prod_engagement_event_signing_v1")
        with self.assertRaisesRegex(ValueError, "event key set"):
            bootstrap.create(FakeDocker(existing=existing), table)

    def test_half_a_step_up_pair_is_refused(self):
        table = bootstrap.inventory()
        existing = {n for n, k in table.items() if k in ("broker-url", "definitions")} | {bootstrap.STEP_UP_TRUST}
        with self.assertRaisesRegex(ValueError, "step-up"):
            bootstrap.create(FakeDocker(existing=existing), table)

    def test_partial_broker_set_is_refused(self):
        table = bootstrap.inventory()
        with self.assertRaisesRegex(ValueError, "rotate"):
            bootstrap.create(FakeDocker(existing={"prod_points_rabbitmq_url_v1"}), table)

    def test_existing_secrets_are_never_recreated(self):
        table = bootstrap.inventory()
        docker = FakeDocker(existing=set(table))
        self.assertEqual(bootstrap.create(docker, table), [])

    def test_broker_grants_are_the_reviewed_patterns_and_never_wildcards(self):
        document = broker.definitions()
        self.assertEqual({p["user"] for p in document["permissions"]},
                         {"kolovibe_" + s for s in broker.broker_services()})
        for permission in document["permissions"]:
            for key in ("configure", "write", "read"):
                self.assertNotIn(".*", permission[key])
                self.assertTrue(permission[key].startswith("^"))
        self.assertEqual(document["vhosts"][0]["metadata"]["default_queue_type"], "quorum")


class MigrationRunner(unittest.TestCase):
    def test_plan_is_ordered_and_carries_names_never_values(self):
        steps = migrate.plan(jobs())
        self.assertEqual([n for n, _ in steps], jobs()["x-migration-order"])
        name, argv = steps[0]
        self.assertIn("replicated-job", argv)
        self.assertIn("source=prod_identity_db_migrator_v1,target=db_password,uid=10001,gid=10001,mode=0400", argv)
        self.assertEqual(argv[-3:], ["/app/services/identity/manage.py", "migrate", "--noinput"])
        self.assertEqual([n for n, _ in migrate.plan(jobs(), "migrate-finance")][0], "migrate-finance")

    def test_execution_stops_at_the_first_failed_job(self):
        calls = []

        class Result:
            def __init__(self, out=""):
                self.stdout = out

        def run(argv, **kwargs):
            calls.append(argv)
            if argv[:3] == ["docker", "service", "ls"]:
                return Result(migrate.RELAY_SERVICE + " 1/1\n")
            if argv[:3] == ["docker", "service", "ps"]:
                return Result("Failed 1 second ago\n" if "audit" in argv[3] else "Complete 1 second ago\n")
            return Result()

        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(migrate.execute(migrate.plan(jobs()), run=run, sleep=lambda s: None), 1)
        started = [c[4] for c in calls if c[:3] == ["docker", "service", "create"]]
        self.assertEqual(started, ["kolovibe_prod_migrate-identity", "kolovibe_prod_migrate-audit"])


class RelayPreflight(unittest.TestCase):
    """D-01: no migration job starts until the database relay stack is deployed and every task is running."""

    def run_with(self, listing):
        calls = []

        class Result:
            stdout = listing

        def run(argv, **kwargs):
            calls.append(argv)
            return Result()

        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = migrate.execute(migrate.plan(jobs()), run=run, sleep=lambda s: None)
        return code, [c for c in calls if c[:3] == ["docker", "service", "create"]]

    def test_missing_or_starting_relay_stops_before_any_job(self):
        for listing in ("", migrate.RELAY_SERVICE + " 0/1\n", migrate.RELAY_SERVICE + " 2/3\n",
                        migrate.RELAY_SERVICE + " 0/0\n", "kolovibe_prod_data_db-relay-old 1/1\n"):
            with self.subTest(listing=listing):
                self.assertEqual(self.run_with(listing), (1, []))

    def test_running_relay_lets_the_ordered_jobs_start(self):
        self.assertTrue(migrate.relay_ready(lambda argv, **k: type("R", (), {"stdout": migrate.RELAY_SERVICE
                                                                              + " 3/3\n"})()))


class ReadinessProbe(unittest.TestCase):
    """D-04: the image probe connects to loopback and never resolves the Swarm name of its own service."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT / "services"))
        from staging_runtime import probe

        cls.probe = probe

    def test_the_probe_name_is_the_service_name_when_allowed(self):
        self.assertEqual(self.probe.probe_name({"KOLOVIBE_ALLOWED_HOSTS": "api.example.test,gateway",
                                                "KOLOVIBE_SERVICE_NAME": "gateway"}), "gateway")
        self.assertEqual(self.probe.probe_name({"KOLOVIBE_ALLOWED_HOSTS": "finance", "KOLOVIBE_SERVICE_NAME": "finance"}),
                         "finance")
        self.assertEqual(self.probe.probe_name({"KOLOVIBE_ALLOWED_HOSTS": "first.example.test, second",
                                                "KOLOVIBE_SERVICE_NAME": "other"}), "first.example.test")

    def fake(self, status, body):
        seen = {}

        class Response:
            def __init__(self):
                self.status = status

            def read(self, limit):
                return body[:limit]

        class Connection:
            def __init__(self, name, context, timeout):
                seen.update(name=name, verify=context.verify_mode, check_hostname=context.check_hostname)

            def request(self, method, path, headers):
                seen.update(method=method, path=path, headers=headers)

            def getresponse(self):
                return Response()

            def close(self):
                seen["closed"] = True

        return Connection, seen

    def test_loopback_request_presents_the_service_name_as_tls_name_and_host(self):
        import ssl

        with tempfile.TemporaryDirectory() as directory:
            sys.path.insert(0, str(ROOT / "services"))
            from staging_runtime.tests import production_profile as profile_testing

            cert, _ = profile_testing.certificate(Path(directory))
            environ = {"KOLOVIBE_ALLOWED_HOSTS": "gateway,api.example.test", "KOLOVIBE_SERVICE_NAME": "gateway",
                       "KOLOVIBE_INTERNAL_CA_FILE": str(cert)}
            connection, seen = self.fake(200, b'{"status": "ok"}')
            self.assertTrue(self.probe.ready(environ, connection))
            self.assertEqual((seen["name"], seen["path"], seen["headers"]),
                             ("gateway", "/health/ready", {"Host": "gateway:8000"}))
            self.assertEqual((seen["verify"], seen["check_hostname"]), (ssl.CERT_REQUIRED, True))
            self.assertTrue(seen["closed"])
            for status, body in ((503, b'{"status": "unavailable"}'), (301, b""), (200, b'{"status": "no"}')):
                connection, _ = self.fake(status, body)
                self.assertFalse(self.probe.ready(environ, connection))

    def test_the_connection_dials_loopback_and_verifies_the_service_name(self):
        connection = self.probe.LoopbackHTTPSConnection("identity", __import__("ssl").create_default_context(), 1)
        self.assertEqual((connection.host, connection.port, connection.server_name), ("127.0.0.1", 8000, "identity"))
        source = (ROOT / "services/staging_runtime/probe.py").read_text()
        self.assertNotIn("getaddrinfo", source)
        self.assertNotIn("https://{", source)


class RestoreDrillEvidence(unittest.TestCase):
    """D-10: the evidence parser on captured verification output; D-09: drill-only config for Debian/PGDG hosts."""

    ROWS = ("schemas_present|PASS|advertising,audit,business,content,creators,engagement,events,finance,gateway,"
            "identity,moderation,points\n"
            "ownership_d11_002|PASS|none wrong\n"
            "finance_append_only_triggers|PASS|finance_journal_append_only,finance_posting_append_only\n"
            "latest_outbox_identity|PASS|2026-12-20 10:41:07.112+00\n")

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(PRODUCTION / "postgres"))
        sys.dont_write_bytecode, previous = True, sys.dont_write_bytecode
        try:
            import restore_drill_evidence
        finally:
            sys.dont_write_bytecode = previous

        cls.evidence = restore_drill_evidence

    def test_quiet_output_parses_to_one_check_per_row(self):
        document = self.evidence.evidence("2026-12-20 10:45:00+00", 0, 5, 12, 17, self.ROWS)
        self.assertEqual(document["result"], "PASS")
        self.assertEqual([c["check"] for c in document["checks"]],
                         ["schemas_present", "ownership_d11_002", "finance_append_only_triggers",
                          "latest_outbox_identity"])
        self.assertEqual(document["seconds"], {"restore_fetch": 5, "wal_replay_and_promote": 7, "verification": 5,
                                               "total": 17})
        self.assertTrue(document["within_rto_target"])

    def test_pset_chatter_captured_on_20_december_fails_closed_instead_of_crashing(self):
        noisy = "Output format is unaligned.\nField separator is \"|\".\nTuples only is on.\n" + self.ROWS
        document = self.evidence.evidence("t", 0, 1, 2, 3, noisy)
        self.assertEqual(document["result"], "FAIL")
        self.assertEqual(document["checks"][-1]["check"], "unparsed_output")
        self.assertIn("Output format is unaligned.", document["checks"][-1]["detail"])
        self.assertEqual(self.evidence.evidence("t", 0, 1, 2, 3, "")["checks"][0]["check"], "no_output")
        failing = self.ROWS.replace("ownership_d11_002|PASS", "ownership_d11_002|FAIL")
        self.assertEqual(self.evidence.evidence("t", 0, 1, 2, 3, failing)["result"], "FAIL")

    def test_info_rows_are_evidence_not_unparsed_output(self):
        """E-02: the verification prints INFO rows (row estimates, latest outbox); they must not fail the drill."""
        rows = self.ROWS + "rows_finance|INFO|120 estimated rows (run ANALYZE first)\n"
        document = self.evidence.evidence("t", 0, 1, 2, 3, rows)
        self.assertEqual(document["result"], "PASS")
        self.assertNotIn("unparsed_output", [c["check"] for c in document["checks"]])
        self.assertIn("rows_finance", [c["check"] for c in document["checks"]])

    def test_info_rows_alone_do_not_count_as_successful_verification(self):
        document = self.evidence.evidence("t", 0, 1, 2, 3, "rows_finance|INFO|120 estimated rows\n")
        self.assertEqual(document["result"], "FAIL")
        self.assertEqual([c["result"] for c in document["checks"]], ["INFO", "FAIL"])

    def test_recovery_failure_writes_failed_evidence(self):
        for startup in ("fails", "starts"):
            with self.subTest(startup=startup), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                tools = root / "bin"
                tools.mkdir()
                commands = {
                    "pgbackrest": "exit 0",
                    "pg_config": 'dirname "$0"',
                    "pg_controldata": "exit 0",
                    "pg_ctl": 'case "$*" in *start) [ "$DRILL_TEST_STARTUP" = starts ] ;; *status) exit 1 ;; esac',
                    "psql": "exit 1",
                }
                for name, body in commands.items():
                    executable = tools / name
                    executable.write_text(f"#!/bin/sh\n{body}\n")
                    executable.chmod(0o700)
                evidence = root / "evidence.json"
                env = {"PATH": f"{tools}:{Path(sys.executable).parent}:/usr/bin:/bin",
                       "TMPDIR": directory, "DRILL_TEST_STARTUP": startup}
                result = subprocess.run(
                    ["bash", str(PRODUCTION / "postgres/restore_drill.sh"), "--target-time", "t",
                     "--scratch", str(root / "scratch"), "--evidence", str(evidence)],
                    env=env, capture_output=True, text=True, timeout=15)
                self.assertEqual(result.returncode, 1, result.stderr)
                document = json.loads(evidence.read_text())
                self.assertEqual(document["result"], "FAIL")
                self.assertEqual(document["checks"][0]["check"], "restore_recovery")

    def test_drill_copies_the_primary_limits_and_stops_waiting_if_recovery_ends(self):
        """E-02: recovery refuses a lower max_connections than the primary; an ended server must not hang the drill."""
        script = (PRODUCTION / "postgres/restore_drill.sh").read_text()
        self.assertIn('pg_controldata" "$SCRATCH"', script)
        for setting in ("max_connections", "max_worker_processes", "max_wal_senders", "max_prepared_transactions",
                        "max_locks_per_transaction"):
            self.assertIn(f'print "{setting} = "', script)
        self.assertIn('pg_ctl" -D "$SCRATCH" status', script)

    def test_main_writes_the_evidence_file_and_exit_status(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "evidence.json"
            with contextlib.redirect_stdout(io.StringIO()):
                code = self.evidence.main([str(path), "t", "0", "1", "2", "3"], stdin=io.StringIO(self.ROWS))
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(path.read_text())["result"], "PASS")

    def test_drill_script_uses_quiet_unaligned_psql_and_writes_drill_only_config(self):
        script = (PRODUCTION / "postgres/restore_drill.sh").read_text()
        for line in script.splitlines():
            if re.search(r"\bpsql -h", line):
                self.assertIn(" -X -q ", line, line)
        self.assertIn("-A -t -F '|'", script)
        self.assertIn('if [ ! -e "$SCRATCH/postgresql.conf" ]', script)
        self.assertIn('"local all $(id -un) peer"', script)
        self.assertIn("restore_drill_evidence.py", script)

    @unittest.skipUnless(shutil.which("initdb") and shutil.which("pg_ctl") and hasattr(__import__("os"), "geteuid")
                         and __import__("os").geteuid() != 0, "PostgreSQL server tools and a non-root user needed")
    def test_drill_runs_on_a_restored_copy_without_configuration_files(self):
        """A stand-in `pgbackrest` copies a cluster whose configuration was removed, as on a Debian/PGDG host."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            subprocess.run(["initdb", "-A", "peer", "-D", str(source)], check=True, capture_output=True)
            for name in ("postgresql.conf", "pg_hba.conf", "pg_ident.conf"):
                (source / name).unlink()
            tools = root / "bin"
            tools.mkdir()
            fake = tools / "pgbackrest"
            fake.write_text("#!/bin/sh\nfor a; do case $a in --pg1-path=*) dest=${a#--pg1-path=};; esac; done\n"
                            f"cp -a '{source}/.' \"$dest\"/\n")
            fake.chmod(0o755)
            evidence = root / "evidence.json"
            environment = {"PATH": f"{tools}:{Path(shutil.which('pg_ctl')).parent}:/usr/bin:/bin",
                           "HOME": directory}
            result = subprocess.run(["bash", str(PRODUCTION / "postgres/restore_drill.sh"), "--target-time", "t",
                                     "--scratch", str(root / "scratch"), "--evidence", str(evidence)],
                                    env=environment, capture_output=True, text=True, timeout=300)
            document = json.loads(evidence.read_text())
            # A fresh cluster has no KoloVibe schemas, so the checks FAIL, but every row parses and evidence exists.
            self.assertEqual(result.returncode, 1, result.stderr[-2000:])
            self.assertNotIn("unparsed_output", [c["check"] for c in document["checks"]])
            self.assertEqual(document["checks"][0]["check"], "schemas_present")
            self.assertIn("verification_sql", [c["check"] for c in document["checks"]])  # recorded, not lost


class ReleaseManifest(unittest.TestCase):
    def example(self):
        return json.loads((PRODUCTION / "release/example-release-manifest.json").read_text())

    def test_example_has_the_documented_shape(self):
        manifest.validate(self.example(), check_files=False)

    def test_tags_and_shared_digests_are_refused(self):
        bad = self.example()
        bad["images"]["web"] = "ghcr.io/markcino/kolovibe/web:latest"
        with self.assertRaisesRegex(ValueError, "latest"):
            manifest.validate(bad, check_files=False)
        bad = self.example()
        bad["images"]["media_worker"] = bad["images"]["services"].replace("services", "media-worker")
        with self.assertRaisesRegex(ValueError, "different digest"):
            manifest.validate(bad, check_files=False)

    def test_a_draft_binds_this_checkout_and_exports_only_image_inputs(self):
        drafted = manifest.draft("a" * 40, "test-release", self.example()["images"])
        exported = manifest.environment(drafted)
        self.assertEqual(set(exported), {name for name, _ in manifest.IMAGES.values()})
        drafted["files_sha256"]["infra/production/stack/production.yml"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "files_sha256"):
            manifest.validate(drafted)


if __name__ == "__main__":
    unittest.main()
