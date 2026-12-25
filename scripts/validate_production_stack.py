"""Validate the production Swarm stack and migration jobs offline. Contacts no Docker daemon, host or provider.

    # structure only, with labelled SAMPLE inputs (CI and review): proves invariants, says nothing about real values
    python3 scripts/validate_production_stack.py --structure-only
    # with the real rendered owner inputs file, before any deploy
    python3 scripts/validate_production_stack.py --inputs /etc/kolovibe/owner-inputs.env

A pass means the files keep the reviewed invariants. It is not deployment, capacity or production acceptance.
"""

import argparse
import json
from pathlib import Path
import re
import sys

import yaml

ROOT = Path(__file__).resolve().parents[1]
STACK = ROOT / "infra/production/stack/production.yml"
MIGRATIONS = ROOT / "infra/production/stack/migrations.yml"
DATA_RELAY = ROOT / "infra/production/stack/data-relay.yml"
EDGE_CONFIG = ROOT / "infra/production/edge/edge-haproxy.cfg"
OWNER_INPUTS = ROOT / "infra/production/owner-inputs.env.template"
BROKER_TEMPLATE = ROOT / "infra/production/rabbitmq/definitions.template.json"
POLICY_VERSION_RULE = ROOT / "apps/web_django/web/policy_versions.py"
CATALOGUE = ROOT / "packages/contracts/events/catalogue.yaml"
REQUIRED_INPUT = re.compile(r"\$\{([A-Z][A-Z0-9_]*):\?[^}]*\}")
# The inputs that must be set but may be empty (`${NAME?reason}`). Empty keeps a capability or console action
# unavailable. Every other input is `${NAME:?reason}`.
EMPTY_ALLOWED_NAME = re.compile(
    r"PROD_(?:[A-Z]+_CAPABILITIES|COMMENT_POLICY_VERSION|PHOTO_POLICY_VERSION|IMAGE_PREVIEW_ORIGIN"
    r"|APP_LINK_(?:ORIGIN|IOS_APP_ID|ANDROID_PACKAGE|ANDROID_SHA256)"
    r"|APP_(?:MIN_VERSION|LATEST_VERSION|STORE_URL)_(?:IOS|ANDROID)|EXPORT_RETRIEVAL_SECONDS)")
EMPTY_ALLOWED_INPUT = re.compile(r"\$\{" + EMPTY_ALLOWED_NAME.pattern + r"\?[^}]*\}")
ANY_REQUIRED = re.compile(r"\$\{([A-Z][A-Z0-9_]*):?\?[^}]*\}")
# Docker's own interpolation misreads a hyphen inside a `:?` message as a default, so messages stay plain words.
REQUIRED_MESSAGE = re.compile(r"\$\{[A-Z][A-Z0-9_]*:?\?[A-Za-z0-9 ,.()]+\}")
ANY_INPUT = re.compile(r"\$\{[^}]*\}")
PLACEHOLDER = "<OWNER_VALUE>"
DIGEST = r"@sha256:[0-9a-f]{64}"
SERVICES_IMAGE = r"ghcr\.io/markcino/kolovibe/services" + DIGEST
MEDIA_IMAGE = r"ghcr\.io/markcino/kolovibe/media-worker" + DIGEST
API_SERVICES = ("gateway", "identity", "audit", "creators", "content", "moderation",
                "business", "engagement", "points", "finance", "events", "advertising")
INFRA = ("web", "rabbitmq-1", "rabbitmq-2", "rabbitmq-3", "edge-bridge", "r2-proxy")  # db-relay: data-relay.yml
EGRESS_ALLOWED = ("db-relay", "r2-proxy")  # plus Identity's own processes (mail and push)
CREDENTIAL_KEY = re.compile(r"(PASSWORD|SECRET|SECRET_KEY|TOKEN|_KEY|COOKIE|CALLERS|PEERS|RABBITMQ_URL|APPROVALS?)$")
NODES = ("m1", "m2", "m3")
# Owner activation switches and the services the runtime accepts each on (services/staging_runtime/__init__.py).
SWITCHES = {"KOLOVIBE_STAGING_ACCOUNTS": ("gateway", "identity"), "KOLOVIBE_STAGING_PRIVILEGED": ("gateway", "identity"),
            "KOLOVIBE_STAGING_CREATOR_ONBOARDING": ("gateway", "creators")}
MONEY_AND_ADVERTISING = ("finance", "advertising", "events")
# E-09 (owner decision of 21 December 2026, "Add erasure-only workers"): each of these services runs exactly an
# erasure-only queue worker and its reply dispatcher. They carry exactly the worker-only `privacy_erasure` capability
# (no other process may), reach only the database and the broker besides the service overlay, and hold a broker
# account limited to their own queue plus writing replies to Identity's exchange.
PRIVACY_ERASURE_SERVICES = ("business", "finance", "events", "advertising")
PRIVACY_ERASURE_CAPABILITY = "privacy_erasure"
PRIVACY_ERASURE_NETWORKS = ["services", "data", "messaging"]
# Their broker grants: (configure, write, read). Own queue and exchange only; the only other write is Identity's
# exchange, for the replies. Finance's reviewed payment-fact write to the Events exchange is not granted.
PRIVACY_ERASURE_GRANTS = {
    service: (rf"^kolovibe\.{service}$", rf"^(kolovibe\.{service}|kolovibe\.identity)$", rf"^kolovibe\.{service}$")
    for service in PRIVACY_ERASURE_SERVICES}
BROKER_TIMEOUTS = {"KOLOVIBE_BROKER_CONNECT_TIMEOUT_SECONDS": "PROD_BROKER_CONNECT_TIMEOUT_SECONDS",
                   "KOLOVIBE_BROKER_PUBLISH_TIMEOUT_SECONDS": "PROD_BROKER_PUBLISH_TIMEOUT_SECONDS",
                   "KOLOVIBE_BROKER_CONFIRM_TIMEOUT_SECONDS": "PROD_BROKER_CONFIRM_TIMEOUT_SECONDS"}
