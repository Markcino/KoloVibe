# Production PostgreSQL: primary/standby, pgBackRest, PITR drill

**Status: PREPARED, NOT PROVEN.** No production server exists, no backup has been taken and no restore has run.
Nothing here is evidence for RPO 15 min or RTO 4 h (architecture section 10: those stay **unproven targets**).

Topology (DEC-P2-20 Option B, architecture section 7): host-installed PGDG PostgreSQL, primary on `m1`, physical
streaming standby on `m2`, **manual fenced failover** (no Patroni/etcd; two database nodes are not a consensus
system). Containers reach the database only through the `db-relay` Swarm service (alias `kolovibe-db`, TCP
passthrough, one backend: the current primary). libpq verifies the server certificate (`sslmode=verify-full`), so
the server certificate carries the SAN `kolovibe-db`.

| File | Purpose |
| --- | --- |
| `postgresql.production.conf.template` | TLS 1.3, SCRAM, WAL archiving through pgBackRest, replication, no statement/parameter logging |
| `pg_hba.conf.template` | `hostssl` + `scram-sha-256` only, per login pattern and private source; everything else `reject` |
| `pgbackrest.conf.template` | S3-compatible off-site repository at another provider, client-side AES-256 encryption, time-based retention |
| `restore_drill.sh`, `restore_drill_verify.sql`, `restore_drill_evidence.py` | timed PITR restore on an isolated host plus invariant checks, JSON evidence |

Installed by [`../host/60-postgres.sh`](../host/60-postgres.sh) (`--check` first). Roles, schemas and grants come from
[`infra/postgres/schema_isolation.sql`](../../postgres/schema_isolation.sql) run by the DBA on a **fresh** cluster
(audit OPS-13: production is never converted from staging).

## Logins (names only; passwords are Swarm secrets or typed by the DBA)

| Login | Member of | Used by |
| --- | --- | --- |
| `kolovibe_<svc>_app` | `kolovibe_<svc>_rt` only | the service's API and workers |
| `kolovibe_<svc>_migrator` | `kolovibe_<svc>` (owner role) | that service's migration job only (`KOLOVIBE_DB_MIGRATION_ROLE`) |
| `kolovibe_web_app` | `kolovibe_web_rt` only | privileged console |
| `kolovibe_web_migrator` | `kolovibe_web` (owner role of the `web` schema) | the console's `migrate-web` job only (`KOLOVIBE_WEB_DB_MIGRATION_ROLE`) |
| `kolovibe_replicator` | `REPLICATION` attribute | the standby only |

Create each login with `CREATE ROLE ... LOGIN CONNECTION LIMIT <n>`; the per-login limits must sum below
`PG_MAX_CONNECTIONS` minus the superuser reserve (owner input, sized from #274 telemetry). Set passwords with `\password`
in `psql` so they never appear in shell history, then enter the same value when `production_secrets.py` asks.

## Seeding the standby (m2), once

1. On m2, with PostgreSQL installed and stopped and its data directory empty:
   `sudo -u postgres pg_basebackup -h <primary private address> -U kolovibe_replicator -D /var/lib/postgresql/<major>/main
   -X stream -R -S kolovibe_standby -C --checkpoint=fast` (the password is typed; `sslmode=verify-full` via `PGSSLMODE`
   and `PGSSLROOTCERT`).
2. `sudo ./60-postgres.sh --check`, then start. Confirm on the primary:
   `select application_name, state, sync_state, replay_lag from pg_stat_replication;`

## Synchronous or asynchronous (owner decision `PG_SYNCHRONOUS_STANDBY_NAMES`)

Asynchronous: standby loss never stops writes, but committed transactions within the replication lag are lost if the
primary is lost, and RPO then depends on WAL archiving. Synchronous (`'FIRST 1 (kolovibe_standby)'`): no
acknowledged commit is lost, but **standby loss stops all writes** until the operator relaxes the setting. This is an
owner decision with an RPO/availability trade-off; the template forces an explicit choice.

## Manual fenced failover (primary lost)

1. **Freeze writes**: scale every API, worker and the console to zero (`docker service scale <name>=0` for each
   replicated service in the stack). Record the time: it starts the RTO clock.
2. **Fence the old primary**: confirm in the provider console that it is powered off, or that PostgreSQL is stopped and
   its private interface is down. Never promote while the old primary could still accept writes.
3. On m2: `select pg_last_wal_receive_lsn(), pg_last_wal_replay_lsn(), pg_last_xact_replay_timestamp();` and record
   them (the evidence of what may have been lost).
4. Promote: `sudo -u postgres pg_ctl promote -D /var/lib/postgresql/<major>/main`, then on m2 run
   `pgbackrest --stanza=kolovibe check` so archiving continues from the new primary.
5. Re-route: render `db-relay-haproxy.cfg` with `PG_PRIMARY_PRIVATE_ADDRESS` = m2, export the new content-addressed
   `DB_RELAY_CONF_VERSION` it prints, `docker stack deploy -c data-relay.yml kolovibe_prod_data` (the relay is its
   own stack), then scale the application back up.
6. Reconcile before reopening ingress: Finance `verify_ledger`, outbox/inbox backlogs, the deletion/legal-hold journal
   and the audit chain (architecture section 10).
7. The old primary rejoins only after `pg_rewind` (or a fresh `pg_basebackup`) as a standby. Never start it as a primary.

## Backups and the restore drill

* `pgbackrest-full.timer` and `pgbackrest-diff.timer` (owner schedule), continuous WAL through `archive_command`.
* `pgbackrest --stanza=kolovibe info` shows the newest backup and archive; alert when the newest archived WAL is older
  than the RPO budget (audit OPS-21, Grafana rule not yet written).
* `restore_drill.sh` restores to a target time on an isolated host, verifies D11-002 ownership, the Finance append-only
  triggers and schema presence, and writes timed JSON evidence. Run Finance `verify_ledger` against the restored copy
  as well. Monthly once backups exist (DEC-P2-07). Until it has run, RTO is **NOT RUN**.
