"""Validate the production Swarm stack and migration jobs offline. Contacts no Docker daemon, host or provider.

    # structure only, with labelled SAMPLE inputs (CI and review): proves invariants, says nothing about real values
    python3 scripts/validate_production_stack.py --structure-only
    # with the real rendered owner inputs file, before any deploy
    python3 scripts/validate_production_stack.py --inputs /etc/kolovibe/owner-inputs.env

A pass means the files keep the reviewed invariants. It is not deployment, capacity or production acceptance.
"""

import argparse
from pathlib import Path
import re
import sys

import yaml

ROOT = Path(__file__).resolve().parents[1]
STACK = ROOT / "infra/production/stack/production.yml"
MIGRATIONS = ROOT / "infra/production/stack/migrations.yml"
OWNER_INPUTS = ROOT / "infra/production/owner-inputs.env.template"
REQUIRED_INPUT = re.compile(r"\$\{([A-Z][A-Z0-9_]*):\?[^}]*\}")
# The one input form that must be SET but may be EMPTY (`${NAME?reason}`): a service's capability list, whose empty
# value is the closed state. Every other input is `${NAME:?reason}`.
EMPTY_ALLOWED_INPUT = re.compile(r"\$\{(PROD_[A-Z]+_CAPABILITIES)\?[^}]*\}")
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
INFRA = ("web", "rabbitmq-1", "rabbitmq-2", "rabbitmq-3", "edge-bridge", "db-relay", "r2-proxy")
EGRESS_ALLOWED = ("db-relay", "r2-proxy")  # plus Identity's own processes (mail and push)
CREDENTIAL_KEY = re.compile(r"(PASSWORD|SECRET|SECRET_KEY|TOKEN|_KEY|COOKIE|CALLERS|PEERS|RABBITMQ_URL|APPROVALS?)$")
NODES = ("m1", "m2", "m3")
# Owner activation switches and the services the runtime accepts each on (services/staging_runtime/__init__.py).
SWITCHES = {"KOLOVIBE_STAGING_ACCOUNTS": ("gateway", "identity"), "KOLOVIBE_STAGING_PRIVILEGED": ("gateway", "identity"),
            "KOLOVIBE_STAGING_CREATOR_ONBOARDING": ("gateway", "creators")}
MONEY_AND_ADVERTISING = ("finance", "advertising", "events")
WEB_ENVIRONMENT = ("KOLOVIBE_ENV", "KOLOVIBE_GATEWAY_URL", "KOLOVIBE_WEB_ALLOWED_HOSTS", "KOLOVIBE_WEB_DB_NAME",
                   "KOLOVIBE_WEB_DB_HOST", "KOLOVIBE_WEB_DB_USER", "KOLOVIBE_WEB_SECRET_KEY_FILE",
                   "KOLOVIBE_WEB_TOKEN_KEY_FILE", "KOLOVIBE_WEB_DB_PASSWORD_FILE", "KOLOVIBE_WEB_DB_CA_FILE",
                   "KOLOVIBE_WEB_GATEWAY_CA_FILE")
# What the production profile loads for `manage.py migrate` (no capability is on in a migration job).
MIGRATION_TARGETS = {"django_key", "db_password", "tls_cert", "tls_key", "caller_keys", "probe_token", "internal_ca",
                     "db_ca"}
WEB_HEALTH = ["CMD", "python", "-m", "web.healthcheck"]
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
        if not value:
            return "''"  # the closed capability set; Docker interpolates the same empty string
        if not re.fullmatch(r"[A-Za-z0-9_.:/@,=+-]+", value):
            raise ValueError(f"Owner input {match[1]} has characters a stack value must not carry")
        return value

    return yaml.safe_load(ANY_REQUIRED.sub(replace, text))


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
        elif name.endswith("_CAPABILITIES"):
            values[name] = ""  # every capability closed
        elif name.endswith("_ENABLED"):
            values[name] = "0"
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


def check_activation(name, service, environment):
    """The owner activation inputs: valid, only where the runtime accepts them, closed for money and advertising.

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
        volumes = definition.get("volumes") or []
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
        if name == "web":
            missing = [key for key in WEB_ENVIRONMENT if not environment.get(key)]
            if missing:
                raise ValueError("web: the console production profile needs " + ", ".join(missing))
            if (environment["KOLOVIBE_ENV"] != "production" or environment["KOLOVIBE_GATEWAY_URL"] != "https://gateway:8000"
                    or environment["KOLOVIBE_WEB_DB_HOST"] != "kolovibe-db"
                    or environment["KOLOVIBE_WEB_DB_USER"] != "kolovibe_web_app"):
                raise ValueError("web: production profile, the Gateway by service name, db-relay and its own login")
            if definition["healthcheck"].get("test") != WEB_HEALTH:
                raise ValueError("web: the healthcheck must be the console probe that sends an approved Host and https")
        if definition["deploy"].get("mode") != "global":
            placement_node(name, definition)
    for service in {service for service, _ in activation.values()}:
        if len({value for s, value in activation.values() if s == service}) != 1:
            raise ValueError(f"{service}: every process of one service carries the same activation inputs")
    if len({placement_node(f"rabbitmq-{i}", stack["services"][f"rabbitmq-{i}"]) for i in (1, 2, 3)}) != 3:
        raise ValueError("The three broker members must be on three different nodes")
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
    for name, definition in jobs["services"].items():
        service = name.removeprefix("migrate-")
        check_common(name, definition, jobs, job=True)
        environment = definition["environment"]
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
        stack = load_stack(STACK, values)
        services = validate(stack)
        order = validate_migrations(load_stack(MIGRATIONS, values))
        peers = trusted_peer_requirements(stack)
    except ValueError as error:
        print("production stack refused: " + str(error), file=sys.stderr)
        return 1
    kind = "STRUCTURE ONLY (sample inputs)" if args.structure_only else "with the supplied owner inputs"
    print(f"production stack passed offline {kind}: {len(services)} services, {len(order)} ordered migration jobs. "
          "Not deployed; capacity, secrets and runtime acceptance are unverified.")
    print("trusted-peers files must hold exactly these keys for these activation inputs (runbook section 3): "
          + describe_peers(peers))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
