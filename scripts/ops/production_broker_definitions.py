"""Production RabbitMQ definitions: one vhost, quorum by default, one least-privilege account per broker client.

PREPARED, NOT PROVEN. Offline: contacts no broker.

The accounts are exactly the services whose processes mount a `prod_<service>_rabbitmq_url_v1` secret in
infra/production/stack/production.yml, so no unused account exists. Their configure/write/read patterns are the
reviewed tables of scripts/ops/generate_r1_secrets.py (the staging grants plus the reviewed erasure and Finance/Events
deltas), never a wildcard. One application vhost is kept on purpose: exchanges are vhost-scoped, and the reviewed
cross-service writes (for example erasure confirmations to Identity's exchange) need a shared vhost; isolation between
services comes from the per-account patterns, which scripts/verify_*_broker.py prove on a disposable broker.

    # the committed, password-free template (users carry no hash):
    python3 scripts/ops/production_broker_definitions.py --template > infra/production/rabbitmq/definitions.template.json
    # the real definitions are built by scripts/ops/production_secrets.py from the generated passwords
"""

import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import secrets
import sys

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts/ops"), str(ROOT / "services")]
STACK = ROOT / "infra/production/stack/production.yml"
TEMPLATE = ROOT / "infra/production/rabbitmq/definitions.template.json"
VHOST = "/kolovibe"
BROKER_HOST, BROKER_PORT = "kolovibe-rabbitmq", 5671
# Architecture section 7: "Retain maximum ten retries" for quorum work queues.
DELIVERY_LIMIT = 10
UNSET_HASH = "SET-BY-production_secrets.py"


def permission_table():
    import generate_r1_secrets as reviewed

    table = dict(reviewed.BROKER_PERMISSIONS)
    table.update(reviewed.PROPOSED_BROKER_PERMISSIONS)
    table.update(reviewed.PROPOSED_FINANCE_EVENTS_BROKER_PERMISSIONS)
    return table


def broker_services(stack_path=STACK):
    stack = yaml.safe_load(Path(stack_path).read_text())
    found = set()
    for definition in stack["services"].values():
        for secret in definition.get("secrets", ()):
            match = re.fullmatch(r"prod_([a-z]+)_rabbitmq_url_v1", secret["source"])
            if match:
                found.add(match[1])
    return sorted(found)


def rabbit_sha256(password, salt=None):
    """RabbitMQ's rabbit_password_hashing_sha256: base64(salt || sha256(salt || password)), 4-byte salt."""
    salt = secrets.token_bytes(4) if salt is None else salt
    return base64.b64encode(salt + hashlib.sha256(salt + password.encode("utf-8")).digest()).decode("ascii")


def broker_uri(service, password):
    return "amqps://kolovibe_%s:%s@%s:%d/%s" % (service, password, BROKER_HOST, BROKER_PORT, VHOST.replace("/", "%2F"))


def definitions(passwords=None, dlq_max_length=None, stack_path=STACK):
    """Definitions document. `passwords` maps service -> password; None renders the password-free template."""
    table = permission_table()
    services = broker_services(stack_path)
    missing = [s for s in services if s not in table]
    if missing:
        raise ValueError("No reviewed broker permissions for: " + ", ".join(missing))
    users, permissions = [], []
    for service in services:
        if passwords is not None and service not in passwords:
            raise ValueError("No password generated for broker account of " + service)
        users.append({"name": "kolovibe_" + service,
                      "password_hash": rabbit_sha256(passwords[service]) if passwords is not None else UNSET_HASH,
                      "hashing_algorithm": "rabbit_password_hashing_sha256", "tags": []})
        configure, write, read = table[service]
        permissions.append({"user": "kolovibe_" + service, "vhost": VHOST,
                            "configure": configure, "write": write, "read": read})
    document = {
        "rabbit_version": "reviewed-dhi-digest",
        "vhosts": [{"name": VHOST, "metadata": {"default_queue_type": "quorum",
                                                "description": "KoloVibe production application vhost"}}],
        "users": users,
        "permissions": permissions,
        "topic_permissions": [],
        "parameters": [],
        "policies": [{"vhost": VHOST, "name": "kolovibe-quorum-delivery-limit", "pattern": r"^kolovibe\.",
                      "apply-to": "quorum_queues", "priority": 0,
                      "definition": {"delivery-limit": DELIVERY_LIMIT}}],
        "queues": [], "exchanges": [], "bindings": [],
    }
    if dlq_max_length is not None:
        from render_dead_letter_topology import topology

        fragment = topology(dlq_max_length, vhost=VHOST)
        document["queues"], document["bindings"] = fragment["queues"], fragment["bindings"]
    return document


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--template", action="store_true", help="print the password-free committed template")
    parser.add_argument("--check", action="store_true", help="fail if the committed template is stale")
    args = parser.parse_args(argv)
    text = json.dumps(definitions(), indent=2, sort_keys=True) + "\n"
    if args.check:
        if not TEMPLATE.is_file() or TEMPLATE.read_text() != text:
            print("Stale " + str(TEMPLATE.relative_to(ROOT)) + ": re-run with --template", file=sys.stderr)
            return 1
        return 0
    if not args.template:
        parser.error("choose --template or --check (real definitions come from production_secrets.py)")
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
