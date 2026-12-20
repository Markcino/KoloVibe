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
        self.assertEqual(len(services), 12 + 18 + 7)
        self.assertEqual(v.validate_migrations(jobs())[0], "migrate-identity")
        self.assertEqual(len(jobs()["services"]), 11)

    def test_raw_text_refuses_latest_tags_defaults_and_literal_images(self):
        for text in ("image: x:latest\n", "a: ${X:-fallback}\n", "a: ${X}\n", "image: ghcr.io/x/y@sha256:" + "a" * 64,
                     "a: ${X:?owner-approved value}\n"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                v.check_raw(text, "test")

    def test_only_capability_lists_may_be_set_empty(self):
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

    def test_every_image_is_a_digest_and_no_file_mentions_latest(self):
        for path in (v.STACK, v.MIGRATIONS):
            self.assertNotIn(":latest", path.read_text())
        for definition in stack()["services"].values():
            self.assertRegex(definition["image"], v.DIGEST + "$")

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
        self.assertEqual(hosts, ["SAMPLE", "gateway"])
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
        for definition in jobs()["services"].values():
            environment = definition["environment"]
            targets = {s["target"] for s in definition["secrets"]}
            self.assertEqual(targets, v.MIGRATION_TARGETS)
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
            for path in (v.STACK, v.MIGRATIONS):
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
            if path.is_file() and "rendered" not in path.parts:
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
            if argv[:3] == ["docker", "service", "ps"]:
                return Result("Failed 1 second ago\n" if "audit" in argv[3] else "Complete 1 second ago\n")
            return Result()

        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(migrate.execute(migrate.plan(jobs()), run=run, sleep=lambda s: None), 1)
        started = [c[4] for c in calls if c[:3] == ["docker", "service", "create"]]
        self.assertEqual(started, ["kolovibe_prod_migrate-identity", "kolovibe_prod_migrate-audit"])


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
