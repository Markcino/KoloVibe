"""Render the OVHcloud Option B (DEC-P2-20) production Swarm stack and migration jobs from one reviewed table.

PREPARED, NOT PROVEN. The output has never been deployed, and nothing here contacts Docker, a host or a provider.

    python3 scripts/ops/render_production_stack.py           # rewrite infra/production/stack/*.yml
    python3 scripts/ops/render_production_stack.py --check   # fail if the committed files differ (used by tests)

Every provider or sizing value stays a `${NAME:?...}` input that `docker stack deploy` refuses to run without. Each
name is listed once in infra/production/owner-inputs.env.template. Image inputs must come from a release manifest
(infra/production/release/), which pins every image by digest.

Worker and job roles, and the job intervals and batch limits, are reused from the reviewed staging tables
(services/staging_runtime/roles.py, infra/swarm/staging-aws.yml), so production runs no role staging has not reviewed.
"""

import argparse
from pathlib import Path
import re
import sys

import yaml

ROOT = Path(__file__).resolve().parents[2]
STACK_DIR = ROOT / "infra/production/stack"
PRODUCTION = STACK_DIR / "production.yml"
MIGRATIONS = STACK_DIR / "migrations.yml"
# D-01 (local control test, 20 December 2026): the database relay is its own stack, deployed before the migrations,
# because the migration jobs and every application process reach PostgreSQL only through its `kolovibe-db` alias.
DATA_RELAY = STACK_DIR / "data-relay.yml"
AWS_STACK = ROOT / "infra/swarm/staging-aws.yml"

UID = "10001"
# The tmpfs mount target inside every read-only container; Swarm creates a fresh in-memory filesystem per task.
# It is not a host temporary file, which is what Bandit B108 warns about.
CONTAINER_TMP = "/tmp"  # nosec B108
# D-03: `docker stack deploy` ignores the compose `tmpfs:` key (it is a `docker compose` key), which left /tmp
# read-only. A long-form `type: tmpfs` volume is the form the stack loader turns into a Swarm tmpfs mount.
SQUID_TMPFS = ("/var/run/squid", "/var/spool/squid", "/var/log/squid")

API_SERVICES = ("gateway", "identity", "audit", "creators", "content", "moderation",
                "business", "engagement", "points", "finance", "events", "advertising")
# DEC-P2-20 Option B placement (architecture section 5). The owner maps each label to a real node.
NODE = {"gateway": "m1", "identity": "m1", "audit": "m1", "web": "m1",
        "creators": "m2", "content": "m2", "moderation": "m2",
        "business": "m3", "engagement": "m3", "points": "m3", "finance": "m3", "events": "m3", "advertising": "m3"}
BROKER_NODES = ("m1", "m2", "m3")
# Ordered migration run (one-off job per service; the console's `migrate-web` runs last, D-02). Gateway has no models. Identity and Audit first: every other service
# records identities and audit evidence, so their schemas must be current before any producer's new code starts.
MIGRATION_ORDER = ("identity", "audit", "creators", "content", "moderation", "business", "engagement", "points",
                   "finance", "events", "advertising")

# Networks are created once by infra/production/host/40-swarm.sh (encrypted overlays). Only `egress` is not internal.
NETWORKS = {"services": "kolovibe_prod_services", "data": "kolovibe_prod_data",
            "messaging": "kolovibe_prod_messaging", "r2": "kolovibe_prod_r2", "egress": "kolovibe_prod_egress"}
SHARED_SECRETS = {"internal_ca": "prod_internal_ca_v1", "db_ca": "prod_db_ca_v1", "rabbitmq_ca": "prod_rmq_ca_v1"}
BASE_KINDS = (("django_key", "django"), ("db_password", "db"), ("tls_cert", "tls_cert"), ("tls_key", "tls_key"),
              ("caller_keys", "callers"), ("probe_token", "probe"))