WEB_ENVIRONMENT = ("KOLOVIBE_ENV", "KOLOVIBE_GATEWAY_URL", "KOLOVIBE_WEB_ALLOWED_HOSTS", "KOLOVIBE_WEB_DB_NAME",
                   "KOLOVIBE_WEB_DB_HOST", "KOLOVIBE_WEB_DB_USER", "KOLOVIBE_WEB_SECRET_KEY_FILE",
                   "KOLOVIBE_WEB_TOKEN_KEY_FILE", "KOLOVIBE_WEB_DB_PASSWORD_FILE", "KOLOVIBE_WEB_DB_CA_FILE",
                   "KOLOVIBE_WEB_GATEWAY_CA_FILE")
# What the production profile loads for `manage.py migrate` (no capability is on in a migration job).
MIGRATION_TARGETS = {"django_key", "db_password", "tls_cert", "tls_key", "caller_keys", "probe_token", "internal_ca",
                     "db_ca"}
WEB_HEALTH = ["CMD", "python", "-m", "web.healthcheck"]
# D-02: what the console production profile loads for `manage.py migrate` (no TLS pair: it serves nothing).
# (mount target, Swarm secret name): names only, never values.
WEB_MIGRATION_SECRETS = dict(zip(
    ("web_django_key", "web_token_key", "web_db_password", "web_db_ca", "web_gateway_ca"),
    ("prod_web_django_v1", "prod_web_token_v1", "prod_web_db_migrator_v1", "prod_db_ca_v1", "prod_internal_ca_v1")))
# D-03: the only writable paths in a read-only container are these tmpfs volumes (`docker stack deploy` ignores the
# compose `tmpfs:` key, so that key is refused). /tmp everywhere; Squid's runtime directories on the R2 proxy only.
# An in-memory mount target inside the container, not a host temporary file (Bandit B108).
CONTAINER_TMP = "/tmp"  # nosec B108
TMPFS_TARGETS = {"r2-proxy": (CONTAINER_TMP, "/var/run/squid", "/var/spool/squid", "/var/log/squid")}
# D-08: (target, secret purpose, variable) of the signed-event key files (service/event_signing.py).
EVENT_KEYS = (("event_signing_key", "event_signing", "KOLOVIBE_EVENT_SIGNING_KEY_FILE"),
              ("event_trust", "event_trust", "KOLOVIBE_EVENT_TRUST_FILE"))
# SEC-02: (service, target, secret, variable). Only that service's API process holds it.
STEP_UP = (("identity", "step_up_signing_key", "prod_identity_step_up_signing_v1", "KOLOVIBE_STEP_UP_SIGNING_KEY_FILE"),
           ("finance", "step_up_trust", "prod_finance_step_up_trust_v1", "KOLOVIBE_STEP_UP_TRUST_FILE"))


def memory_bytes(value):
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)([kKmMgG]?)(?:[iI]?[bB])?", str(value))
    if not match:
        raise ValueError("Memory budgets must be positive K/M/G quantities: " + str(value))
    return float(match[1]) * {"": 1, "k": 1024, "m": 1024 ** 2, "g": 1024 ** 3}[match[2].lower()]


def cpus(value):
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", str(value)) or float(value) <= 0:
        raise ValueError("CPU budgets must be positive decimals: " + str(value))
    return float(value)


def check_raw(text, where):
    """Invariants on the unrendered text: every input is required, and no image is a tag."""
    for token in ANY_INPUT.findall(text):
        if not (REQUIRED_INPUT.fullmatch(token) or EMPTY_ALLOWED_INPUT.fullmatch(token)):
            raise ValueError(f"{where}: input {token} must be required (${{NAME:?reason}}), never defaulted")
        if not REQUIRED_MESSAGE.fullmatch(token):
            raise ValueError(f"{where}: input {token} message must be plain words (Docker misparses '-' and others)")
    if re.search(r":latest\b", text):
        raise ValueError(f"{where}: a :latest tag is refused")
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("image:") and not REQUIRED_INPUT.fullmatch(stripped.split(None, 1)[-1]):
            raise ValueError(f"{where}: images come only from release-manifest inputs: {stripped}")


def load_stack(path, values):
    text = Path(path).read_text()
    check_raw(text, Path(path).name)

    def replace(match):
        value = values.get(match[1])
        empty_allowed = EMPTY_ALLOWED_INPUT.fullmatch(match[0]) is not None
        if value is None or PLACEHOLDER in value or (not value and not empty_allowed):
            raise ValueError(f"Missing owner input: {match[1]}")
        allowed = r"[A-Za-z0-9_.:/@,=+?&%~-]+" if match[1] in {
            "PROD_APP_STORE_URL_IOS", "PROD_APP_STORE_URL_ANDROID"} else r"[A-Za-z0-9_.:/@,=+-]+"
        if value and not re.fullmatch(allowed, value):
            raise ValueError(f"Owner input {match[1]} has characters a stack value must not carry")
        if empty_allowed:
            # The offline validator substitutes before loading YAML. Preserve environment strings just as Docker does.
            return f"'{value}'"
        return value

    return yaml.safe_load(ANY_REQUIRED.sub(replace, text))


