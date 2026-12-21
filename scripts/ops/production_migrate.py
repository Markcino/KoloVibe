"""Run the production migration jobs one at a time, in the reviewed order, stopping at the first failure.

PREPARED, NOT PROVEN. The jobs are defined in infra/production/stack/migrations.yml (generated): each is a Swarm
`replicated-job` on the shared release image that runs `manage.py migrate --noinput` for one service with that
service's MIGRATION login, acting as the schema owner role (D11-002). They are never `docker stack deploy`ed (that would
start them all at once).

    # print the exact docker commands (no values: every credential is a Swarm secret), touch nothing
    python3 scripts/ops/production_migrate.py --inputs /etc/kolovibe/owner-inputs.env
    # run them (Swarm manager, inside an approved change window, after a verified fresh backup)
    sudo python3 scripts/ops/production_migrate.py --inputs /etc/kolovibe/owner-inputs.env --execute
    # one service only (e.g. after a failure has been fixed); later services still follow in order
    ... --from migrate-finance

Before: run infra/postgres/schema_isolation.sql as the DBA (roles, schemas, grants), and deploy the database relay
stack (infra/production/stack/data-relay.yml as `kolovibe_prod_data`): every job reaches PostgreSQL only through its
`kolovibe-db` alias, which Swarm publishes only once the relay is healthy (D-01). `--execute` refuses to start while the
relay is not fully running. After: re-run schema_isolation.sql so grants cover tables the migrations created (Finance
column grants in particular), as that file instructs. The console's `migrate-web` job runs last (D-02).
Rollback never reverses a migration: releases must be expand/contract compatible (runbook section 6).
"""

import argparse
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts/ops"))
MIGRATIONS = ROOT / "infra/production/stack/migrations.yml"
STACK_PREFIX = "kolovibe_prod"
RELAY_SERVICE = "kolovibe_prod_data_db-relay"


def load(inputs):
    from render_production_templates import read_inputs
    from validate_production_stack import load_stack

    return load_stack(MIGRATIONS, read_inputs(inputs) if isinstance(inputs, (str, Path)) else inputs)


def create_command(name, spec, networks):
    """`docker service create` argv for one job, from its stack definition. Contains names only, never values."""
    deploy = spec["deploy"]
    limits, reserve = deploy["resources"]["limits"], deploy["resources"]["reservations"]
    argv = ["docker", "service", "create", "--name", f"{STACK_PREFIX}_{name}", "--mode", "replicated-job",
            "--restart-condition", "none", "--detach",
            "--user", spec["user"], "--read-only", "--cap-drop", "ALL",
            "--limit-cpu", str(limits["cpus"]), "--limit-memory", str(limits["memory"]),
            "--reserve-cpu", str(reserve["cpus"]), "--reserve-memory", str(reserve["memory"]),
            "--no-healthcheck", "--label", "kolovibe.migration=" + name,
            "--entrypoint", spec["entrypoint"][0]]
    for volume in spec.get("volumes", ()):
        if not (isinstance(volume, dict) and volume.get("type") == "tmpfs"):
            raise ValueError("A migration job mounts only tmpfs volumes")
        argv += ["--mount", "type=tmpfs,destination=" + volume["target"]]
    for constraint in deploy["placement"]["constraints"]:
        argv += ["--constraint", constraint]
    for network in spec["networks"]:
        argv += ["--network", networks[network]["name"]]
    for key, value in spec["environment"].items():
        argv += ["--env", f"{key}={value}"]
    for secret in spec["secrets"]:
        argv += ["--secret", "source={source},target={target},uid={uid},gid={gid},mode={mode:04o}".format(**secret)]
    argv += [spec["image"], *spec["entrypoint"][1:], *spec["command"]]
    return argv


def plan(stack, start=None):
    order = stack["x-migration-order"]
    if set(order) != set(stack["services"]) or len(order) != len(set(order)):
        raise ValueError("x-migration-order must name every migration job exactly once")
    if start is not None:
        if start not in order:
            raise ValueError("Unknown migration job: " + start)
        order = order[order.index(start):]
    return [(name, create_command(name, stack["services"][name], stack["networks"])) for name in order]


def wait(name, run=subprocess.run, sleep=time.sleep, timeout=1800):
    service = f"{STACK_PREFIX}_{name}"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        states = run(["docker", "service", "ps", service, "--format", "{{.CurrentState}}"],
                     capture_output=True, text=True, check=True).stdout.split("\n")
        current = states[0].split(" ")[0] if states and states[0] else ""
        if current == "Complete":
            return True
        if current in ("Failed", "Rejected", "Shutdown"):
            return False
        sleep(5)
    return False


def relay_ready(run=subprocess.run):
    """D-01: the database relay stack is deployed and every one of its tasks is running (that is, healthy)."""
    result = run(["docker", "service", "ls", "--filter", "name=" + RELAY_SERVICE, "--format", "{{.Name}} {{.Replicas}}"],
                 capture_output=True, text=True, check=True)
    for line in result.stdout.splitlines():
        name, _, replicas = line.partition(" ")
        if name == RELAY_SERVICE:
            running, _, desired = replicas.split(" ")[0].partition("/")
            return running.isdigit() and desired.isdigit() and int(desired) > 0 and running == desired
    return False


def execute(steps, run=subprocess.run, sleep=time.sleep):
    if not relay_ready(run):
        print(f"STOPPED: {RELAY_SERVICE} is not deployed or not fully running. Deploy the relay stack first "
              "(runbook section 5) and wait until every task is running. No migration was started.", file=sys.stderr)
        return 1
    for name, argv in steps:
        print("starting", name, flush=True)
        run(argv, check=True, stdout=subprocess.DEVNULL)
        ok = wait(name, run=run, sleep=sleep)
        logs = ["docker", "service", "logs", "--no-task-ids", f"{STACK_PREFIX}_{name}"]
        print("  inspect output with:", " ".join(logs))
        if not ok:
            print(f"STOPPED: {name} did not complete. Later migrations were not run. Fix, then re-run with "
                  f"--from {name}. The failed job service is kept for its logs.", file=sys.stderr)
            return 1
        run(["docker", "service", "rm", f"{STACK_PREFIX}_{name}"], check=True, stdout=subprocess.DEVNULL)
        print("  complete", name)
    print("All migration jobs completed. Now re-run infra/postgres/schema_isolation.sql as the DBA.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--inputs", required=True, help="rendered owner inputs file")
    parser.add_argument("--from", dest="start", help="first migration job to run")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    steps = plan(load(args.inputs), args.start)
    if not args.execute:
        for name, command in steps:
            print(f"# {name}\n" + " ".join(command) + "\n")
        print("DRY RUN: nothing was started.")
        return 0
    return execute(steps)


if __name__ == "__main__":
    raise SystemExit(main())
