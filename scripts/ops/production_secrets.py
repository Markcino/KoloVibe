"""Production Swarm secret bootstrap: inventory, then create every missing secret from operator input. PREPARED, NOT PROVEN.

The inventory is derived from the stack files themselves (every external secret in infra/production/stack/*.yml), so a
secret the stack mounts can never be forgotten and no unused secret is created. Each secret has one source kind:

  random       generated here (secrets.token_urlsafe(48), 64 characters): Django keys (production needs at least 50),
               probe tokens, the Erlang cookie
  fernet       generated here (Fernet key): Identity MFA encryption, console credential encryption
  broker-url   generated here: a fresh broker password inside the account's amqps:// URI
  step-up      generated here as one Ed25519 pair (SEC-02, ADR-SEC-002): Identity's private signing key file and the
               Finance trust file holding the matching public key; both or neither, like the broker set
  event-key    generated here (D-08): one Ed25519 event signing key per broker-connected service
               ({"key_id", "private_key"}, service/event_signing.py) and each service's event trust file
               ({producer: {key_id: public_key}}) from THIS run's public keys and the reviewed producer table
               (render_production_stack.event_trust); all or nothing, like the broker set
  definitions  derived here: RabbitMQ definitions with the salted hashes of the broker passwords from THIS run
  operator     one hidden line typed by the operator (database, SMTP, R2 credentials that already exist elsewhere)
  file         a file path typed by the operator (PEM certificates/keys, JSON caller/peer maps, approval records)

Values go to `docker secret create <name> -` on stdin only: never argv, environment, log or disk. Default is a dry
run that prints the plan and touches nothing; `--execute` must be run on a Swarm manager by a named operator.

    python3 scripts/ops/production_secrets.py inventory
    python3 scripts/ops/production_secrets.py create                # dry run: what would be created, and how
    sudo python3 scripts/ops/production_secrets.py create --execute # creates only the secrets that do not exist yet
"""

import argparse
import getpass
import json
from pathlib import Path
import re
import secrets
import subprocess
import sys

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/ops"))
import production_broker_definitions as broker  # noqa: E402

STACKS = (ROOT / "infra/production/stack/production.yml", ROOT / "infra/production/stack/migrations.yml",
          ROOT / "infra/production/stack/data-relay.yml")
# Ordered (kind, pattern): the first match wins.
KINDS = (
    ("definitions", r"prod_rmq_definitions_v1"),
    ("random", r"prod_rmq_erlang_cookie_v1"),
    ("broker-url", r"prod_[a-z]+_rabbitmq_url_v1"),
    ("fernet", r"prod_(identity_mfa_encryption|web_token)_v1"),
    ("step-up", r"prod_(identity_step_up_signing|finance_step_up_trust)_v1"),
    ("event-key", r"prod_[a-z]+_event_(signing|trust)_v1"),
    ("random", r"prod_([a-z]+)_(django|probe)_v1"),
    ("operator", r"prod_[a-z]+_(db|db_migrator)_v1"),
    ("operator", r"prod_identity_(smtp_user|smtp_password)_v1"),
    ("operator", r"prod_content_(r2_access_key|r2_secret_key)_v1"),
    ("file", r"prod_(internal|db|rmq)_ca_v1"),
    ("file", r"prod_([a-z]+|rmq_[123])_tls_(cert|key)_v1"),
    ("file", r"prod_[a-z]+_(callers|trusted_peers|outbound|audit_signing|audit_peers|approvals)_v1"),
    ("file", r"prod_[a-z]+_audit_(outbound|peers)_v1"),
)
FILE_LIMIT = 64 * 1024
RANDOM_BYTES = 48  # token_urlsafe(48) is 64 characters: above the 50-character production Django key minimum
STEP_UP_SIGNING = "prod_identity_step_up_signing_v1"
STEP_UP_TRUST = "prod_finance_step_up_trust_v1"


def inventory(stacks=STACKS):
    names = set()
    for path in stacks:
        names.update(yaml.safe_load(Path(path).read_text()).get("secrets", {}))
    return {name: kind_of(name) for name in sorted(names)}


def kind_of(name):
    for kind, pattern in KINDS:
        if re.fullmatch(pattern, name):
            return kind
    raise ValueError("Unclassified production secret (add it to KINDS with a reviewed source): " + name)


class Docker:
    """The only place a value leaves this process: `docker secret create NAME -` with the value on stdin."""

    def exists(self, name):
        return subprocess.run(["docker", "secret", "inspect", name], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0

    def create(self, name, value):
        subprocess.run(["docker", "secret", "create", "--label", "kolovibe.environment=production", name, "-"],
                       input=value.encode("utf-8"), stdout=subprocess.DEVNULL, check=True)


def generate(kind):
    if kind == "random":
        return secrets.token_urlsafe(RANDOM_BYTES)
    if kind == "fernet":
        from cryptography.fernet import Fernet

        return Fernet.generate_key().decode("ascii")
    raise ValueError(kind)


def _b64(raw):
    import base64

    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def step_up_pair(version="v1"):
    """(signing key file, trust file) for one fresh Ed25519 key, in the formats Identity and Finance read.

    Signing: {"key_id", "private_key"} (base64url of the 32-byte seed). Trust: {"identity": {key_id: public_key}}.
    A rotation creates a _v2 pair; during the overlap the operator may prepare a trust file carrying both keys.
    """
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    private = Ed25519PrivateKey.generate()
    seed = private.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                 serialization.NoEncryption())
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    key_id = "identity-step-up-" + version
    return (json.dumps({"key_id": key_id, "private_key": _b64(seed)}, sort_keys=True),
            json.dumps({"identity": {key_id: _b64(public)}}, sort_keys=True))