def policy_versions():
    """The console's own policy version rule (E-16): one file, loaded without Django, so both refuse the same values."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("kolovibe_console_policy_versions", POLICY_VERSION_RULE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_policy_versions(environment):
    """Empty keeps decisions off by design; anything else must be a version the console can cite."""
    rule = policy_versions()
    for key in ("KOLOVIBE_COMMENT_POLICY_VERSION", "KOLOVIBE_PHOTO_POLICY_VERSION"):
        value = environment.get(key, "")
        if rule.state(value if isinstance(value, str) else str(value)) == rule.MISCONFIGURED:
            raise ValueError(f"web: {key} is malformed (the console would switch decisions off): use {rule.DESCRIPTION},"
                             " or leave it empty to keep decisions off")


def owner_input_names(path=OWNER_INPUTS):
    return set(re.findall(r"^([A-Z][A-Z0-9_]*)=", Path(path).read_text(), re.M))


def sample_inputs():
    """Clearly fake values that only satisfy the syntax: for structural validation, never for deployment."""
    values = {name: "SAMPLE" for name in owner_input_names()}
    for name in values:
        if name.endswith("_MEMORY_LIMIT"):
            values[name] = "2G"
        elif name.endswith("_MEMORY_RESERVATION"):
            values[name] = "1G"
        elif name.endswith("_CPU_LIMIT"):
            values[name] = "2"
        elif name.endswith("_CPU_RESERVATION"):
            values[name] = "1"
        elif EMPTY_ALLOWED_NAME.fullmatch(name):
            values[name] = ""  # every optional feature closed
        elif name.endswith("_ENABLED"):
            values[name] = "0"
        elif name.endswith("_TIMEOUT_SECONDS"):
            values[name] = "1"
    values.update({
        "KOLOVIBE_IMAGE": "ghcr.io/markcino/kolovibe/services@sha256:" + "1" * 64,
        "KOLOVIBE_MEDIA_IMAGE": "ghcr.io/markcino/kolovibe/media-worker@sha256:" + "2" * 64,
        "KOLOVIBE_WEB_IMAGE": "ghcr.io/markcino/kolovibe/web@sha256:" + "3" * 64,
        "RABBITMQ_IMAGE": "dhi.io/rabbitmq@sha256:" + "4" * 64,
        "EDGE_BRIDGE_IMAGE": "haproxy@sha256:" + "5" * 64,
        "R2_PROXY_IMAGE": "squid@sha256:" + "6" * 64,
        "RABBITMQ_IMAGE_UID": "65532",
    })
    return values


def expected_workers():
    sys.path[:0] = [str(ROOT / "services")]
    from staging_runtime import roles

    return roles.ROLES


def capability_policy():
    sys.path[:0] = [str(ROOT / "services")]
    from staging_runtime import capabilities

    return capabilities


def check_activation(name, service, environment, *, erasure_only=False):
    """The owner activation inputs: valid, only where the runtime accepts them, closed for money and advertising.

    An E-09 erasure-only process carries exactly `privacy_erasure` and every switch off; no other process carries it.
    Returns (accounts, privileged, capability set) so the caller can derive the trusted-peer requirements.
    """
    policy = capability_policy()
    flags = {}
    for variable, services in SWITCHES.items():
        value = environment.get(variable)
        value = None if value is None or isinstance(value, bool) else str(value)  # the offline loader reads 0 as int
        if value not in ("0", "1"):
            raise ValueError(f"{name}: {variable} must be set to 0 or 1 (an owner activation decision)")
        if service not in services and value != "0":
            raise ValueError(f"{name}: {variable} is accepted only on {', '.join(services)}")
        flags[variable] = value == "1"
    raw = environment.get("KOLOVIBE_STAGING_CAPABILITIES")
    if raw is None:
        raise ValueError(f"{name}: KOLOVIBE_STAGING_CAPABILITIES must be set (empty keeps every capability closed)")
    try:
        caps = policy.parse(raw)
        policy.check(service, caps, accounts=flags["KOLOVIBE_STAGING_ACCOUNTS"],
                     privileged=flags["KOLOVIBE_STAGING_PRIVILEGED"])
    except RuntimeError as error:
        raise ValueError(f"{name}: capability inputs refused: {error}") from None
    if erasure_only:
        if caps != {PRIVACY_ERASURE_CAPABILITY} or any(flags.values()):
            raise ValueError(f"{name}: an erasure-only process carries exactly {PRIVACY_ERASURE_CAPABILITY} and no "
                             "switch (E-09)")
        return False, False, caps
    if PRIVACY_ERASURE_CAPABILITY in caps:
        raise ValueError(f"{name}: {PRIVACY_ERASURE_CAPABILITY} belongs only to the erasure-only processes (E-09)")
    if service in MONEY_AND_ADVERTISING and caps:
        raise ValueError(f"{name}: money and advertising capabilities stay closed in production")
    return flags["KOLOVIBE_STAGING_ACCOUNTS"], flags["KOLOVIBE_STAGING_PRIVILEGED"], caps


def trusted_peer_requirements(stack):
    """{service: sorted keys its trusted-peers file must hold exactly}, derived from the activation inputs."""
    policy = capability_policy()
    required = {}
    for service in API_SERVICES:
        accounts, privileged, caps = check_activation(service, service, stack["services"][service]["environment"])
        # The runtime's own rule (staging_runtime.capabilities.trusted_peers): Identity with privileged sessions needs
        # Audit as well as the peers its capabilities call (D-11).
        peers = set(policy.trusted_peers(service, caps, accounts=accounts, privileged=privileged))
        if peers:
            required[service] = sorted(peers)
    return dict(sorted(required.items()))


def describe_peers(peers):
    """Render the trusted-peer table from the fixed service names only, never from a value read from the inputs."""
    names = sorted(set(API_SERVICES) | {"audit"})
    lines = []
    for service in names:
        keys = set(peers.get(service, ()))
        unknown = keys - set(names)
        if unknown:
            raise ValueError("unexpected trusted peer name for " + service)
        if keys:
            lines.append(service + ": " + ", ".join(name for name in names if name in keys))
    return "; ".join(lines)


def uid_of(user):
    match = re.fullmatch(r"([0-9]+):([0-9]+)", str(user or ""))
    if not match or match[1] == "0":
        raise ValueError("Every service must run as an explicit non-root numeric uid:gid")
    return match[1]


def check_common(name, definition, stack, *, job=False):
    image = str(definition.get("image", ""))
    if not re.search(DIGEST + "$", image) or ":latest" in image:
        raise ValueError(f"{name}: image must be pinned by sha256 digest")
    for key in ("ports", "privileged", "network_mode", "pid", "ipc", "devices", "cap_add", "security_opt"):
        if definition.get(key):
            raise ValueError(f"{name}: {key} is not allowed")
    if definition.get("cap_drop") != ["ALL"]:
        raise ValueError(f"{name}: cap_drop must be [ALL]")
    if definition.get("read_only") is not True:
        raise ValueError(f"{name}: the root filesystem must be read-only")
    if "tmpfs" in definition:
        raise ValueError(f"{name}: `docker stack deploy` ignores the tmpfs key; use a type: tmpfs volume")
    check_tmpfs(name, definition)
    uid = uid_of(definition.get("user"))
    health = definition.get("healthcheck") or {}
    if job:
        if health != {"disable": True}:
            raise ValueError(f"{name}: a one-shot job reports completion, not health")
    elif health.get("disable") or not health.get("test") or not health.get("interval") or not health.get("retries"):
        raise ValueError(f"{name}: every long-running service needs a healthcheck")
    deploy = definition.get("deploy") or {}
    resources = deploy.get("resources") or {}
    limits, reserve = resources.get("limits") or {}, resources.get("reservations") or {}
    if not all(limits.get(k) for k in ("cpus", "memory")) or not all(reserve.get(k) for k in ("cpus", "memory")):
        raise ValueError(f"{name}: CPU and memory limits and reservations are all required")
    if memory_bytes(reserve["memory"]) > memory_bytes(limits["memory"]) or cpus(reserve["cpus"]) > cpus(limits["cpus"]):
        raise ValueError(f"{name}: a reservation exceeds its limit")
    if not job:
        update = deploy.get("update_config") or {}
        if update.get("failure_action") != "rollback" or not deploy.get("rollback_config"):
            raise ValueError(f"{name}: updates must roll back automatically on failure")
        restart = deploy.get("restart_policy") or {}
        if restart.get("condition") != "any" or not restart.get("delay") or "max_attempts" in restart:
            raise ValueError(f"{name}: a long-running task restarts on any exit, after a delay, without a give-up "
                             "limit (an unhealthy task is stopped with exit 0, D-06)")
    environment = definition.get("environment") or {}
    for key, value in environment.items():
        if CREDENTIAL_KEY.search(key) and not key.endswith("_FILE"):
            raise ValueError(f"{name}: {key} looks like a credential; mount it as a secret file")
        if key.endswith("_FILE") and not str(value).startswith("/run/secrets/"):
            raise ValueError(f"{name}: {key} must point into /run/secrets")
    targets = {s.get("target") for s in definition.get("secrets") or () if isinstance(s, dict)}
    for key, value in environment.items():
        if key.endswith("_FILE") and str(value).removeprefix("/run/secrets/") not in targets:
            raise ValueError(f"{name}: {key} names a file no secret mounts")
    for secret in definition.get("secrets") or ():
        if not isinstance(secret, dict) or stack["secrets"].get(secret["source"]) != {"external": True}:
            raise ValueError(f"{name}: secrets must be long-form mounts of external secrets")
        if not secret["source"].startswith("prod_"):
            raise ValueError(f"{name}: production secret names start with prod_")
        if secret.get("mode") != 0o400 or str(secret.get("uid")) != uid or str(secret.get("gid")) != uid:
            raise ValueError(f"{name}: secret {secret['target']} must be 0400 and owned by the service user only")
    networks = definition.get("networks") or ()
    for network in networks:
        if not stack["networks"].get(network, {}).get("external"):
            raise ValueError(f"{name}: network {network} must be an existing external overlay")
    return networks


def check_tmpfs(name, definition):
    """The writable tmpfs volumes are exactly the reviewed targets, in order; nothing else is a tmpfs."""
    found = [v for v in definition.get("volumes") or () if isinstance(v, dict) and v.get("type") == "tmpfs"]
    expected = [{"type": "tmpfs", "target": t} for t in TMPFS_TARGETS.get(name, (CONTAINER_TMP,))]
    if found != expected:
        raise ValueError(f"{name}: tmpfs volumes must be exactly " + ", ".join(v["target"] for v in expected))


def persistent_volumes(definition):
    return [v for v in definition.get("volumes") or () if not (isinstance(v, dict) and v.get("type") == "tmpfs")]


def check_edge_config(path=EDGE_CONFIG):
    """D-12: the edge bridge resolves its upstream service names at run time and may start before they resolve."""
    text = Path(path).read_text()
    lines = [line.split("#", 1)[0].split() for line in text.splitlines()]
    sections = {tuple(fields[:2]) for fields in lines if fields}
    if ("resolvers", "docker") not in sections or ["nameserver", "swarm", "127.0.0.11:53"] not in lines:
        raise ValueError("edge-bridge: a `resolvers docker` section must use Swarm's embedded DNS (127.0.0.11)")
    defaults = [fields for fields in lines if fields[:1] == ["default-server"]]
    servers = [fields for fields in lines if fields[:1] == ["server"]]
    if len(defaults) != 1 or not servers:
        raise ValueError("edge-bridge: one default-server line must cover every upstream server")
    options = defaults[0]
    if "resolvers" not in options or options[options.index("resolvers") + 1] != "docker" \
            or "init-addr" not in options or options[options.index("init-addr") + 1] != "none":
        # E-03: `init-addr none` exactly; a libc lookup makes `haproxy -c` (the health check) block on a missing name.
        raise ValueError("edge-bridge: upstreams resolve at run time (resolvers docker) and start unresolved "
                         "(init-addr none, with no libc lookup) instead of exiting")
    for fields in servers:
        if "init-addr" in fields or "resolvers" in fields:
            raise ValueError("edge-bridge: a server line must not override the run-time resolution defaults")


def check_event_keys(name, service, targets, environment, broker):
    """D-08: a broker-connected process holds exactly its own service's event signing key and trust file."""
    for target, purpose, variable in EVENT_KEYS:
        holds = target in targets or variable in environment
        if holds != broker or (holds and (targets.get(target) != f"prod_{service}_{purpose}_v1"
                                          or environment.get(variable) != "/run/secrets/" + target)):
            raise ValueError(f"{name}: every broker-connected process, and only those, mounts its own service's "
                             f"{target} file")
    # E-09a/b: Identity accepts only signed privacy replies, so every broker-connected process publishes signed.
    mode = environment.get("KOLOVIBE_EVENT_PUBLISH_MODE")
    if (mode == "signed") != broker or (mode is not None and mode != "signed"):
        raise ValueError(f"{name}: every broker-connected process, and only those, publishes signed events "
                         "(KOLOVIBE_EVENT_PUBLISH_MODE=signed)")
    if "KOLOVIBE_LEGACY_EVENT_TYPES" in environment:
        raise ValueError(f"{name}: unsigned acceptance is widened only by a reviewed per-route cut-over record")


