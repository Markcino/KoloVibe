# Production deploy and rollback runbook (OVHcloud Option B)

**Status: PREPARED, NOT RUN.** Written 19 December 2026 against the artifacts in [`infra/production/`](../../infra/production/README.md).
No step below has been executed in any environment. Every timing, size and threshold is an owner input
([`owner-inputs.env.template`](../../infra/production/owner-inputs.env.template)). Merged, deployed and accepted stay
separate states (AGENTS.md): this document authorizes nothing. A production deploy needs the owner's written approval
naming the release manifest, the change window and the rollback target. Live payments, payouts and ad charging stay
behind closed flags whatever this runbook says.

## 0. Gates before the first production deploy

| Gate | Evidence required | State today |
| --- | --- | --- |
| G-1 Servers ordered, private network provider-confirmed (architecture section 6) | order record, private NIC readback | NOT STARTED (owner) |
| G-2 Application production settings profile merged (README blocker B-1) | merged PR, its tests | NOT STARTED |
| G-3 Off-site backup account funded; cipher passphrase and Swarm unlock key in offline custody | custody record (who, where, tested) | NOT STARTED (owner) |
| G-4 All owner inputs filled; `validate_production_stack.py --inputs` passes on the real file | command output | BLOCKED on G-1 |
| G-5 Host steps 10 to 60 converge (`--check` exits 0 on all three nodes) | three readback logs | BLOCKED on G-1 |
| G-6 First full backup taken and `pgbackrest check` passed; restore drill PASS (section 9) | drill evidence JSON | BLOCKED on G-5 |
| G-7 Exact DHI RabbitMQ digest reviewed: image uid, absolute cookie secret target, quorum default, Celery compatibility with quorum queues | review note | NOT STARTED |
| G-8 Grafana Cloud metrics and alerts for WAL-archive freshness, backup age, disk, 5xx (OPS-20/21) | alert test received and acknowledged | NOT STARTED |
| G-9 Independent security assurance and production readiness review (#164) | signed review | NOT STARTED (owner) |
| G-10 Load and N-1 tests sized every `*_CPU_*`/`*_MEMORY_*` input (#160, #274) | test report | NOT STARTED |

Any gate that is BLOCKED, NOT RUN or PARTIAL is not PASS.

## 1. Roles and key custody

* **Operators**: the named accounts in `OPERATOR_ACCOUNTS` (three or fewer). SSH keys only; no shared login.
* **Swarm unlock key**: printed once by `docker swarm init --autolock`. Write it to the offline custody immediately;
  it is needed after every manager restart (`docker swarm unlock`). Rotate with `docker swarm unlock-key --rotate`
  after any suspected exposure, then update custody.
* **Backup cipher passphrase** (`repo1-cipher-pass`): generated offline by the owner, typed once into `60-postgres.sh`,
  held offline outside both providers. Without it no backup can be restored, so test the custody copy in every drill.
* **Internal CA and database CA private keys**: offline; only certificates are installed on hosts and in Swarm secrets.
* **Cloudflare tunnel credential**: written by the owner from their Cloudflare account to each ingress node.

## 2. First-time build-out (each node, in order; `--check` first, review the drift, then `--apply`)

1. Order servers with the rendered [`cloud-init`](../../infra/production/host/cloud-init.user-data.yaml.template).
2. Copy the repository at the reviewed commit and `/etc/kolovibe/owner-inputs.env` (root 0600) to the node. Mark it:
   `sudo touch /etc/kolovibe/production-node` (the restore drill refuses to run on a marked node).
3. `10-harden.sh`, `20-firewall.sh` (refuses `--apply` if your SSH source is outside `ADMIN_SSH_SOURCE_CIDRS`),
   `30-docker.sh`.
4. `40-swarm.sh --apply --init` on m1; record the unlock key (section 1); `--apply --join` on m2 and m3; `--check` on all.
5. `50-edge.sh` on the ingress nodes; `60-postgres.sh` on m1 (`--stanza-create`) and m2 (seed first, postgres README).
6. As the DBA on the fresh primary: `psql -f infra/postgres/schema_isolation.sql`, then create the logins listed in
   the [postgres README](../../infra/production/postgres/README.md) with `CONNECTION LIMIT`s.

## 3. Secrets bootstrap (once, then per rotation)

1. `python3 scripts/ops/production_secrets.py inventory` and check it against the stack (123 secrets at the time of
   writing). Prepare the `file` kind inputs (PEM certificates and keys, caller/peer JSON maps) on an offline machine.
2. On m1: `sudo python3 scripts/ops/production_secrets.py create --execute`. It creates only missing secrets, reads
   operator values hidden, generates random/Fernet values and broker passwords, and builds the broker definitions
   from this run's passwords. It never prints a value.
3. Shred the prepared files. Rotation: create `_v2` names, re-render the stack with the new names, deploy, then remove
   `_v1` after the overlap period (90-day rotation target from DEC-P2-07 where supported).

## 4. Prepare the release

1. Take the digests from the CI `published-image-<sha>` artifact of a `main` commit that passed every gate.
2. Draft: `python3 scripts/ops/production_release_manifest.py draft --revision <sha> --release-id <id>
   --previous-release-id <current> --services ... --media-worker ... --web ... --rabbitmq ... --edge-bridge ... --r2-proxy ...`
3. Commit it under `docs/operations/releases/` by reviewed PR. Check the DEC-P2-31 FFmpeg risk-acceptance expiry.
4. `production_release_manifest.py env <manifest>` and merge its output into the owner inputs file; then
   `render_production_templates.py --inputs <file> --stack-configs` and merge the three `*_CONF_VERSION` lines.
5. `python3 scripts/validate_production_stack.py --inputs /etc/kolovibe/owner-inputs.env` must pass.

## 5. Deploy

1. **Preflight** (read-only): `docker node ls` (three managers Ready, Reachable), `docker info` (Swarm locked state
   handled), `pgbackrest --stanza=kolovibe info` (newest backup inside the budget), primary/standby lag, broker
   `rabbitmq-diagnostics check_running` on each member, and the current release recorded as the rollback target.
2. **Fresh backup**: `sudo -u postgres pgbackrest --stanza=kolovibe --type=diff backup` and record its label.
3. **Migrations** (only if `migration_heads` changed): `python3 scripts/ops/production_migrate.py --inputs ...` (dry
   run, review), then `--execute`. It runs one job at a time in the reviewed order and stops at the first failure.
   Then re-run `schema_isolation.sql` as the DBA so grants cover new tables.
4. **Stack**: `set -a; . /etc/kolovibe/owner-inputs.env; set +a; cd infra/production/stack;
   docker stack deploy --with-registry-auth --prune -c production.yml kolovibe_prod`. Each service updates one task at
   a time, `stop-first`, monitors 60 s and rolls itself back on failure.
5. **Verify**: `docker stack services kolovibe_prod` (every replica count met), `docker service ps --no-trunc` (no
   restarts), every healthcheck healthy, `curl` the public `/health/ready` through Cloudflare, a privileged console
   login with MFA, and the synthetic journeys of the release checklist. Record outputs in the release record.

## 6. Migration compatibility rule (what makes rollback safe)

Rollback never reverses a migration (`infra/swarm/README.md`). Every release must therefore be **expand/contract**:
release N+1's migrations may only add (tables, nullable columns, indexes created concurrently, new constraints
`NOT VALID` first); code of release N must still run against N+1's schema. Dropping or renaming a column happens in a
later release, after no deployed code reads it. A release that breaks this rule must say so in its manifest PR and
name its data-restore plan before approval.

## 7. Rollback

* **Automatic**: a failing update rolls the service back by itself (`failure_action: rollback`). Check
  `docker service inspect --format '{{.UpdateStatus.State}}'` and record it.
* **Application rollback** (schema compatible, section 6): export the image inputs from the manifest named
  `previous_release_id`, validate, `docker stack deploy` again. Do not run migrations.
* **Single service**: `docker service rollback kolovibe_prod_<service>` (returns to its previous spec).
* **After a non-compatible migration or data damage**: stop. Freeze writes (scale APIs, workers and console to 0),
  get owner approval, then restore with PITR to just before the migration (section 9 procedure, against a new primary
  under the postgres README failover steps), reconcile Finance (`verify_ledger`), outbox/inbox, deletion/legal-hold
  journal and audit chain **before** reopening ingress.
* **Broker**: definitions are re-imported on boot; a member is rolled back alone with the previous `RABBITMQ_IMAGE`.

## 8. Routine operations

* **Broker upgrade**: one member at a time: `docker service update --image <digest> kolovibe_prod_rabbitmq-N`, wait for
  `rabbitmq-diagnostics check_running` and `rabbitmq-queues check_if_node_is_quorum_critical` to pass before the next.
* **Host patching**: security updates install automatically; reboots are manual, one node at a time, after
  `docker node update --availability drain` (APIs move only where placement allows), `docker swarm unlock` after boot,
  then `--availability active`. Never reboot the PostgreSQL primary without the failover decision.

## 9. Restore drill (monthly once backups exist; required for G-6)

On an isolated drill host (never a node marked `production-node`):
`sudo -u postgres infra/production/postgres/restore_drill.sh --target-time '<UTC timestamp>' --scratch /srv/drill/pg
--evidence /srv/drill/evidence-<date>.json`, then run Finance `verify_ledger` against the restored copy. The JSON
records restore, replay and verification seconds and the check results. Compare `latest_outbox_*` with the target to
estimate data loss. Store the evidence with the drill record. One PASS is one drill's evidence; RPO 15 min and RTO 4 h
remain **unproven targets** until repeated drills and the alert history support them.