# Service -> extra (target, secret purpose, environment variable). Mirrors staging.yml and the R1 rollout table
# (scripts/ops/kolovibe_cluster.py r1_rollout_table) so the runtime reads the same files.
EXTRA = {
    "gateway": (("trusted_peers", "trusted_peers", "KOLOVIBE_TRUSTED_PEERS_FILE"),
                ("outbound_key", "outbound", "KOLOVIBE_OUTBOUND_KEY_FILE"),
                # The Gateway reads the same recorded approvals as Identity when the account capability is on.
                ("account_approvals", "approvals", "KOLOVIBE_ACCOUNT_APPROVAL_FILE")),
    "identity": (("smtp_user", "smtp_user", "KOLOVIBE_SMTP_USER_FILE"),
                 ("smtp_password", "smtp_password", "KOLOVIBE_SMTP_PASSWORD_FILE"),
                 ("mfa_encryption_key", "mfa_encryption", "KOLOVIBE_MFA_ENCRYPTION_KEY_FILE"),
                 ("audit_signing_key", "audit_signing", "KOLOVIBE_OUTBOUND_KEY_FILE"),
                 ("audit_peers", "audit_peers", "KOLOVIBE_TRUSTED_PEERS_FILE"),
                 ("account_approvals", "approvals", "KOLOVIBE_ACCOUNT_APPROVAL_FILE")),
    "content": (("r2_access_key", "r2_access_key", "KOLOVIBE_R2_ACCESS_KEY_FILE"),
                ("r2_secret_key", "r2_secret_key", "KOLOVIBE_R2_SECRET_KEY_FILE")),
    # E-04 (local end-to-end test, 21 December 2026): Engagement asks Creators who receives a notification
    # (service/notification_context.py), so without these the `notifications` capability could never be switched on.
    # The peers file names Creators only; Creators' callers file must list this key.
    "engagement": (("outbound_key", "outbound", "KOLOVIBE_OUTBOUND_KEY_FILE"),
                   ("trusted_peers", "trusted_peers", "KOLOVIBE_TRUSTED_PEERS_FILE")),
    "points": (("outbound_key", "outbound", "KOLOVIBE_OUTBOUND_KEY_FILE"),
               ("trusted_peers", "audit_peers", "KOLOVIBE_TRUSTED_PEERS_FILE")),
    "moderation": (("outbound_key", "outbound", "KOLOVIBE_OUTBOUND_KEY_FILE"),
                   ("trusted_peers", "audit_peers", "KOLOVIBE_TRUSTED_PEERS_FILE")),
}
# SEC-02 (ADR-SEC-002) step-up attestation keys, mounted on the API process only (no worker signs or verifies them):
# Identity holds the private Ed25519 signing key, Finance the matching public key in the trust file.
API_ONLY = {
    "identity": (("step_up_signing_key", "step_up_signing", "KOLOVIBE_STEP_UP_SIGNING_KEY_FILE"),),
    "finance": (("step_up_trust", "step_up_trust", "KOLOVIBE_STEP_UP_TRUST_FILE"),),
}
# D-08: signed RabbitMQ events (DEC-P2-21 item 4, service/event_signing.py). Every process that holds its service's
# broker account also holds that service's own Ed25519 event signing key and its trust file (the public keys of the
# producers it accepts). The key gives a process no more than the broker account it already holds: publishing as its
# own service. Producers per consumer are the reviewed table of scripts/ops/generate_r1_secrets.py
# (PROPOSED_EVENT_TRUST), narrowed to the services that run a broker process in this stack.
EVENT_KEYS = (("event_signing_key", "event_signing", "KOLOVIBE_EVENT_SIGNING_KEY_FILE"),
              ("event_trust", "event_trust", "KOLOVIBE_EVENT_TRUST_FILE"))
# E-09a/b (local retest of 21 to 25 December 2026): Identity accepts only signed privacy replies, and every consumer
# accepts a valid signed message on every route, so every broker-connected process publishes signed. Without this the
# legacy-route replies of Engagement, Creators, Business, Moderation and Content went out unsigned, Identity refused
# them, and no approved deletion or export could finish. The trust table above already names each producer.
PUBLISH_MODE = "signed"
# Production activation is an owner decision (production reuses the staging capability variables). No input has a
# default that opens anything: the switches are required 0/1 inputs, and each capability list is a required input
# whose empty value keeps every capability of that service closed. A switch is rendered only on the services the
# runtime accepts it on (services/staging_runtime/__init__.py); everywhere else it is a literal "0".
SWITCHES = (
    ("KOLOVIBE_STAGING_ACCOUNTS", "PROD_ACCOUNTS_ENABLED", ("gateway", "identity")),
    ("KOLOVIBE_STAGING_PRIVILEGED", "PROD_PRIVILEGED_ENABLED", ("gateway", "identity")),
    ("KOLOVIBE_STAGING_CREATOR_ONBOARDING", "PROD_CREATOR_ONBOARDING_ENABLED", ("gateway", "creators")),
)
# Services whose API process publishes to the broker (the reviewed staging set). Business, Finance, Events and
# Advertising publish only from their E-09 erasure-only processes below, never from their API.
BROKER_APIS = ("content", "engagement", "points")
# E-09 (owner decision of 21 December 2026, "Add erasure-only workers"): Identity's erasure and export fan-out reaches
# these four services, so each runs an erasure-only queue worker and the dispatcher that returns its replies to
# Identity. They carry exactly the worker-only `privacy_erasure` capability, which opens no route: every feature of
# these services stays closed, and outside local development their workers accept only Identity's two privacy requests
# (services/<service>/service/broker.py, celery_app.py). No AWS staging process exists for these roles, so the
# commands are built here; the dispatcher reuses the reviewed Decision C dispatcher interval and batch limit
# (`creators-dispatch` in infra/swarm/staging-aws.yml).
PRIVACY_ERASURE_SERVICES = ("business", "finance", "events", "advertising")
PRIVACY_ERASURE_CAPABILITY = "privacy_erasure"
PRIVACY_ERASURE_DISPATCH_TEMPLATE = "creators-dispatch"
# Finance, Events and Advertising build their broker connection with explicit connect, publish and confirm timeouts
# (service/broker.py). They are infrastructure values with no default: owner inputs.
BROKER_TIMEOUTS = (("KOLOVIBE_BROKER_CONNECT_TIMEOUT_SECONDS", "PROD_BROKER_CONNECT_TIMEOUT_SECONDS",
                    "owner broker connect timeout in whole seconds"),
                   ("KOLOVIBE_BROKER_PUBLISH_TIMEOUT_SECONDS", "PROD_BROKER_PUBLISH_TIMEOUT_SECONDS",
                    "owner broker publish timeout in whole seconds"),
                   ("KOLOVIBE_BROKER_CONFIRM_TIMEOUT_SECONDS", "PROD_BROKER_CONFIRM_TIMEOUT_SECONDS",
                    "owner broker confirm timeout in whole seconds"))