# Decision C: the routes Identity asks on and the routes it is answered on (catalogue `events`).
ERASURE_REQUEST_TYPES = {"erasure": ("privacy.erasure_requested", "kolovibe.identity.privacy.erasure_requested.v1"),
                         "export": ("privacy.export_requested", "kolovibe.identity.privacy.export_requested.v1")}
ERASURE_REPLY_SUFFIXES = {"erasure": "privacy.erasure_confirmed", "export": "privacy.export_delivered"}


def erasure_contract(path=CATALOGUE):
    """{participant: (request queue, request exchange, reply queue, reply exchange)} from the event catalogue.

    The single source for who Identity must ask: every service the catalogue names as a consumer of Identity's
    erasure request, which must also take its export request and answer both on Identity's own route.
    """
    routes = yaml.safe_load(Path(path).read_text())["events"]
    found = {}
    for kind, types in ERASURE_REQUEST_TYPES.items():
        found[kind] = {r["consumer"]: (r["queue"], r["exchange"]) for r in routes
                       if r["producer"] == "identity" and r["event_type"] in types}
        replies = {r["producer"]: (r["queue"], r["exchange"]) for r in routes
                   if r["consumer"] == "identity" and r["event_type"] in (ERASURE_REPLY_SUFFIXES[kind],
                                           f"kolovibe.{r['producer']}.{ERASURE_REPLY_SUFFIXES[kind]}.v1")}
        if set(replies) != set(found[kind]):
            raise ValueError(f"catalogue: every service Identity asks for {kind} must answer on Identity's route")
        found[kind + "_reply"] = replies
    if set(found["erasure"]) != set(found["export"]) or not found["erasure"]:
        raise ValueError("catalogue: the erasure and export participants must be the same services")
    return {service: (*found["erasure"][service], *found["erasure_reply"][service])
            for service in sorted(found["erasure"])}


