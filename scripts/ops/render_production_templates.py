"""Render KoloVibe production templates from the owner inputs file, offline. PREPARED, NOT PROVEN.

Only `${UPPER_CASE}` names are substituted; lower-case Nginx/shell variables are left alone. A name that is unset,
empty, still `<OWNER_VALUE>`, or that holds a newline makes the render fail: nothing is half-rendered.

    # one template (used by infra/production/host/*.sh)
    python3 scripts/ops/render_production_templates.py --inputs /etc/kolovibe/owner-inputs.env \
        --template infra/production/nginx/kolovibe-production.conf.template --output /tmp/kolovibe.conf
    # the Swarm config files the stack mounts, into infra/production/rendered/ (git-ignored), plus the
    # content-addressed config names to export as RABBITMQ_CONF_VERSION, DB_RELAY_CONF_VERSION, R2_PROXY_CONF_VERSION
    python3 scripts/ops/render_production_templates.py --inputs <file> --stack-configs
    # every input name referenced anywhere under infra/production (tests compare it with the owner inputs file)
    python3 scripts/ops/render_production_templates.py --list-names
"""

import argparse
import hashlib
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
PRODUCTION = ROOT / "infra/production"
RENDERED = PRODUCTION / "rendered"
PLACEHOLDER = "<OWNER_VALUE>"
TEMPLATE_NAME = re.compile(r"\$\{([A-Z][A-Z0-9_]*)\}")
# `${NAME:?reason}`, and `${NAME?reason}` for the capability lists that may be set empty (the closed state).
STACK_NAME = re.compile(r"\$\{([A-Z][A-Z0-9_]*):?\?[^}]*\}")
# Swarm config files the production stack mounts: template -> (rendered file, version input name, config prefix).
STACK_CONFIGS = {
    "rabbitmq/rabbitmq.conf.template": ("rabbitmq.conf", "RABBITMQ_CONF_VERSION", "kolovibe_rabbitmq_conf"),
    "edge/db-relay-haproxy.cfg.template": ("db-relay-haproxy.cfg", "DB_RELAY_CONF_VERSION", "kolovibe_db_relay"),
    "edge/r2-proxy-squid.conf.template": ("r2-proxy-squid.conf", "R2_PROXY_CONF_VERSION", "kolovibe_r2_proxy"),
}
# Names the tooling derives (never typed by the owner): content-addressed config versions.
DERIVED = frozenset(version for _, version, _ in STACK_CONFIGS.values())


def read_inputs(path):
    """Parse KEY=VALUE lines (bash-compatible: optional double quotes, # comments)."""
    values = {}
    for number, line in enumerate(Path(path).read_text().splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Z][A-Z0-9_]*)=(.*)", line)
        if not match:
            raise ValueError(f"{path}:{number}: expected NAME=value")
        value = match[2]
        if value.startswith('"'):
            end = value.find('"', 1)
            if end < 0:
                raise ValueError(f"{path}:{number}: unterminated quote")
            value = value[1:end]
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0].strip()
        values[match[1]] = value
    return values


def check_value(name, value):
    if not value:
        raise ValueError(f"owner input {name} is empty")
    if PLACEHOLDER in value:
        raise ValueError(f"owner input {name} is still {PLACEHOLDER}")
    if "\n" in value or "\r" in value:
        raise ValueError(f"owner input {name} contains a line break")
    return value


def render(text, values):
    missing = sorted({name for name in TEMPLATE_NAME.findall(text) if name not in values})
    if missing:
        raise ValueError("unset owner inputs: " + ", ".join(missing))
    return TEMPLATE_NAME.sub(lambda m: check_value(m[1], values[m[1]]), text)


def templates():
    return sorted(PRODUCTION.rglob("*.template"))


def referenced_names():
    names = set()
    for path in templates():
        names.update(TEMPLATE_NAME.findall(path.read_text()))
    for path in sorted((PRODUCTION / "stack").glob("*.yml")):
        names.update(STACK_NAME.findall(path.read_text()))
    for path in sorted((PRODUCTION / "host").rglob("*.sh")):
        text = path.read_text()
        for group in re.findall(r"kv_need ([A-Z0-9_ ]+)", text):
            names.update(group.split())
        names.update(re.findall(r'"\$\{([A-Z][A-Z0-9_]*):\?\}"', text))
    names.discard("OWNER_VALUE")
    return names


def stack_configs(values, out_dir=RENDERED):
    out_dir.mkdir(parents=True, exist_ok=True)
    versions = {}
    for template, (output, version, prefix) in STACK_CONFIGS.items():
        text = render((PRODUCTION / template).read_text(), values)
        (out_dir / output).write_text(text)
        versions[version] = prefix + "_" + hashlib.sha256(text.encode()).hexdigest()[:12]
    return versions


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--inputs")
    parser.add_argument("--template")
    parser.add_argument("--output")
    parser.add_argument("--stack-configs", action="store_true")
    parser.add_argument("--list-names", action="store_true")
    args = parser.parse_args(argv)
    if args.list_names:
        print("\n".join(sorted(referenced_names())))
        return 0
    if not args.inputs:
        parser.error("--inputs is required")
    values = read_inputs(args.inputs)
    if args.stack_configs:
        for name, value in stack_configs(values).items():
            print(f"{name}={value}")
        return 0
    if not (args.template and args.output):
        parser.error("--template and --output are required")
    text = render(Path(args.template).read_text(), values)
    Path(args.output).write_text(text)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ValueError as error:
        print("render refused: " + str(error), file=sys.stderr)
        raise SystemExit(1)