TIMEOUT_SERVICES = ("finance", "events", "advertising")
# Audit-delivery jobs that sign to Audit with their own key, distinct from their API's (D13-002).
AUDIT_JOB_KEYS = ("content-audit", "creators-audit")
R2_PROXY_URL = "http://kolovibe-r2-proxy:3128"
RMQ_UID = "${RABBITMQ_IMAGE_UID:?reviewed image uid}"


def var(name, why):
    return "${%s:?%s}" % (name, why)


def tier(name):
    return {"limits": {"cpus": var(name + "_CPU_LIMIT", "owner approved CPU limit"),
                       "memory": var(name + "_MEMORY_LIMIT", "owner approved memory limit")},
            "reservations": {"cpus": var(name + "_CPU_RESERVATION", "owner approved CPU reservation"),
                             "memory": var(name + "_MEMORY_RESERVATION", "owner approved memory reservation")}}


def placement(node):
    return {"constraints": ["node.labels.kolovibe.node == " + node]}


def rollout(order="stop-first"):
    return {"update_config": {"parallelism": 1, "order": order, "failure_action": "rollback", "monitor": "60s",
                              "max_failure_ratio": 0},
            "rollback_config": {"parallelism": 1, "order": order, "monitor": "60s"},
            # D-06: Swarm stops an unhealthy task and the process exits 0, which `on-failure` never restarts. `any`
            # restarts whatever the exit code, without a give-up limit, so a task returns once a dependency it lost
            # (database, broker, peer) is back. A crashing new image is still caught by the update rollback.
            "restart_policy": {"condition": "any", "delay": "10s"}}


def mount(source, target, uid=UID, mode=0o400):
    return Flow(source=source, target=target, uid=uid, gid=uid, mode=Octal(mode))


def extras(service, api):
    return EXTRA.get(service, ()) + (API_ONLY.get(service, ()) if api else ())


def service_secrets(service, *, api=False):
    mounts = [mount(f"prod_{service}_{purpose}_v1", target) for target, purpose in BASE_KINDS]
    mounts += [mount(f"prod_{service}_{purpose}_v1", target) for target, purpose, _ in extras(service, api)]
    mounts += [mount(SHARED_SECRETS["internal_ca"], "internal_ca"), mount(SHARED_SECRETS["db_ca"], "db_ca")]
    return mounts


def broker_mounts(service):
    return [mount(f"prod_{service}_rabbitmq_url_v1", "rabbitmq_url"),
            mount(SHARED_SECRETS["rabbitmq_ca"], "rabbitmq_ca")] + [
        mount(f"prod_{service}_{purpose}_v1", target) for target, purpose, _ in EVENT_KEYS]


def broker_services():
    """Services with at least one broker-connected process in this stack (the event signers and verifiers)."""
    return sorted(set(BROKER_APIS) | {service for name, service, _, kind in worker_table()
                                      if kind == "celery" or name.endswith("-dispatch")})


def event_trust():
    """{consumer: sorted producers} its event trust file names: the reviewed table, narrowed to this stack."""
    sys.path[:0] = [str(ROOT / "scripts/ops")]
    from generate_r1_secrets import PROPOSED_EVENT_TRUST

    signers = set(broker_services())
    trust = {consumer: sorted(set(PROPOSED_EVENT_TRUST.get(consumer, ())) & signers) for consumer in sorted(signers)}
    # E-09: an erasure-only worker accepts Identity alone, so its trust file names Identity alone (Events' reviewed
    # Finance payment-fact trust is not needed while money stays closed).
    for consumer in PRIVACY_ERASURE_SERVICES:
        if consumer in trust:
            trust[consumer] = [producer for producer in trust[consumer] if producer == "identity"]
    return trust


def capability_inputs():
    """The services whose capability set is an owner input: every service the policy gives any capability to.

    Finance, Events and Advertising have none (money and advertising stay closed; production_closed refuses any),
    so theirs is a literal empty set rather than an input. A worker-only capability (`privacy_erasure`, E-09) is never
    an input: only the erasure-only processes carry it, as a literal.
    """
    sys.path[:0] = [str(ROOT / "services")]
    from staging_runtime import capabilities

    worker_only = frozenset(capabilities.WORKER_CAPABILITIES)
    return {service: bool(capabilities.APPLICABLE[service] - worker_only) for service in API_SERVICES}


def optional_var(name, why):
    """Required to be set (Docker refuses an unset name), but an empty value keeps the feature closed."""
    return "${%s?%s}" % (name, why)


APP_RELEASE_INPUTS = {
    "APP_LINK_ORIGIN": "owner https app link origin",
    "APP_LINK_IOS_APP_ID": "approved Apple app identifier",
    "APP_LINK_ANDROID_PACKAGE": "approved Android package",
    "APP_LINK_ANDROID_SHA256": "approved Android signing fingerprints",
    "APP_MIN_VERSION_IOS": "owner minimum iOS version",
    "APP_LATEST_VERSION_IOS": "owner latest iOS version",
    "APP_STORE_URL_IOS": "approved iOS store URL",
    "APP_MIN_VERSION_ANDROID": "owner minimum Android version",
    "APP_LATEST_VERSION_ANDROID": "owner latest Android version",
    "APP_STORE_URL_ANDROID": "approved Android store URL",
}
EXPORT_WINDOW = optional_var("PROD_EXPORT_RETRIEVAL_SECONDS", "owner access export retrieval window in seconds")