def check_erasure_roundtrip(stack, document, trust=None, contract=None):
    """E-09: every participant the contract names is asked, can answer, and is believed, in this stack.

    For each participant: Identity's broker account may write to its request exchange; a running worker consumes its
    request queue; a running dispatcher returns its replies; its account may write to Identity's exchange; Identity's
    event trust file names it and its trust file names Identity. Returns the participants.
    """
    contract = erasure_contract() if contract is None else contract
    roles = expected_workers()
    if trust is None:
        sys.path[:0] = [str(ROOT / "scripts/ops")]
        from render_production_stack import event_trust

        trust = event_trust()
    running = set()
    for definition in stack["services"].values():
        command = definition.get("command") or []
        service = (definition.get("environment") or {}).get("KOLOVIBE_SERVICE_NAME")
        if len(command) > 1 and (service, command[1]) in roles:
            running.add((service, command[1]))
    grants = {p["user"]: (p["configure"], p["write"], p["read"]) for p in document["permissions"]}

    def consumes(service, queue):
        return any(key in running and key[0] == service and value[1] == "celery" and value[3] == queue
                   for key, value in roles.items())

    identity = grants.get("kolovibe_identity")
    for service, (queue, exchange, reply_queue, reply_exchange) in contract.items():
        own = grants.get("kolovibe_" + service)
        if identity is None or not re.fullmatch(identity[1], exchange):
            raise ValueError(f"{service}: Identity's broker account cannot write its request exchange")
        if not consumes(service, queue):
            raise ValueError(f"{service}: no running worker consumes its erasure and export requests ({queue})")
        if (service, "dispatch-events") not in running:
            raise ValueError(f"{service}: no running dispatcher returns its erasure and export replies to Identity")
        if own is None or not re.fullmatch(own[1], reply_exchange) or not re.fullmatch(own[2], queue):
            raise ValueError(f"{service}: its broker account must read its own queue and write Identity's exchange")
        if not consumes("identity", reply_queue) or not re.fullmatch(identity[2], reply_queue):
            raise ValueError("identity: no running worker consumes the erasure and export replies")
        if service not in trust.get("identity", ()) or "identity" not in trust.get(service, ()):
            raise ValueError(f"{service}: Identity's event trust must name it, and its trust must name Identity")
    if ("identity", "dispatch-events") not in running:
        raise ValueError("identity: no running dispatcher sends the erasure and export requests")
    return sorted(contract)