def event_keys(table, trust=None):
    """{secret name: value} for every event-key secret in the table: fresh signing keys and the trust files.

    A trust file names only producers whose signing key is in this same set, so a consumer never trusts a key that was
    not created with it. Private keys never enter a trust file.
    """
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    if trust is None:
        import render_production_stack

        trust = render_production_stack.event_trust()
    signers = sorted(re.fullmatch(r"prod_([a-z]+)_event_signing_v1", n)[1] for n in table
                     if re.fullmatch(r"prod_[a-z]+_event_signing_v1", n))
    consumers = sorted(re.fullmatch(r"prod_([a-z]+)_event_trust_v1", n)[1] for n in table
                       if re.fullmatch(r"prod_[a-z]+_event_trust_v1", n))
    values, public = {}, {}
    for service in signers:
        private = Ed25519PrivateKey.generate()
        seed = private.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                     serialization.NoEncryption())
        key_id = f"{service}-event-v1"
        values[f"prod_{service}_event_signing_v1"] = json.dumps({"key_id": key_id, "private_key": _b64(seed)},
                                                                sort_keys=True)
        public[service] = {key_id: _b64(private.public_key().public_bytes(serialization.Encoding.Raw,
                                                                            serialization.PublicFormat.Raw))}
    for service in consumers:
        values[f"prod_{service}_event_trust_v1"] = json.dumps(
            {producer: public[producer] for producer in trust.get(service, ()) if producer in public}, sort_keys=True)
    return values


def read_operator_line(name, prompt=getpass.getpass):
    value = prompt(f"{name} (hidden, one line): ").strip()
    if not value or "\n" in value:
        raise ValueError(f"{name}: empty or multi-line value refused")
    return value


def read_operator_file(name, prompt=input):
    path = Path(prompt(f"{name}: path to the prepared file (PEM or JSON): ").strip())
    data = path.read_text()
    if not data.strip() or len(data) > FILE_LIMIT:
        raise ValueError(f"{name}: file is empty or larger than {FILE_LIMIT} bytes")
    if path.suffix == ".json":
        json.loads(data)
    return data


def plan(docker, table):
    """(name, kind) still to create. Broker URLs and definitions are all-or-nothing: hashes need this run's passwords."""
    missing = [(name, kind) for name, kind in table.items() if not docker.exists(name)]
    broker_names = {name for name, kind in table.items() if kind in ("broker-url", "definitions")}
    missing_broker = broker_names & {name for name, _ in missing}
    if missing_broker and missing_broker != broker_names:
        raise ValueError("Some broker secrets exist and some do not. Their passwords cannot be read back, so rotate "
                         "the whole broker set to a new version (v2) instead of creating a partial set.")
    events = {name for name, kind in table.items() if kind == "event-key"}
    missing_events = events & {name for name, _ in missing}
    if missing_events and missing_events != events:
        raise ValueError("Some event signing secrets exist and some do not. Private keys cannot be read back to build "
                         "the trust files, so rotate the whole event key set to a new version (v2).")
    step_up = {name for name, kind in table.items() if kind == "step-up"}
    missing_step_up = step_up & {name for name, _ in missing}
    if missing_step_up and missing_step_up != step_up:
        raise ValueError("One step-up secret exists and the other does not. The private key cannot be read back, so "
                         "rotate both to a new version (v2) instead of creating one half of the pair.")
    return missing


def create(docker, table, *, line=read_operator_line, file=read_operator_file):
    missing = plan(docker, table)
    passwords = {}
    created = []
    pair = None
    event_values = None
    for name, kind in missing:
        if kind == "definitions":
            continue
        if kind == "event-key":
            event_values = event_values or event_keys(table)
            docker.create(name, event_values[name])
            created.append(name)
            continue
        if kind == "step-up":
            pair = pair or dict(zip((STEP_UP_SIGNING, STEP_UP_TRUST), step_up_pair()))
            docker.create(name, pair[name])
            created.append(name)
            continue
        if kind in ("random", "fernet"):
            value = generate(kind)
        elif kind == "broker-url":
            service = re.fullmatch(r"prod_([a-z]+)_rabbitmq_url_v1", name)[1]
            passwords[service] = secrets.token_urlsafe(32)
            value = broker.broker_uri(service, passwords[service])
        elif kind == "operator":
            value = line(name)
        else:
            value = file(name)
        docker.create(name, value)
        created.append(name)
    for name, kind in missing:
        if kind == "definitions":
            docker.create(name, json.dumps(broker.definitions(passwords), sort_keys=True))
            created.append(name)
    passwords.clear()
    pair = event_values = None
    return created


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("inventory", "create"))
    parser.add_argument("--execute", action="store_true", help="really create secrets (Swarm manager only)")
    args = parser.parse_args(argv)
    table = inventory()
    if args.command == "inventory" or not args.execute:
        width = max(map(len, table))
        for name, kind in table.items():
            print(f"{name:<{width}}  {kind}")
        counts = {}
        for kind in table.values():
            counts[kind] = counts.get(kind, 0) + 1
        print(f"{len(table)} secrets: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
        if args.command == "create":
            print("DRY RUN: nothing was created. Re-run with --execute on a Swarm manager.")
        return 0
    created = create(Docker(), table)
    print(f"created {len(created)} secrets (values were never printed): " + ", ".join(created))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