def capability_environment(service):
    env = {}
    for variable, name, services in SWITCHES:
        env[variable] = var(name, "owner activation decision, 0 or 1") if service in services else "0"
    env["KOLOVIBE_STAGING_CAPABILITIES"] = (
        optional_var(f"PROD_{service.upper()}_CAPABILITIES", "owner activation decision, empty keeps it closed")
        if capability_inputs()[service] else "")
    return env


def environment(service, *, broker=False, migration=False, api=False):
    env = {
        "KOLOVIBE_ENV": "production",
        "DJANGO_DEBUG": "0",
        "KOLOVIBE_SERVICE_NAME": service,
        # The console calls the Gateway as https://gateway:8000, so the Gateway also answers to its service name.
        # Each process's own name comes first: the image probe (staging_runtime.probe) connects to loopback and
        # presents it as Host and TLS name (D-04), and the service certificate carries it.
        "KOLOVIBE_ALLOWED_HOSTS": "gateway," + var("PROD_API_HOSTNAME", "approved public API hostname")
        if service == "gateway" else service,
        "DJANGO_SECRET_KEY_FILE": "/run/secrets/django_key",
        "KOLOVIBE_DB_NAME": var("PROD_DB_NAME", "approved production database name"),
        # Network alias of the db-relay service; the PostgreSQL server certificate carries this name (verify-full).
        "KOLOVIBE_DB_HOST": "kolovibe-db",
        "KOLOVIBE_DB_PORT": "5432",
        "KOLOVIBE_DB_USER": f"kolovibe_{service}_" + ("migrator" if migration else "app"),
        "KOLOVIBE_DB_PASSWORD_FILE": "/run/secrets/db_password",
        "KOLOVIBE_DB_SSLROOTCERT": "/run/secrets/db_ca",
        "KOLOVIBE_INTERNAL_CA_FILE": "/run/secrets/internal_ca",
        "KOLOVIBE_TLS_CERT_FILE": "/run/secrets/tls_cert",
        "KOLOVIBE_TLS_KEY_FILE": "/run/secrets/tls_key",
        "KOLOVIBE_CALLER_KEYS_FILE": "/run/secrets/caller_keys",
        "KOLOVIBE_PROBE_TOKEN_FILE": "/run/secrets/probe_token",
    }
    if migration:
        # database_options() accepts only the service's own owner role (D11-002), so objects are owned by it.
        env["KOLOVIBE_DB_MIGRATION_ROLE"] = f"kolovibe_{service}"
        return env
    env.update(capability_environment(service))
    for target, _, name in extras(service, api):
        env[name] = "/run/secrets/" + target
    if service == "gateway":
        env["KOLOVIBE_TRUSTED_CLIENT_IP_HEADER"] = "CF-Connecting-IP"
        env.update({f"KOLOVIBE_{name}": optional_var(f"PROD_{name}", reason)
                    for name, reason in APP_RELEASE_INPUTS.items()})
    if service == "identity":
        env.update({"KOLOVIBE_SMTP_HOST": var("PROD_SMTP_HOST", "approved transactional mail host"),
                    "KOLOVIBE_SMTP_PORT": var("PROD_SMTP_PORT", "approved transactional mail port"),
                    "KOLOVIBE_FROM_EMAIL": var("PROD_FROM_EMAIL", "approved sender address")})
        if api:
            env["KOLOVIBE_EXPORT_RETRIEVAL_SECONDS"] = EXPORT_WINDOW
    if service == "content":
        env.update({"KOLOVIBE_R2_ACCOUNT_ID": var("PROD_R2_ACCOUNT_ID", "R2 account identifier (not a secret)"),
                    "KOLOVIBE_R2_MEDIA_BUCKET": var("PROD_R2_MEDIA_BUCKET", "private production R2 bucket"),
                    "KOLOVIBE_R2_HTTPS_PROXY": R2_PROXY_URL})
    if broker:
        env["KOLOVIBE_RABBITMQ_URL_FILE"] = "/run/secrets/rabbitmq_url"
        env["KOLOVIBE_RABBITMQ_CA_FILE"] = "/run/secrets/rabbitmq_ca"
        for target, _, name in EVENT_KEYS:
            env[name] = "/run/secrets/" + target
        env["KOLOVIBE_EVENT_PUBLISH_MODE"] = PUBLISH_MODE
    return env


def tmpfs(*targets):
    return [Flow(type="tmpfs", target=target) for target in targets]


def hardened(image):
    return {"image": image, "user": f"{UID}:{UID}", "read_only": True, "volumes": tmpfs(CONTAINER_TMP),
            "cap_drop": ["ALL"], "stop_grace_period": "40s"}


def networks_for(service, *, broker):
    names = ["services", "data"]
    if broker:
        names.append("messaging")
    if service == "content":
        names.append("r2")
    if service == "identity":
        names.append("egress")  # transactional mail and push leave from Identity only (DOCKER-USER allowlist)
    return names