def erasure_only_roles(roles):
    """{(service, role)} of the E-09 erasure-only processes: the roles that need the worker-only capability."""
    return {key for key, value in roles.items() if value[0] == PRIVACY_ERASURE_CAPABILITY}


def check_erasure_process(name, service, role, kind, definition):
    """E-09: the exact command, networks, broker account, keys and timeouts of an erasure-only worker or dispatcher."""
    command = definition.get("command") or []
    if kind == "celery":
        if command != ["--role", role] or name != f"{service}-consumer":
            raise ValueError(f"{name}: the erasure-only worker is `{service}-consumer` running exactly --role {role}")
    elif command[:2] != ["--role", role] or name != f"{service}-dispatch" or len(command) != 6 \
            or [command[2], command[4]] != ["--interval", "--limit"]:
        raise ValueError(f"{name}: the erasure-only dispatcher is `{service}-dispatch` with an interval and limit")
    if list(definition.get("networks") or ()) != PRIVACY_ERASURE_NETWORKS:
        raise ValueError(f"{name}: an erasure-only process joins exactly " + ", ".join(PRIVACY_ERASURE_NETWORKS))
    targets = {s["target"]: s["source"] for s in definition["secrets"]}
    if targets.get("rabbitmq_url") != f"prod_{service}_rabbitmq_url_v1":
        raise ValueError(f"{name}: an erasure-only process uses its own service's broker account")
    if set(targets) & {"outbound_key", "trusted_peers", "step_up_trust", "account_approvals"}:
        raise ValueError(f"{name}: an erasure-only process calls no peer and holds no peer or step-up key")
    health = (definition.get("healthcheck") or {}).get("test")
    if health != ["CMD", "python", "-m", "staging_runtime.launch", "--check-settings", "--role", role]:
        raise ValueError(f"{name}: the healthcheck must check this exact role's settings")
    environment = definition.get("environment") or {}
    expected = set(BROKER_TIMEOUTS) if service in MONEY_AND_ADVERTISING else set()
    found = {key for key in environment if key in BROKER_TIMEOUTS}
    if found != expected:
        raise ValueError(f"{name}: Finance, Events and Advertising workers need the owner broker timeouts")
    for key in found:
        if not re.fullmatch(r"[1-9][0-9]{0,5}", str(environment[key])):
            raise ValueError(f"{name}: {key} must be a positive whole number of seconds")
    if environment.get("KOLOVIBE_DEAD_LETTER_MODE") not in (None, "log"):
        raise ValueError(f"{name}: production has no dead-letter queue topology, so the record is logged")


def check_broker_grants(document):
    """E-09: the erasure-only services' broker accounts consume their own queue and write only to it and Identity."""
    grants = {p["user"]: (p["configure"], p["write"], p["read"]) for p in document["permissions"]}
    for service, expected in PRIVACY_ERASURE_GRANTS.items():
        if grants.get("kolovibe_" + service) != expected:
            raise ValueError(f"kolovibe_{service}: the broker grant must be exactly its own queue plus writing "
                             "replies to Identity's exchange")
    return grants


def placement_node(name, definition):
    constraints = (definition.get("deploy") or {}).get("placement", {}).get("constraints") or []
    nodes = [c.split("==")[1].strip() for c in constraints if c.startswith("node.labels.kolovibe.node ==")]
    if len(nodes) != 1 or nodes[0] not in NODES:
        raise ValueError(f"{name}: must be pinned to exactly one kolovibe.node label (m1, m2 or m3)")
    return nodes[0]


