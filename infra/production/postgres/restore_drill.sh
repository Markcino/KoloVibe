#!/usr/bin/env bash
# KoloVibe timed point-in-time restore drill (audit OPS-09). PREPARED, NOT RUN: no backup exists yet.
#
# Runs on an ISOLATED drill host that has pgBackRest, the matching PostgreSQL major version, the repository
# configuration and READ access to the off-site repository. It restores base backup + WAL to a declared target time
# into an empty scratch directory, starts that copy on a Unix socket only (no TCP listener, archiving off, so it can
# never push WAL into the production repository), runs restore_drill_verify.sql and writes a timed JSON evidence file.
#
#   sudo -u postgres ./restore_drill.sh --target-time '2027-01-31 03:00:00+00' --scratch /srv/drill/pg \
#        --evidence /srv/drill/evidence-$(date -u +%Y%m%dT%H%M%SZ).json
#
# Guards: refuses on a host marked as a production node (/etc/kolovibe/production-node), refuses a non-empty scratch
# directory, and never touches the production cluster or its data directory.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
TARGET="" SCRATCH="" EVIDENCE="" STANZA=kolovibe KEEP=0
while [ $# -gt 0 ]; do
  case "$1" in
    --target-time) TARGET="$2"; shift ;;
    --scratch) SCRATCH="$2"; shift ;;
    --evidence) EVIDENCE="$2"; shift ;;
    --keep) KEEP=1 ;;
    *) echo "usage: $0 --target-time TS --scratch DIR --evidence FILE [--keep]" >&2; exit 2 ;;
  esac
  shift
done
[ -n "$TARGET" ] && [ -n "$SCRATCH" ] && [ -n "$EVIDENCE" ] || { echo "missing argument" >&2; exit 2; }
if [ -e /etc/kolovibe/production-node ]; then echo "refusing: this is a production node; use an isolated drill host" >&2; exit 2; fi
if [ -d "$SCRATCH" ] && [ -n "$(ls -A "$SCRATCH")" ]; then echo "refusing: $SCRATCH is not empty" >&2; exit 2; fi
mkdir -p "$SCRATCH"; chmod 700 "$SCRATCH"
bindir="$(pg_config --bindir)"
socket="$(mktemp -d)"
now() { date -u +%s; }

t0=$(now)
pgbackrest --stanza="$STANZA" --pg1-path="$SCRATCH" --type=time --target="$TARGET" \
  --target-action=promote --archive-mode=off --delta=n restore
t1=$(now)
# D-09: on a Debian/PGDG host the cluster configuration lives in /etc/postgresql/<major>/<cluster>, outside the data
# directory, so a restored copy has no postgresql.conf, pg_hba.conf or pg_ident.conf and cannot start. Write a minimal
# drill-only set: nothing from production is copied (no archive_command, no listener, no replication), and only the
# local OS user that runs the drill may connect, over the private Unix socket.
if [ ! -e "$SCRATCH/postgresql.conf" ]; then
  printf '%s\n' "# KoloVibe restore drill only; settings are passed on the pg_ctl command line." > "$SCRATCH/postgresql.conf"
  # E-02 (local end-to-end test, 21 December 2026): recovery refuses to run with a lower value than the primary had
  # for these settings ("max_connections = 100 is a lower setting than on the primary server"). Copy exactly the
  # values the restored control file records, so the drill matches whatever the production cluster used.
  LC_ALL=C "$bindir/pg_controldata" "$SCRATCH" | awk -F': *' '
    $1 == "max_connections setting"           { print "max_connections = " $2 }
    $1 == "max_worker_processes setting"      { print "max_worker_processes = " $2 }
    $1 == "max_wal_senders setting"           { print "max_wal_senders = " $2 }
    $1 == "max_prepared_xacts setting"        { print "max_prepared_transactions = " $2 }
    $1 == "max_locks_per_xact setting"        { print "max_locks_per_transaction = " $2 }' >> "$SCRATCH/postgresql.conf"
fi
if [ ! -e "$SCRATCH/pg_hba.conf" ]; then
  printf '%s\n' "local all $(id -un) peer" > "$SCRATCH/pg_hba.conf"
fi
[ -e "$SCRATCH/pg_ident.conf" ] || : > "$SCRATCH/pg_ident.conf"
chmod 600 "$SCRATCH/postgresql.conf" "$SCRATCH/pg_hba.conf" "$SCRATCH/pg_ident.conf"
# Never leave the restored copy running if a later step fails.
trap '"$bindir/pg_ctl" -D "$SCRATCH" -m immediate stop >/dev/null 2>&1 || true; rmdir "$socket" 2>/dev/null || true' EXIT
record_recovery_failure() {
  local failed_at
  failed_at="$(now)"
  printf 'restore_recovery|FAIL|%s\n' "$1" \
    | python3 -I "$here/restore_drill_evidence.py" "$EVIDENCE" "$TARGET" "$t0" "$t1" "$failed_at" "$failed_at"
  exit 1
}
if ! "$bindir/pg_ctl" -D "$SCRATCH" -w -t 14400 -l "$SCRATCH/drill.log" \
  -o "-c listen_addresses='' -c unix_socket_directories='$socket' -c archive_mode=off -c port=55432 -c synchronous_standby_names=''" start; then
  record_recovery_failure "The restored server could not start. See drill.log in the scratch directory."
fi
# Wait until recovery has reached the target and promoted.
# E-02: stop waiting if recovery ends the server (for example a target time with no later commit), instead of looping
# forever; the evidence then records the failure.
until [ "$(psql -h "$socket" -p 55432 -X -q -A -t -c 'select pg_is_in_recovery()' postgres 2>/dev/null)" = f ]; do
  if ! "$bindir/pg_ctl" -D "$SCRATCH" status >/dev/null 2>&1; then
    record_recovery_failure "The restored server stopped before promotion. See drill.log in the scratch directory."
  fi
  sleep 5
done
t2=$(now)
db="$(psql -h "$socket" -p 55432 -X -q -A -t -c "select datname from pg_database where datname not in ('postgres','template0','template1') order by 1 limit 1" postgres)"
# A copy with no application database still gets verified (against postgres), so the missing schemas are recorded as
# FAIL rows in the evidence instead of the drill ending without one.
db="${db:-postgres}"
psql -h "$socket" -p 55432 -X -q -d "$db" -c 'ANALYZE' >/dev/null
# D-10: -q keeps psql's `\pset` confirmations out of the rows; -A -t -F '|' give exactly check|result|detail lines.
# A verification error is evidence too: it becomes a FAIL row instead of ending the drill without a record.
status=0
results="$(psql -h "$socket" -p 55432 -X -q -A -t -F '|' -v ON_ERROR_STOP=1 -d "$db" \
  -f "$here/restore_drill_verify.sql" 2>"$socket/verify.err")" || status=$?
if [ "$status" != 0 ]; then
  results="$results
verification_sql|FAIL|psql exited $status: $(tr '\n|' '  ' < "$socket/verify.err" | cut -c1-500)"
fi
t3=$(now)
"$bindir/pg_ctl" -D "$SCRATCH" -m fast stop
trap - EXIT
[ "$KEEP" = 1 ] || rm -rf "${SCRATCH:?}"/*
rm -rf "$socket"

printf '%s\n' "$results" | python3 -I "$here/restore_drill_evidence.py" "$EVIDENCE" "$TARGET" "$t0" "$t1" "$t2" "$t3"