SHARED_IMAGE = var("KOLOVIBE_IMAGE", "release manifest services digest required")
API_HEALTH = {"test": ["CMD", "python", "-m", "staging_runtime.probe"], "interval": "30s", "timeout": "10s",
              "retries": 3, "start_period": "60s"}


def api(service):
    broker = service in BROKER_APIS
    definition = hardened(SHARED_IMAGE)
    definition.update({
        "networks": networks_for(service, broker=broker),
        "environment": environment(service, broker=broker, api=True),
        "secrets": service_secrets(service, api=True) + (broker_mounts(service) if broker else []),
        "healthcheck": API_HEALTH,
        "deploy": {"replicas": 1, "placement": placement(NODE[service]), "resources": tier("API"), **rollout()},
    })
    return definition


def worker_table():
    """(name, service, command) for every reviewed role, with the staging-reviewed interval and batch limit."""
    sys.path[:0] = [str(ROOT / "services")]
    from staging_runtime import roles

    aws = yaml.safe_load(AWS_STACK.read_text())["services"]
    by_role = {}
    for name, definition in aws.items():
        role = definition["command"][1]
        service = definition["environment"]["KOLOVIBE_SERVICE_NAME"]
        by_role[(service, role)] = (name, definition["command"])
    missing = set(roles.ROLES) - set(by_role) - roles.PRODUCTION_ONLY_ROLES
    if missing:
        raise ValueError("A reviewed role has no staging-reviewed process definition: " + repr(sorted(missing)))
    dispatch = aws[PRIVACY_ERASURE_DISPATCH_TEMPLATE]["command"]
    # The erasure-only roles and the Points reply dispatcher (E-09c) have no AWS staging process: built here.
    for service, role in sorted(roles.PRODUCTION_ONLY_ROLES):
        if (service, role) in by_role:
            raise ValueError("A production-only role must not also have a staging process: " + service + "/" + role)
        kind = roles.ROLES[(service, role)][1]
        if kind == "celery":
            by_role[(service, role)] = (f"{service}-consumer", ["--role", role])
        else:
            by_role[(service, role)] = (f"{service}-dispatch", ["--role", role] + dispatch[2:])
    return sorted((name, service, command, roles.ROLES[(service, role)][1])
                  for (service, role), (name, command) in by_role.items())


def worker(name, service, command, kind):
    media = name == "media-worker"
    broker = service in BROKER_APIS or (kind == "celery") or name.endswith("-dispatch")
    image = var("KOLOVIBE_MEDIA_IMAGE", "release manifest media worker digest required") if media else SHARED_IMAGE
    definition = hardened(image)
    env = environment(service, broker=broker)
    if (service, command[1]) == ("identity", "consumer"):
        env["KOLOVIBE_EXPORT_RETRIEVAL_SECONDS"] = EXPORT_WINDOW
    if service in PRIVACY_ERASURE_SERVICES:
        env["KOLOVIBE_STAGING_CAPABILITIES"] = PRIVACY_ERASURE_CAPABILITY
        if service in TIMEOUT_SERVICES:
            env.update({variable: var(name, why) for variable, name, why in BROKER_TIMEOUTS})
    secrets = service_secrets(service) + (broker_mounts(service) if broker else [])
    networks = networks_for(service, broker=broker)
    if service == "content" and not media:
        networks.remove("r2")  # only the media worker has a route to the R2 egress proxy
    if name in AUDIT_JOB_KEYS:
        secrets = [s for s in secrets if s["target"] not in ("outbound_key", "trusted_peers")]
        secrets += [mount(f"prod_{name.replace('-', '_')}_outbound_v1", "outbound_key"),
                    mount(f"prod_{name.replace('-', '_')}_peers_v1", "trusted_peers")]
        env.update(KOLOVIBE_OUTBOUND_KEY_FILE="/run/secrets/outbound_key",
                   KOLOVIBE_TRUSTED_PEERS_FILE="/run/secrets/trusted_peers")
    definition.update({
        "command": command,
        "networks": networks,
        "environment": env,
        "secrets": secrets,
        # Workers serve no HTTP port. This checks that the mounted configuration still loads and the role is still
        # approved; it does not prove the loop is making progress (KOLOVIBE_SIGNAL lines and alerts cover that).
        "healthcheck": {"test": ["CMD", "python", "-m", "staging_runtime.launch", "--check-settings",
                                 "--role", command[1]],
                        "interval": "60s", "timeout": "20s", "retries": 3, "start_period": "60s"},
        "deploy": {"replicas": 1, "placement": placement(NODE[service]),
                   "resources": tier("MEDIA" if media else "WORKER"), **rollout()},
    })
    return definition


WEB_HEALTH = ["CMD", "python", "-m", "web.healthcheck"]