def validate(stack):
    roles = expected_workers()
    workers = {}
    activation = {}
    for name, definition in stack["services"].items():
        if name in API_SERVICES or name in INFRA:
            continue
        command = definition.get("command") or []
        service = (definition.get("environment") or {}).get("KOLOVIBE_SERVICE_NAME")
        workers[(service, command[1] if len(command) > 1 else None)] = name
    if set(workers) != set(roles):
        raise ValueError("The worker processes must be exactly the reviewed roles of staging_runtime/roles.py")
    mailer = stack["services"][workers[("identity", "dispatch-mail")]]
    # E-18: requests only queue Identity's transactional email; this one job sends it, so it must reach the mail
    # server (the egress overlay) and needs no broker account.
    if "egress" not in (mailer.get("networks") or ()) or "messaging" in (mailer.get("networks") or ()):
        raise ValueError("identity-mail: the Identity mail dispatcher reaches egress and holds no broker account")
    erasure = {workers[key]: key for key in erasure_only_roles(roles)}
    if {service for service, _ in erasure.values()} != set(PRIVACY_ERASURE_SERVICES):
        raise ValueError("Business, Finance, Events and Advertising each run their erasure-only processes (E-09)")
    if set(stack["services"]) != set(API_SERVICES) | set(INFRA) | set(workers.values()):
        raise ValueError("Unexpected or missing production services")
    shared = {stack["services"][n]["image"] for n in API_SERVICES} | {
        d["image"] for n, d in stack["services"].items() if n in workers.values() and n != "media-worker"}
    if len(shared) != 1 or not re.fullmatch(SERVICES_IMAGE, next(iter(shared))):
        raise ValueError("APIs and workers must all use the one shared services digest")
    media = stack["services"]["media-worker"]
    if not re.fullmatch(MEDIA_IMAGE, media["image"]) or media["image"] == next(iter(shared)):
        raise ValueError("The media worker alone uses the separate media-worker digest (the only one with FFmpeg)")
    if media["deploy"].get("replicas") != 1:
        raise ValueError("FFmpeg starts at one concurrent job cluster-wide (architecture section 8)")
    for name, definition in stack["services"].items():
        networks = check_common(name, definition, stack)
        volumes = persistent_volumes(definition)
        if name.startswith("rabbitmq-"):
            index = name.split("-")[1]
            if volumes != [f"rabbitmq_{index}_data:/var/lib/rabbitmq"]:
                raise ValueError(f"{name}: a broker member owns exactly its own data volume")
        elif name == "edge-bridge":
            if volumes != [{"type": "bind", "source": "/srv/kolovibe-edge/run", "target": "/relay"}]:
                raise ValueError("edge-bridge: the only host path is the reviewed socket directory")
        elif volumes:
            raise ValueError(f"{name}: no volumes or host paths")
        egress = "egress" in networks
        identity = (definition.get("environment") or {}).get("KOLOVIBE_SERVICE_NAME") == "identity"
        if egress and not (name in EGRESS_ALLOWED or identity):
            raise ValueError(f"{name}: only db-relay, r2-proxy and Identity may reach the egress overlay")
        if name == "db-relay":
            raise ValueError("db-relay belongs to data-relay.yml, deployed before migrations (D-01)")
        if "r2" in networks and name not in ("content", "media-worker", "r2-proxy"):
            raise ValueError(f"{name}: only Content, its media worker and the R2 proxy join the R2 network")
        environment = definition.get("environment") or {}
        if name in API_SERVICES or name in workers.values():
            service = environment.get("KOLOVIBE_SERVICE_NAME")
            if environment.get("KOLOVIBE_ENV") != "production" or environment.get("DJANGO_DEBUG") != "0":
                raise ValueError(f"{name}: must run the production profile with debug off")
            if environment.get("KOLOVIBE_DB_USER") != f"kolovibe_{service}_app" or "KOLOVIBE_DB_MIGRATION_ROLE" in environment:
                raise ValueError(f"{name}: runtime processes use the runtime login, never the migration role")
            targets = {s["target"]: s["source"] for s in definition["secrets"]}
            for target in ("django_key", "db_password", "tls_cert", "tls_key", "caller_keys", "probe_token"):
                if not targets.get(target, "").startswith(f"prod_{service}_"):
                    raise ValueError(f"{name}: {target} must be its own service's secret")
            if ("messaging" in networks) != ("rabbitmq_url" in targets):
                raise ValueError(f"{name}: joins the messaging overlay exactly when it holds a broker account")
            if "rabbitmq_url" in targets and targets["rabbitmq_url"] != f"prod_{service}_rabbitmq_url_v1":
                raise ValueError(f"{name}: a process uses only its own service's broker account")
            check_event_keys(name, service, targets, environment, "rabbitmq_url" in targets)
            if name in erasure:
                check_erasure_process(name, service, erasure[name][1], roles[erasure[name]][1], definition)
                check_activation(name, service, environment, erasure_only=True)
            else:
                activation[name] = (service, check_activation(name, service, environment))
            for owner, target, source, variable in STEP_UP:
                holds = target in targets or variable in environment
                if holds != (name == owner) or (holds and (targets.get(target) != source
                                                           or environment.get(variable) != "/run/secrets/" + target)):
                    raise ValueError(f"{name}: the SEC-02 {target} file belongs to the {owner} API process alone")
        if name == "gateway":
            hosts = str(environment.get("KOLOVIBE_ALLOWED_HOSTS", "")).split(",")
            if "gateway" not in hosts or len(hosts) < 2:
                raise ValueError("gateway: allowed hosts are the public API hostname and `gateway` (the console's name)")
            origin = environment.get("KOLOVIBE_APP_LINK_ORIGIN", "")
            if origin and origin.rstrip("/") not in {f"https://{host}" for host in hosts if host != "gateway"}:
                raise ValueError("gateway: app link origin must use the public API hostname served by production ingress")
        if name == "web":
            missing = [key for key in WEB_ENVIRONMENT if not environment.get(key)]
            if missing:
                raise ValueError("web: the console production profile needs " + ", ".join(missing))
            if (environment["KOLOVIBE_ENV"] != "production" or environment["KOLOVIBE_GATEWAY_URL"] != "https://gateway:8000"
                    or environment["KOLOVIBE_WEB_DB_HOST"] != "kolovibe-db"
                    or environment["KOLOVIBE_WEB_DB_USER"] != "kolovibe_web_app"):
                raise ValueError("web: production profile, the Gateway by service name, db-relay and its own login")
            check_policy_versions(environment)
            if definition["healthcheck"].get("test") != WEB_HEALTH:
                raise ValueError("web: the healthcheck must be the console probe that sends an approved Host and https")
        if definition["deploy"].get("mode") != "global":
            placement_node(name, definition)
    for service in {service for service, _ in activation.values()}:
        if len({value for s, value in activation.values() if s == service}) != 1:
            raise ValueError(f"{service}: every process of one service carries the same activation inputs")
    if len({placement_node(f"rabbitmq-{i}", stack["services"][f"rabbitmq-{i}"]) for i in (1, 2, 3)}) != 3:
        raise ValueError("The three broker members must be on three different nodes")
    check_edge_config()
    used = {s["source"] for d in stack["services"].values() for s in d.get("secrets") or ()}
    if set(stack["secrets"]) != used:
        raise ValueError("Declared secrets and mounted secrets must be the same set")
    for config in stack.get("configs", {}).values():
        source = (STACK.parent / config["file"]).resolve()
        template = source.with_name(source.name + ".template")
        if "rendered" in source.parts:
            template = next(ROOT.joinpath("infra/production").rglob(source.name + ".template"), None)
            if template is None:
                raise ValueError(f"No template exists for rendered config {source.name}")
        elif not source.is_file():
            raise ValueError(f"Config source {config['file']} is missing")
    return sorted(stack["services"])


