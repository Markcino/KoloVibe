#!/usr/bin/env bash
# Step 60 (PostgreSQL nodes only: NODE_POSTGRES_ROLE=primary|standby): PGDG PostgreSQL, TLS, pg_hba, pgBackRest.
# Usage: sudo ./60-postgres.sh [--check|--apply] [--inputs FILE] [--stanza-create]
#
# primary: configures archiving and, with --stanza-create, creates the pgBackRest stanza and runs `check`
#          (which proves one WAL segment reached the off-site repository).
# standby: never initialises a cluster itself. Seed it from the primary with the procedure in
#          infra/production/postgres/README.md (pg_basebackup over TLS with the replication login), then re-run --check.
# Secrets (pgBackRest repository key, secret and cipher passphrase) are read from operator input and written only to
# /etc/pgbackrest/conf.d/secrets.conf (0600 postgres). They are never echoed or stored anywhere else.
. "$(dirname "$0")/lib.sh"
STANZA_CREATE=0; args=()
for a in "$@"; do [ "$a" = --stanza-create ] && STANZA_CREATE=1 || args+=("$a"); done
kv_parse_args "${args[@]}"; kv_require_root; kv_require_os; kv_load_inputs
kv_need NODE_POSTGRES_ROLE PG_MAJOR_VERSION PG_PACKAGE_VERSION PGBACKREST_VERSION
case "$NODE_POSTGRES_ROLE" in primary|standby) ;; none) echo "not a PostgreSQL node: nothing to do"; exit 0 ;;
  *) echo "NODE_POSTGRES_ROLE must be primary, standby or none" >&2; exit 2 ;; esac
PRODUCTION_ROOT="$KV_HERE/.."
conf="/etc/postgresql/$PG_MAJOR_VERSION/main"

for pkg in "postgresql-$PG_MAJOR_VERSION=$PG_PACKAGE_VERSION" "pgbackrest=$PGBACKREST_VERSION"; do
  name="${pkg%%=*}"; version="${pkg##*=}"
  if [ "$(dpkg-query -W -f='${Version}' "$name" 2>/dev/null || true)" != "$version" ]; then
    KV_DRIFT=1; echo "DRIFT   $name not at pinned $version (PGDG apt repository, signed key added under change control)"
    kv_run apt-get install -y --no-install-recommends "$pkg"; kv_run apt-mark hold "$name"
  fi
done

work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
kv_render "$PRODUCTION_ROOT/postgres/postgresql.production.conf.template" "$work/kolovibe.conf"
kv_render "$PRODUCTION_ROOT/postgres/pg_hba.conf.template" "$work/pg_hba.conf"
kv_render "$PRODUCTION_ROOT/postgres/pgbackrest.conf.template" "$work/pgbackrest.conf"
changed=0
kv_file "$work/kolovibe.conf" "$conf/conf.d/kolovibe.conf" 640 postgres:postgres && changed=1
kv_file "$work/pg_hba.conf" "$conf/pg_hba.conf" 640 postgres:postgres && changed=1
kv_file "$work/pgbackrest.conf" /etc/pgbackrest/pgbackrest.conf 640 root:postgres || true

# Server TLS material (issued from the internal database CA; SAN kolovibe-db). Operator-installed, checked here.
for f in server.crt:644 server.key:600 ca.crt:644; do
  p="/etc/postgresql/kolovibe-tls/${f%%:*}"
  [ "$(stat -c '%a %U' "$p" 2>/dev/null)" = "${f##*:} postgres" ] || { KV_DRIFT=1; echo "DRIFT   $p missing or wrong mode/owner"; }
done

secrets=/etc/pgbackrest/conf.d/secrets.conf
if [ "$(stat -c '%a %U' "$secrets" 2>/dev/null)" != "600 postgres" ]; then
  KV_DRIFT=1; echo "DRIFT   $secrets missing"
  if [ "$KV_MODE" = apply ]; then
    read -r -s -p "Backup repository access key id: " k; echo
    read -r -s -p "Backup repository secret key: " s; echo
    read -r -s -p "Backup cipher passphrase (held offline by the owner): " c; echo
    umask 077; install -d -m 750 -o root -g postgres /etc/pgbackrest/conf.d
    printf '[global]\nrepo1-s3-key=%s\nrepo1-s3-key-secret=%s\nrepo1-cipher-pass=%s\n' "$k" "$s" "$c" > "$secrets"
    chown postgres:postgres "$secrets"; chmod 600 "$secrets"; unset k s c
  fi
fi
for d in /var/spool/pgbackrest /var/log/pgbackrest; do
  [ "$(stat -c "%a %U" "$d" 2>/dev/null)" = "750 postgres" ] || { KV_DRIFT=1; echo "DRIFT   $d"; kv_run install -d -m 750 -o postgres -g postgres "$d"; }
done

if [ "$changed" = 1 ]; then kv_run systemctl restart "postgresql@$PG_MAJOR_VERSION-main"; fi
if [ "$NODE_POSTGRES_ROLE" = primary ] && [ "$STANZA_CREATE" = 1 ]; then
  kv_run sudo -u postgres pgbackrest --stanza=kolovibe stanza-create
  kv_run sudo -u postgres pgbackrest --stanza=kolovibe check
fi
# Scheduled backups (primary): systemd timers, schedule from owner inputs.
if [ "$NODE_POSTGRES_ROLE" = primary ]; then
  kv_need BACKUP_FULL_ON_CALENDAR BACKUP_DIFF_ON_CALENDAR
  for kind in full diff; do
    cal_var="BACKUP_$(echo "$kind" | tr a-z A-Z)_ON_CALENDAR"
    printf '[Unit]\nDescription=pgBackRest %s backup (KoloVibe)\n\n[Service]\nType=oneshot\nUser=postgres\nExecStart=/usr/bin/pgbackrest --stanza=kolovibe --type=%s backup\n' "$kind" "$kind" > "$work/pgbackrest-$kind.service"
    printf '[Unit]\nDescription=pgBackRest %s backup schedule\n\n[Timer]\nOnCalendar=%s\nPersistent=true\nRandomizedDelaySec=300\n\n[Install]\nWantedBy=timers.target\n' "$kind" "${!cal_var}" > "$work/pgbackrest-$kind.timer"
    kv_file "$work/pgbackrest-$kind.service" "/etc/systemd/system/pgbackrest-$kind.service" 644 root:root || true
    kv_file "$work/pgbackrest-$kind.timer" "/etc/systemd/system/pgbackrest-$kind.timer" 644 root:root && {
      kv_run systemctl daemon-reload; kv_run systemctl enable --now "pgbackrest-$kind.timer"; }
  done
fi
# Readback: never listening on a public address.
if ss -Hltn '( sport = :5432 )' | awk '{print $4}' | grep -q "^0\.0\.0\.0:\|^\[::\]:"; then
  echo "FAIL    PostgreSQL listens on a wildcard address" >&2; KV_DRIFT=1
fi
kv_done