def console(*, migration=False):
    definition = hardened(var("KOLOVIBE_WEB_IMAGE", "release manifest console digest required"))
    definition.update({
        "networks": {"services": {"aliases": ["web"]}, "data": {}},
        "environment": {
            "KOLOVIBE_ENV": "production",
            "KOLOVIBE_GATEWAY_URL": "https://gateway:8000",
            "KOLOVIBE_WEB_ALLOWED_HOSTS": var("PROD_CONSOLE_HOSTNAME", "privileged staff console hostname"),
            "KOLOVIBE_WEB_DB_NAME": var("PROD_DB_NAME", "approved production database name"),
            "KOLOVIBE_WEB_DB_HOST": "kolovibe-db",
            "KOLOVIBE_WEB_DB_PORT": "5432",
            "KOLOVIBE_WEB_DB_USER": "kolovibe_web_app",
            "KOLOVIBE_WEB_SECRET_KEY_FILE": "/run/secrets/web_django_key",
            "KOLOVIBE_WEB_TOKEN_KEY_FILE": "/run/secrets/web_token_key",
            "KOLOVIBE_WEB_DB_PASSWORD_FILE": "/run/secrets/web_db_password",
            "KOLOVIBE_WEB_DB_CA_FILE": "/run/secrets/web_db_ca",
            "KOLOVIBE_WEB_GATEWAY_CA_FILE": "/run/secrets/web_gateway_ca",
        },
        "secrets": [mount("prod_web_django_v1", "web_django_key"), mount("prod_web_token_v1", "web_token_key"),
                    mount("prod_web_db_v1", "web_db_password"), mount(SHARED_SECRETS["db_ca"], "web_db_ca"),
                    mount(SHARED_SECRETS["internal_ca"], "web_gateway_ca"),
                    mount("prod_web_tls_cert_v1", "web_tls_cert"), mount("prod_web_tls_key_v1", "web_tls_key")],
        # The console's own probe (apps/web_django/web/healthcheck.py) sends an approved Host and
        # X-Forwarded-Proto: https, which the production profile requires; the stack states it explicitly.
        "healthcheck": {"test": WEB_HEALTH,
                        "interval": "30s", "timeout": "5s", "retries": 3, "start_period": "30s"},
        "deploy": {"replicas": 1, "placement": placement(NODE["web"]), "resources": tier("CONSOLE"), **rollout()},
    })
    if not migration:
        definition["environment"].update(
            KOLOVIBE_COMMENT_POLICY_VERSION=optional_var("PROD_COMMENT_POLICY_VERSION", "owner comment policy version"),
            KOLOVIBE_PHOTO_POLICY_VERSION=optional_var("PROD_PHOTO_POLICY_VERSION", "owner profile photo policy version"),
            KOLOVIBE_IMAGE_PREVIEW_ORIGIN=optional_var("PROD_IMAGE_PREVIEW_ORIGIN", "owner https image preview origin"),
        )
    return definition


def broker_node(index, node):
    name = f"rabbitmq-{index}"
    return {
        "image": var("RABBITMQ_IMAGE", "release manifest reviewed DHI RabbitMQ digest required"),
        "hostname": name,
        # The reviewed image's own unprivileged rabbitmq user, read from the exact digest (never root).
        "user": RMQ_UID + ":" + RMQ_UID,
        "read_only": True,
        "cap_drop": ["ALL"],
        "stop_grace_period": "120s",
        "networks": {"messaging": {"aliases": [name, "kolovibe-rabbitmq"]}},  # cert SANs: both names
        "configs": [Flow(source="rabbitmq_conf", target="/etc/rabbitmq/rabbitmq.conf", mode=Octal(0o444)),
                    Flow(source="rabbitmq_plugins", target="/etc/rabbitmq/enabled_plugins", mode=Octal(0o444))],
        "secrets": [mount(SHARED_SECRETS["rabbitmq_ca"], "rmq_ca", uid=RMQ_UID),
                    mount(f"prod_rmq_{index}_tls_cert_v1", "rmq_cert", uid=RMQ_UID),
                    mount(f"prod_rmq_{index}_tls_key_v1", "rmq_key", uid=RMQ_UID),
                    mount("prod_rmq_definitions_v1", "rmq_definitions", uid=RMQ_UID),
                    # Verify the absolute target on the exact DHI digest before activation (runbook gate G-7).
                    mount("prod_rmq_erlang_cookie_v1", "/var/lib/rabbitmq/.erlang.cookie", uid=RMQ_UID)],
        "volumes": [f"rabbitmq_{index}_data:/var/lib/rabbitmq"] + tmpfs(CONTAINER_TMP),
        # E-01 (local end-to-end test, 21 December 2026): `ping`, not `check_running`. Swarm publishes a member's
        # DNS name only once its task is healthy, and `check_running` passes only after peer discovery has found the
        # other members, so on a first deploy no member ever became healthy and the cluster never formed. `ping`
        # passes once the Erlang node answers, which lets the names appear; clients still retry until the broker
        # accepts connections. Proven locally: three members clustered within 30 s with `ping`, never with
        # `check_running`.
        "healthcheck": {"test": ["CMD", "rabbitmq-diagnostics", "-q", "ping"], "interval": "30s",
                        "timeout": "20s", "retries": 5, "start_period": "120s"},
        # A broker member is never rescheduled elsewhere: its volume lives on one node. Upgrade one member at a
        # time with the rolling procedure in the runbook, never by redeploying all three together.
        "deploy": {"replicas": 1, "endpoint_mode": "dnsrr", "placement": placement(node),
                   "resources": tier("BROKER"), **rollout()},
    }


