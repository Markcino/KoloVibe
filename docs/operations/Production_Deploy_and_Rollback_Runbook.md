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
| G-2 Application production settings profile merged (README blocker B-1) | merged PR, its tests | MERGED (PR 480; settings tests only, never run on a host). Stack inputs wired by the stack alignment change; not deployed |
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
6. As the DBA on the fresh primary: `psql -f infra/postgres/schema_isolation.sql` (every service schema and the
   console's `web` schema, each owned by its owner role), then create the logins listed in the
   [postgres README](../../infra/production/postgres/README.md) with `CONNECTION LIMIT`s, including the console's
   `kolovibe_web_app` (granted `kolovibe_web_rt`) and `kolovibe_web_migrator` (granted `kolovibe_web`).

## 3. Secrets bootstrap (once, then per rotation)

1. `python3 scripts/ops/production_secrets.py inventory` and check it against the stack (139 secrets at the time of
   writing, across `production.yml`, `migrations.yml` and `data-relay.yml`). Prepare the `file` kind inputs (PEM certificates and keys, caller/peer JSON maps) on an offline machine.
   * **Activation first.** The production activation inputs in the owner inputs file (`PROD_ACCOUNTS_ENABLED`,
     `PROD_PRIVILEGED_ENABLED`, `PROD_CREATOR_ONBOARDING_ENABLED` and one `PROD_<SERVICE>_CAPABILITIES` list per
     service) are an **owner decision**: record the decision, then write the values. Each switch is `0` or `1`; each
     list is a sorted, comma-separated subset of that service's capabilities, and an empty value (`NAME=` with nothing
     after it) keeps every capability of that service closed. Nothing has a default: the stack refuses an unset name.
     Finance, Events and Advertising have no input; money and advertising stay closed.
   * **Trusted-peers files must match the activation inputs exactly.** The runtime refuses to start when a
     `*_trusted_peers` / `*_audit_peers` JSON map holds more or fewer keys than the enabled capabilities need
     (`services/staging_runtime/capabilities.py`: `gateway_peers` for the Gateway, `receiver_peers` for Moderation,
     Points and the other receivers; Identity's map is `{"audit": ...}` once privileged sessions are on). Run
     `python3 scripts/validate_production_stack.py --inputs /etc/kolovibe/owner-inputs.env` after writing the
     activation values: it prints the exact keys each file must hold. With everything closed the Gateway map holds
     `content` and `creators` (plus `identity` once accounts are on). Every value is a canonical `https://<service>:8000`
     origin with no path, user or query, and the Gateway's caller entry must exist in each peer's caller map.
   * **The account switch needs the approvals files** (`prod_gateway_approvals_v1`, `prod_identity_approvals_v1`): JSON
     with non-empty `identity`, `smtp`, `credentials` and `transport` references, plus `mfa` and `audit` once privileged
     sessions are on. They are mounted whatever the switch says, so prepare a file even when accounts stay closed.
   * **Internal TLS names.** The console calls the Gateway as `https://gateway:8000` and verifies it against the
     internal CA, so the Gateway certificate must carry the SAN `gateway` (the Gateway also lists `gateway` among its
     allowed hosts). Each service certificate must carry the service name its callers use.
2. On m1: `sudo python3 scripts/ops/production_secrets.py create --execute`. It creates only missing secrets, reads
   operator values hidden, generates random/Fernet values and broker passwords, and builds the broker definitions
   from this run's passwords. It never prints a value. Django keys (every service and the console) are 64 random
   characters, above the production profile's 50-character minimum.
   It also generates the SEC-02 step-up pair (ADR-SEC-002) in one step: `prod_identity_step_up_signing_v1` (Identity's
   private Ed25519 key, `{"key_id", "private_key"}`, mounted only on the Identity API process) and
   `prod_finance_step_up_trust_v1` (`{"identity": {key_id: public_key}}`, mounted only on the Finance API process).
   Both are created together or not at all; if one exists without the other the run refuses and the pair must be
   rotated.
   It also generates the signed-event keys (D-08, `service/event_signing.py`): one Ed25519 signing key
   `prod_<service>_event_signing_v1` and one trust file `prod_<service>_event_trust_v1` for every service with a
   broker-connected process (Content, Creators, Engagement, Identity, Moderation, Points, and the E-09 erasure-only
   processes of Business, Finance, Events and Advertising, DEC-P2-33). Each trust file holds the
   public keys of exactly the producers that service accepts (`render_production_stack.event_trust()`). They are mounted
   only on processes that hold that service's broker account. The set is all or nothing: private keys cannot be read
   back to rebuild a trust file, so a partial set refuses and the whole set is rotated to `_v2`. Rotation: create a `_v2` pair, first deploy a Finance trust file that holds both public keys, then switch
   Identity to the `_v2` signing key, then drop the `_v1` key from the trust file after the 300 s attestation lifetime.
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
3. **Database relay** (every deploy, before any migration; D-01): `set -a; . /etc/kolovibe/owner-inputs.env; set +a;
   cd infra/production/stack; docker stack deploy --with-registry-auth --prune -c data-relay.yml kolovibe_prod_data`.
   Wait until `docker service ls --filter name=kolovibe_prod_data_db-relay` shows every replica running (for example
   `3/3`): Swarm publishes the `kolovibe-db` alias only once a relay task is healthy, and the migration jobs and every
   application process reach PostgreSQL only through it. On the first deploy this stack must exist before step 4.
4. **Migrations** (only if `migration_heads` changed; always on the first deploy):
   `python3 scripts/ops/production_migrate.py --inputs ...` (dry run, review), then `--execute`. It refuses to start
   while the relay of step 3 is not fully running, then runs one job at a time in the reviewed order, the console's
   `migrate-web` last (D-02), and stops at the first failure. Then re-run `schema_isolation.sql` as the DBA so grants
   cover new tables (Finance's runtime gets `SELECT` on its migration history here, which readiness reads; D-05).
5. **Stack**: in the same shell, `docker stack deploy --with-registry-auth --prune -c production.yml kolovibe_prod`.
   Each service updates one task at a time, `stop-first`, monitors 60 s and rolls itself back on failure. Every
   long-running task restarts on any exit after 10 s and never gives up (`restart_policy: any`, D-06), so a task that
   Swarm stopped as unhealthy during a database or broker outage comes back once the dependency does.
6. **Verify**: `docker stack services kolovibe_prod` and `kolovibe_prod_data` (every replica count met),
   `docker service ps --no-trunc` (no unexpected restarts), every healthcheck healthy (the API probe connects to the
   task's own loopback listener and verifies the certificate for the service name, D-04), `curl` the public `/health/ready` through Cloudflare, a privileged console
   login with MFA, and the synthetic journeys of the release checklist. Record outputs in the release record.
   E-09 (DEC-P2-33): the eight erasure-only processes (`business-`, `finance-`, `events-` and `advertising-consumer`
   and `-dispatch`) are running, and `rabbitmqctl list_queues -p /kolovibe name consumers` shows one consumer on each
   of `kolovibe.business`, `kolovibe.finance`, `kolovibe.events` and `kolovibe.advertising` (each worker declares its
   own exchange and queue on first start; until then Identity's erasure fan-out cannot reach that service). An approved
   test deletion then completes with a confirmation from all nine services.
   `points-dispatch` is running too (E-09c), and every broker process shows `KOLOVIBE_EVENT_PUBLISH_MODE=signed` in
   `docker service inspect` (E-09a/b: Identity refuses an unsigned reply and logs it as a dead letter).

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
* **Database relay**: `docker service rollback kolovibe_prod_data_db-relay`, or redeploy `data-relay.yml` with the
  previous `DB_RELAY_CONF_VERSION`. Never remove the relay stack while the application stack runs.

## 8. Routine operations

* **Broker upgrade**: one member at a time: `docker service update --image <digest> kolovibe_prod_rabbitmq-N`, wait for
  `rabbitmq-diagnostics check_running` and `rabbitmq-queues check_if_node_is_quorum_critical` to pass before the next.
* **Host patching**: security updates install automatically; reboots are manual, one node at a time, after
  `docker node update --availability drain` (APIs move only where placement allows), `docker swarm unlock` after boot,
  then `--availability active`. Never reboot the PostgreSQL primary without the failover decision.

## 9. Restore drill (monthly once backups exist; required for G-6)

On an isolated drill host (never a node marked `production-node`):
`sudo -u postgres infra/production/postgres/restore_drill.sh --target-time '<UTC timestamp>' --scratch /srv/drill/pg
--evidence /srv/drill/evidence-<date>.json`, then run Finance `verify_ledger` against the restored copy. On a
Debian/PGDG drill host, whose configuration lives outside the data directory, the script writes a drill-only
`postgresql.conf`, `pg_hba.conf` (the drill user over the Unix socket only) and `pg_ident.conf` into the scratch copy
(D-09); nothing is copied from production. The JSON
records restore, replay and verification seconds and the check results. Compare `latest_outbox_*` with the target to
estimate data loss. Store the evidence with the drill record. One PASS is one drill's evidence; RPO 15 min and RTO 4 h
remain **unproven targets** until repeated drills and the alert history support them.
