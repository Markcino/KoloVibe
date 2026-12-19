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
# Docker's own interpolation misreads a hyphen inside a `:?` message as a default, so messages stay plain words.
REQUIRED_MESSAGE = re.compile(r"\$\{[A-Z][A-Z0-9_]*:\?[A-Za-z0-9 ,.()]+\}")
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
        if not REQUIRED_INPUT.fullmatch(token):
            raise ValueError(f"{where}: input {token} must be required (${{NAME:?reason}}), never defaulted")
        if not REQUIRED_MESSAGE.fullmatch(token):
            raise ValueError(f"{where}: input {token} message must be plain words (Docker misparses '-' and others)")
    if re.search(r":latest\b", text):
        raise ValueError(f"{where}: a :latest tag is refused")
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("image:") and not REQUIRED_INPUT.search(stripped):
            raise ValueError(f"{where}: images come only from release-manifest inputs: {stripped}")


def load_stack(path, values):
    text = Path(path).read_text()
    check_raw(text, Path(path).name)

    def replace(match):
        value = values.get(match[1], "")
        if not value or PLACEHOLDER in value:
            raise ValueError(f"Missing owner input: {match[1]}")
        if not re.fullmatch(r"[A-Za-z0-9_.:/@,=+-]+", value):
            raise ValueError(f"Owner input {match[1]} has characters a stack value must not carry")
        return value

    return yaml.safe_load(REQUIRED_INPUT.sub(replace, text))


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
        if definition["deploy"].get("mode") != "global":
            placement_node(name, definition)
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
        if {s["target"] for s in definition["secrets"]} != {"django_key", "db_password", "db_ca"} or \
                {s["target"]: s["source"] for s in definition["secrets"]}["db_password"] != f"prod_{service}_db_migrator_v1":
            raise ValueError(f"{name}: mounts only its key, its migration login and the database CA")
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
        services = validate(load_stack(STACK, values))
        order = validate_migrations(load_stack(MIGRATIONS, values))
    except ValueError as error:
        print("production stack refused: " + str(error), file=sys.stderr)
        return 1
    kind = "STRUCTURE ONLY (sample inputs)" if args.structure_only else "with the supplied owner inputs"
    print(f"production stack passed offline {kind}: {len(services)} services, {len(order)} ordered migration jobs. "
          "Not deployed; capacity, secrets and runtime acceptance are unverified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