def edge_bridge():
    return {
        "image": var("EDGE_BRIDGE_IMAGE", "release manifest reviewed haproxy digest required"),
        # gid 33 (www-data on Ubuntu) owns the sockets, so host Nginx can connect and nothing else on the host can.
        "user": "99:33",
        "read_only": True,
        "cap_drop": ["ALL"],
        "networks": ["services"],
        "configs": [Flow(source="edge_haproxy", target="/usr/local/etc/haproxy/haproxy.cfg", mode=Octal(0o444))],
        # The single reviewed host path: host Nginx reaches Gateway and the console only through these sockets.
        "volumes": [Flow(type="bind", source="/srv/kolovibe-edge/run", target="/relay")] + tmpfs(CONTAINER_TMP),
        "healthcheck": {"test": ["CMD", "haproxy", "-c", "-q", "-f", "/usr/local/etc/haproxy/haproxy.cfg"],
                        "interval": "30s", "timeout": "5s", "retries": 3, "start_period": "10s"},
        "deploy": {"mode": "global", "placement": {"constraints": ["node.labels.kolovibe.ingress == true"]},
                   "resources": tier("EDGE"), **rollout()},
    }


def db_relay():
    return {
        "image": var("EDGE_BRIDGE_IMAGE", "release manifest reviewed haproxy digest required"),
        "user": "99:99",
        "read_only": True,
        "volumes": tmpfs(CONTAINER_TMP),
        "cap_drop": ["ALL"],
        # TCP passthrough: libpq verifies the PostgreSQL certificate end to end (sslmode=verify-full, SAN kolovibe-db).
        "networks": {"data": {"aliases": ["kolovibe-db"]}, "egress": {}},
        "configs": [Flow(source="db_relay_haproxy", target="/usr/local/etc/haproxy/haproxy.cfg", mode=Octal(0o444))],
        "healthcheck": {"test": ["CMD", "haproxy", "-c", "-q", "-f", "/usr/local/etc/haproxy/haproxy.cfg"],
                        "interval": "30s", "timeout": "5s", "retries": 3, "start_period": "10s"},
        "deploy": {"mode": "global", "placement": {"constraints": ["node.role == manager"]},
                   "resources": tier("EDGE"), **rollout()},
    }


def r2_proxy():
    return {
        "image": var("R2_PROXY_IMAGE", "release manifest reviewed squid digest required"),
        "user": "13:13",
        "read_only": True,
        "volumes": tmpfs(CONTAINER_TMP, *SQUID_TMPFS),
        "cap_drop": ["ALL"],
        "networks": {"r2": {"aliases": ["kolovibe-r2-proxy"]}, "egress": {}},
        "configs": [Flow(source="r2_proxy_squid", target="/etc/squid/squid.conf", mode=Octal(0o444))],
        "healthcheck": {"test": ["CMD", "squid", "-k", "parse", "-f", "/etc/squid/squid.conf"],
                        "interval": "60s", "timeout": "10s", "retries": 3, "start_period": "20s"},
        "deploy": {"replicas": 1, "placement": placement(NODE["content"]), "resources": tier("EDGE"),
                   **rollout()},
    }


HEADER = """# GENERATED by scripts/ops/render_production_stack.py. Do not edit by hand: change the renderer and re-run it.
# KoloVibe production, OVHcloud Option B (DEC-P2-20): three schedulable managers labelled kolovibe.node=m1|m2|m3.
# PREPARED, NOT PROVEN: never deployed. Every required dollar-brace input is an owner input listed in
# infra/production/owner-inputs.env.template; image inputs come only from a validated release manifest.
# Validate offline: python3 scripts/validate_production_stack.py --inputs <rendered owner inputs>
"""


class Flow(dict):
    """A mapping written on one line (secret and config mounts)."""


class Octal(int):
    """A file mode written as a YAML 1.1 octal literal (0400), as in infra/swarm/staging.yml."""


class _Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data):
        return True


_Dumper.add_representer(Flow, lambda d, v: d.represent_mapping("tag:yaml.org,2002:map", v.items(), flow_style=True))
_Dumper.add_representer(Octal, lambda d, v: d.represent_scalar("tag:yaml.org,2002:int", "0%o" % int(v)))
_Dumper.add_representer(list, lambda d, v: d.represent_sequence(
    "tag:yaml.org,2002:seq", v, flow_style=all(isinstance(i, (str, int)) for i in v)))


def dump(document):
    return yaml.dump(document, Dumper=_Dumper, sort_keys=False, width=4096, default_flow_style=False)


def production():
    services = {name: api(name) for name in API_SERVICES}
    for name, service, command, kind in worker_table():
        services[name] = worker(name, service, command, kind)
    services["web"] = console()
    for index, node in enumerate(BROKER_NODES, 1):
        services[f"rabbitmq-{index}"] = broker_node(index, node)
    services["edge-bridge"] = edge_bridge()
    services["r2-proxy"] = r2_proxy()
    secrets = sorted({s["source"] for d in services.values() for s in d.get("secrets", ())})
    return {
        "version": "3.8",
        "services": services,
        "networks": {key: {"external": True, "name": value} for key, value in NETWORKS.items()},
        "configs": {
            "rabbitmq_conf": {"name": var("RABBITMQ_CONF_VERSION", "rendered config version"), "file": "../rendered/rabbitmq.conf"},
            "rabbitmq_plugins": {"name": "kolovibe_rabbitmq_plugins_v1", "file": "../rabbitmq/enabled_plugins"},
            "edge_haproxy": {"name": "kolovibe_edge_haproxy_v1", "file": "../edge/edge-haproxy.cfg"},
            "r2_proxy_squid": {"name": var("R2_PROXY_CONF_VERSION", "rendered config version"),
                               "file": "../rendered/r2-proxy-squid.conf"},
        },
        "volumes": {f"rabbitmq_{index}_data": {} for index in range(1, len(BROKER_NODES) + 1)},
        "secrets": {name: {"external": True} for name in secrets},
    }