def validate_migrations(jobs):
    order = jobs.get("x-migration-order") or []
    if sorted(order) != sorted(jobs["services"]) or len(set(order)) != len(order):
        raise ValueError("x-migration-order must list every migration job exactly once")
    if order[-1:] != ["migrate-web"]:
        raise ValueError("The console's migration job runs last (D-02)")
    for name, definition in jobs["services"].items():
        service = name.removeprefix("migrate-")
        check_common(name, definition, jobs, job=True)
        if persistent_volumes(definition):
            raise ValueError(f"{name}: a migration job has no volumes or host paths")
        environment = definition["environment"]
        if service == "web":
            validate_web_migration(name, definition)
            continue
        if (environment.get("KOLOVIBE_DB_MIGRATION_ROLE") != f"kolovibe_{service}"
                or environment.get("KOLOVIBE_DB_USER") != f"kolovibe_{service}_migrator"
                or environment.get("KOLOVIBE_ENV") != "production"):
            raise ValueError(f"{name}: must connect with its own migration login as its own schema owner role")
        if definition["entrypoint"] != ["python", f"/app/services/{service}/manage.py"] or \
                definition["command"] != ["migrate", "--noinput"]:
            raise ValueError(f"{name}: runs exactly `manage.py migrate --noinput` for its own service")
        deploy = definition["deploy"]
        if deploy.get("mode") != "replicated-job" or deploy.get("restart_policy") != {"condition": "none"}:
            raise ValueError(f"{name}: a migration is a one-shot job that is never restarted automatically")
        if definition["networks"] != ["data"]:
            raise ValueError(f"{name}: a migration job reaches only the database")
        targets = {s["target"]: s["source"] for s in definition["secrets"]}
        if set(targets) != MIGRATION_TARGETS or targets["db_password"] != f"prod_{service}_db_migrator_v1" or any(
                not targets[target].startswith(f"prod_{service}_") for target in MIGRATION_TARGETS - {"internal_ca", "db_ca"}):
            raise ValueError(f"{name}: mounts only its own service's profile files, its migration login and the CAs")
        placement_node(name, definition)
    if not (ROOT / "services" / order[0].removeprefix("migrate-") / "manage.py").is_file():
        raise ValueError("Migration entrypoints must exist in the shared image")
    return order


def validate_web_migration(name, definition):
    environment = definition["environment"]
    if (environment.get("KOLOVIBE_ENV") != "production" or environment.get("KOLOVIBE_WEB_DB_HOST") != "kolovibe-db"
            or environment.get("KOLOVIBE_WEB_DB_USER") != "kolovibe_web_migrator"
            or environment.get("KOLOVIBE_WEB_DB_MIGRATION_ROLE") != "kolovibe_web"):
        raise ValueError(f"{name}: the console migrates with its own migration login as the web schema owner role")
    if definition["entrypoint"] != ["python", "/app/web/manage.py"] or definition["command"] != ["migrate", "--noinput"]:
        raise ValueError(f"{name}: runs exactly the console's `manage.py migrate --noinput`")
    deploy = definition["deploy"]
    if deploy.get("mode") != "replicated-job" or deploy.get("restart_policy") != {"condition": "none"}:
        raise ValueError(f"{name}: a migration is a one-shot job that is never restarted automatically")
    if definition["networks"] != ["data"]:
        raise ValueError(f"{name}: a migration job reaches only the database")
    if {s["target"]: s["source"] for s in definition["secrets"]} != WEB_MIGRATION_SECRETS:
        raise ValueError(f"{name}: mounts only the console's profile files, its migration login and the CAs")
    placement_node(name, definition)


def validate_data_relay(relay):
    """D-01: the database relay is its own stack, so it runs (and its alias resolves) before any migration job."""
    if set(relay["services"]) != {"db-relay"}:
        raise ValueError("data-relay.yml holds the db-relay service and nothing else")
    definition = relay["services"]["db-relay"]
    networks = check_common("db-relay", definition, relay)
    if persistent_volumes(definition):
        raise ValueError("db-relay: no volumes or host paths")
    if dict(networks) != {"data": {"aliases": ["kolovibe-db"]}, "egress": {}}:
        raise ValueError("db-relay: the `kolovibe-db` alias on the data overlay, and egress to the host database")
    if definition.get("secrets"):
        raise ValueError("db-relay: TCP passthrough holds no secret (libpq verifies PostgreSQL end to end)")
    return ["db-relay"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--inputs", help="rendered owner inputs file")
    group.add_argument("--structure-only", action="store_true", help="labelled SAMPLE inputs; structure only")
    args = parser.parse_args(argv)
    if args.structure_only:
        values = sample_inputs()
    else:
        sys.path.insert(0, str(ROOT / "scripts/ops"))
        from render_production_templates import read_inputs

        values = read_inputs(args.inputs)
    try:
        relay = validate_data_relay(load_stack(DATA_RELAY, values))
        stack = load_stack(STACK, values)
        services = validate(stack)
        order = validate_migrations(load_stack(MIGRATIONS, values))
        peers = trusted_peer_requirements(stack)
        document = json.loads(BROKER_TEMPLATE.read_text())
        check_broker_grants(document)
        participants = check_erasure_roundtrip(stack, document)
    except ValueError as error:
        print("production stack refused: " + str(error), file=sys.stderr)
        return 1
    kind = "STRUCTURE ONLY (sample inputs)" if args.structure_only else "with the supplied owner inputs"
    print(f"production stack passed offline {kind}: {len(services)} services, {len(relay)} data relay, "
          f"{len(order)} ordered migration jobs. "
          "Not deployed; capacity, secrets and runtime acceptance are unverified.")
    print(f"erasure and export round trip: Identity asks, and is answered by, {len(participants)} services "
          "(" + ", ".join(participants) + ")")
    print("trusted-peers files must hold exactly these keys for these activation inputs (runbook section 3): "
          + describe_peers(peers))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
