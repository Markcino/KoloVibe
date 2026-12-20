#!/usr/bin/env bash
# Shared helpers for the idempotent host provisioning steps. PREPARED, NOT PROVEN on any real host.
#
# Every step script defaults to --check: it reads the host back and reports drift, changing nothing.
# Only --apply changes the host, and only to converge on the files in this directory. Running twice is a no-op.
# Inputs come from the rendered owner-inputs file (default /etc/kolovibe/owner-inputs.env, root 0600).
set -euo pipefail

KV_MODE=check
KV_INPUTS=/etc/kolovibe/owner-inputs.env
KV_HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KV_DRIFT=0

kv_parse_args() {
  while [ $# -gt 0 ]; do
    case "$1" in
      --check) KV_MODE=check ;;
      --apply) KV_MODE=apply ;;
      --inputs) KV_INPUTS="$2"; shift ;;
      *) echo "usage: $0 [--check|--apply] [--inputs FILE]" >&2; exit 2 ;;
    esac
    shift
  done
}

kv_require_root() {
  if [ "$(id -u)" -ne 0 ]; then echo "run as root (sudo)" >&2; exit 2; fi
}

kv_require_os() {
  # Delegated technical baseline: Ubuntu 24.04 LTS (offered on the OVHcloud VPS range). Anything else stops here.
  . /etc/os-release
  if [ "${ID:-}" != "ubuntu" ] || [ "${VERSION_ID:-}" != "24.04" ]; then
    echo "unsupported OS ${ID:-?} ${VERSION_ID:-?}: these steps are written for Ubuntu 24.04 LTS" >&2; exit 2
  fi
}

kv_load_inputs() {
  if [ ! -f "$KV_INPUTS" ]; then echo "missing owner inputs file $KV_INPUTS" >&2; exit 2; fi
  if [ "$(stat -c '%u %a' "$KV_INPUTS")" != "0 600" ]; then echo "$KV_INPUTS must be root-owned, mode 0600" >&2; exit 2; fi
  if grep -q '<OWNER_VALUE>' "$KV_INPUTS"; then echo "$KV_INPUTS still contains <OWNER_VALUE> placeholders" >&2; exit 2; fi
  set -a; . "$KV_INPUTS"; set +a
}

kv_need() {
  local name
  for name in "$@"; do
    if [ -z "${!name:-}" ]; then echo "owner input $name is not set" >&2; exit 2; fi
  done
}

# kv_file SRC DEST MODE OWNER: install SRC at DEST if its content, mode or owner differ. Echoes whether it changed.
kv_file() {
  local src="$1" dest="$2" mode="$3" owner="$4"
  if [ -f "$dest" ] && cmp -s "$src" "$dest" && [ "$(stat -c '%a %U:%G' "$dest")" = "$mode $owner" ]; then
    echo "ok      $dest"; return 1
  fi
  KV_DRIFT=1
  if [ "$KV_MODE" = apply ]; then
    install -D -m "$mode" -o "${owner%%:*}" -g "${owner##*:}" "$src" "$dest"
    echo "changed $dest"
  else
    echo "DRIFT   $dest"
  fi
  return 0
}

# kv_render TEMPLATE OUT: substitute ${UPPER_CASE} owner inputs only; fail if one is unset.
kv_render() {
  python3 "$KV_HERE/../../../scripts/ops/render_production_templates.py" --inputs "$KV_INPUTS" --template "$1" --output "$2"
}

kv_run() {
  # Run a command in apply mode; print it in check mode.
  if [ "$KV_MODE" = apply ]; then "$@"; else echo "would run: $*"; fi
}

kv_done() {
  if [ "$KV_MODE" = check ] && [ "$KV_DRIFT" -ne 0 ]; then echo "drift found (re-run with --apply after review)"; exit 3; fi
  echo "step converged"
}
