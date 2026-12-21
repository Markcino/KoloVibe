"""Production RabbitMQ definitions: one vhost, quorum by default, one least-privilege account per broker client.

PREPARED, NOT PROVEN. Offline: contacts no broker.

The accounts are exactly the services whose processes mount a `prod_<service>_rabbitmq_url_v1` secret in
infra/production/stack/production.yml, so no unused account exists. Their configure/write/read patterns are the
reviewed tables of scripts/ops/generate_r1_secrets.py (the staging grants plus the reviewed erasure and Finance/Events
deltas), never a wildcard. One application vhost is kept on purpose: exchanges are vhost-scoped, and the reviewed
cross-service writes (for example erasure confirmations to Identity's exchange) need a shared vhost; isolation between
services comes from the per-account patterns, which scripts/verify_*_broker.py prove on a disposable broker.

    # the committed, password-free template (users carry no password):
    python3 scripts/ops/production_broker_definitions.py --template > infra/production/rabbitmq/definitions.template.json
    # the real definitions are built by scripts/ops/production_secrets.py from the generated passwords
"""

import argparse
import json
from pathlib import Path
import re
import sys
from urllib.parse import quote

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts/ops"), str(ROOT / "services")]
STACK = ROOT / "infra/production/stack/production.yml"
TEMPLATE = ROOT / "infra/production/rabbitmq/definitions.template.json"
VHOST = "/kolovibe"
BROKER_HOST, BROKER_PORT = "kolovibe-rabbitmq", 5671
# Architecture section 7: "Retain maximum ten retries" for quorum work queues.
DELIVERY_LIMIT = 10


# E-09 (owner decision of 21 December 2026, "Add erasure-only workers"): in production Business, Finance, Events and
# Advertising run only their erasure-only worker and reply dispatcher. Each account declares and consumes its own queue
# (a Celery retry and a dead-letter record republish to its own exchange) and writes only the replies to Identity's
# exchange. Finance's reviewed payment-fact write to the Events exchange is withheld: money stays closed.
PRIVACY_ERASURE_SERVICES = ("business", "finance", "events", "advertising")
PRIVACY_ERASURE_BROKER_PERMISSIONS = {
    service: (rf"^kolovibe\.{service}$", rf"^(kolovibe\.{service}|kolovibe\.identity)$", rf"^kolovibe\.{service}$")
    for service in PRIVACY_ERASURE_SERVICES}


def permission_table():
    import generate_r1_secrets as reviewed

    table = dict(reviewed.BROKER_PERMISSIONS)
    table.update(reviewed.PROPOSED_BROKER_PERMISSIONS)
    table.update(reviewed.PROPOSED_FINANCE_EVENTS_BROKER_PERMISSIONS)
    table.update(PRIVACY_ERASURE_BROKER_PERMISSIONS)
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


def broker_uri(service, password):
    """The service's AMQPS URL. The password is percent-encoded, so no character of it can end the user-info part."""
    credentials = quote("kolovibe_" + service, safe="") + ":" + quote(password, safe="")
    return "amqps://{}@{}:{}/{}".format(credentials, BROKER_HOST, BROKER_PORT, quote(VHOST, safe=""))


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
        user = {"name": "kolovibe_" + service, "tags": []}
        if passwords is not None:
            # The broker hashes the password itself on import, with its configured password hashing module
            # (put_user accepts `password` or `password_hash`). This script never computes a password hash, and the
            # definitions secret is as sensitive as the broker URL secrets that already carry the same password.
            # PREPARED, NOT PROVEN: confirm the import on the reviewed broker digest (gate G-7).
            user["password"] = passwords[service]
        users.append(user)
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