def data_relay():
    """The database relay alone (D-01): deployed and healthy before any migration job or application process."""
    return {
        "version": "3.8",
        "services": {"db-relay": db_relay()},
        "networks": {key: {"external": True, "name": NETWORKS[key]} for key in ("data", "egress")},
        "configs": {"db_relay_haproxy": {"name": var("DB_RELAY_CONF_VERSION", "rendered config version"),
                                         "file": "../rendered/db-relay-haproxy.cfg"}},
    }


def web_migration():
    """The console's migration job (D-02): its migration login, acting as the `web` schema owner role."""
    definition = hardened(var("KOLOVIBE_WEB_IMAGE", "release manifest console digest required"))
    environment = console(migration=True)["environment"]
    environment.update(KOLOVIBE_WEB_DB_USER="kolovibe_web_migrator", KOLOVIBE_WEB_DB_MIGRATION_ROLE="kolovibe_web")
    # The production console profile loads its own key files and both CAs even for `migrate`; no TLS pair is needed.
    secrets = [mount("prod_web_django_v1", "web_django_key"), mount("prod_web_token_v1", "web_token_key"),
               mount("prod_web_db_migrator_v1", "web_db_password"), mount(SHARED_SECRETS["db_ca"], "web_db_ca"),
               mount(SHARED_SECRETS["internal_ca"], "web_gateway_ca")]
    definition.update({
        "entrypoint": ["python", "/app/web/manage.py"],
        "command": ["migrate", "--noinput"],
        "networks": ["data"],
        "environment": environment,
        "secrets": secrets,
        "healthcheck": {"disable": True},
        "deploy": {"mode": "replicated-job", "placement": placement(NODE["web"]),
                   "resources": tier("MIGRATION"), "restart_policy": {"condition": "none"}},
    })
    return definition


def migrations():
    services = {}
    for service in MIGRATION_ORDER:
        definition = hardened(SHARED_IMAGE)
        definition.update({
            "entrypoint": ["python", f"/app/services/{service}/manage.py"],
            "command": ["migrate", "--noinput"],
            "networks": ["data"],
            "environment": environment(service, migration=True),
            # The production profile (staging_runtime.configure) loads the service's TLS pair, caller map, probe
            # token and internal CA even for `migrate`, so the job mounts them; its database login is the migrator.
            "secrets": [mount(f"prod_{service}_{purpose}_v1", target) for target, purpose in BASE_KINDS
                        if target != "db_password"]
                       + [mount(f"prod_{service}_db_migrator_v1", "db_password"),
                          mount(SHARED_SECRETS["internal_ca"], "internal_ca"), mount(SHARED_SECRETS["db_ca"], "db_ca")],
            # A one-shot job has no long-lived port; Swarm reports completion instead of health.
            "healthcheck": {"disable": True},
            "deploy": {"mode": "replicated-job", "placement": placement(NODE[service]),
                       "resources": tier("MIGRATION"), "restart_policy": {"condition": "none"}},
        })
        services["migrate-" + service] = definition
    services["migrate-web"] = web_migration()
    secrets = sorted({s["source"] for d in services.values() for s in d["secrets"]})
    return {
        "version": "3.8",
        "x-migration-order": ["migrate-" + service for service in MIGRATION_ORDER + ("web",)],
        "services": services,
        "networks": {"data": {"external": True, "name": NETWORKS["data"]}},
        "secrets": {name: {"external": True} for name in secrets},
    }


MIGRATION_HEADER = """# GENERATED by scripts/ops/render_production_stack.py. Do not edit by hand.
# One-off, ordered migration jobs. Never `docker stack deploy` this file (that would start every job at once):
# scripts/ops/production_migrate.py runs them one at a time in x-migration-order and stops at the first failure.
# Each job connects with its service's MIGRATION login and acts as the schema owner role (D11-002). PREPARED, NOT PROVEN.
"""


DATA_RELAY_HEADER = """# GENERATED by scripts/ops/render_production_stack.py. Do not edit by hand.
# The database relay, deployed as its own stack (kolovibe_prod_data) BEFORE the migration jobs and the application
# stack: its `kolovibe-db` alias is the only database route on the data overlay, and Swarm publishes the alias only
# once the relay task is healthy (D-01, local control test of 20 December 2026). PREPARED, NOT PROVEN.
"""


def rendered():
    return {PRODUCTION: HEADER + dump(production()), MIGRATIONS: MIGRATION_HEADER + dump(migrations()),
            DATA_RELAY: DATA_RELAY_HEADER + dump(data_relay())}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail if the committed files are not the rendering")
    args = parser.parse_args(argv)
    stale = []
    for path, text in rendered().items():
        if args.check:
            if not path.is_file() or path.read_text() != text:
                stale.append(str(path.relative_to(ROOT)))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
    if stale:
        print("Stale generated stack files (re-run the renderer): " + ", ".join(stale), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
