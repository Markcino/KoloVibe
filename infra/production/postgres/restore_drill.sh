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
"$bindir/pg_ctl" -D "$SCRATCH" -w -t 14400 -l "$SCRATCH/drill.log" \
  -o "-c listen_addresses='' -c unix_socket_directories='$socket' -c archive_mode=off -c port=55432 -c synchronous_standby_names=''" start
# Wait until recovery has reached the target and promoted.
until [ "$(psql -h "$socket" -p 55432 -XAtc 'select pg_is_in_recovery()' postgres)" = f ]; do sleep 5; done
t2=$(now)
db="$(psql -h "$socket" -p 55432 -XAtc "select datname from pg_database where datname not in ('postgres','template0','template1') order by 1 limit 1" postgres)"
psql -h "$socket" -p 55432 -X -d "$db" -c 'ANALYZE' >/dev/null
results="$(psql -h "$socket" -p 55432 -X -d "$db" -f "$here/restore_drill_verify.sql")"
t3=$(now)
"$bindir/pg_ctl" -D "$SCRATCH" -m fast stop
[ "$KEEP" = 1 ] || rm -rf "${SCRATCH:?}"/*
rm -rf "$socket"

python3 - "$EVIDENCE" "$TARGET" "$t0" "$t1" "$t2" "$t3" "$results" <<'PY'
import json, sys
path, target, t0, t1, t2, t3, results = sys.argv[1], sys.argv[2], *map(int, sys.argv[3:7]), sys.argv[7]
checks = [dict(zip(("check", "result", "detail"), line.split("|", 2))) for line in results.splitlines() if line.strip()]
failed = [c["check"] for c in checks if c["result"] == "FAIL"]
evidence = {
    "drill": "kolovibe-pitr", "target_time": target,
    "seconds": {"restore_fetch": t1 - t0, "wal_replay_and_promote": t2 - t1, "verification": t3 - t2, "total": t3 - t0},
    "rto_target_seconds": 4 * 3600, "within_rto_target": (t3 - t0) <= 4 * 3600,
    "checks": checks, "result": "FAIL" if failed else "PASS",
    "note": "Drill on an isolated copy. RPO is assessed by the operator from latest_outbox_* versus the target time and "
            "the archive-freshness alert history; a PASS here is one drill's evidence, not production acceptance.",
}
open(path, "w").write(json.dumps(evidence, indent=2) + "\n")
print(json.dumps({k: evidence[k] for k in ("result", "seconds", "within_rto_target")}))
sys.exit(1 if failed else 0)
PY
