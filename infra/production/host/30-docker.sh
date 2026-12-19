#!/usr/bin/env bash
# Step 30: Docker Engine from Docker's signed apt repository at the owner-pinned version, and daemon hardening
# (CIS Docker Benchmark section 2). Usage: sudo ./30-docker.sh [--check|--apply] [--inputs FILE].
#
# Notes on CIS Docker 2.x choices:
#   2.15 live-restore stays false: it is not supported in Swarm mode.
#   2.9  userns-remap is not enabled: Swarm services cannot opt out per service and the broker/edge images need their
#        own reviewed uids; every KoloVibe container already runs as a fixed non-root uid with cap_drop ALL.
#   2.x  no-new-privileges is enforced daemon-wide, because `docker stack deploy` ignores per-service security_opt.
#   2.18 the Docker API is never bound to TCP; /var/run/docker.sock stays root:docker 0660 with no members but root.
. "$(dirname "$0")/lib.sh"
kv_parse_args "$@"; kv_require_root; kv_require_os; kv_load_inputs
kv_need DOCKER_VERSION DOCKER_LOG_MAX_SIZE DOCKER_LOG_MAX_FILES DOCKER_NOFILE_SOFT DOCKER_NOFILE_HARD DOCKER_LOCAL_ADDRESS_POOL

keyring=/etc/apt/keyrings/docker.asc
if [ ! -s "$keyring" ]; then
  KV_DRIFT=1; echo "DRIFT   Docker apt key missing"
  # The fingerprint is checked before the key is trusted (owner input DOCKER_APT_KEY_FINGERPRINT, from docs.docker.com).
  kv_need DOCKER_APT_KEY_FINGERPRINT
  if [ "$KV_MODE" = apply ]; then
    tmp="$(mktemp)"; curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o "$tmp"
    fp="$(gpg --show-keys --with-colons "$tmp" | awk -F: '/^fpr/ {print $10; exit}')"
    [ "$fp" = "$DOCKER_APT_KEY_FINGERPRINT" ] || { echo "Docker key fingerprint mismatch" >&2; exit 1; }
    install -D -m 644 "$tmp" "$keyring"; rm -f "$tmp"
  fi
fi
list=/etc/apt/sources.list.d/docker.list
want="deb [arch=$(dpkg --print-architecture) signed-by=$keyring] https://download.docker.com/linux/ubuntu noble stable"
if [ "$(cat "$list" 2>/dev/null)" != "$want" ]; then KV_DRIFT=1; echo "DRIFT   $list"; [ "$KV_MODE" = apply ] && echo "$want" > "$list"; fi

installed="$(dpkg-query -W -f='${Version}' docker-ce 2>/dev/null || true)"
if [ "$installed" != "$DOCKER_VERSION" ]; then
  KV_DRIFT=1; echo "DRIFT   docker-ce '$installed' != pinned '$DOCKER_VERSION'"
  kv_run apt-get update
  kv_run apt-get install -y --no-install-recommends "docker-ce=$DOCKER_VERSION" "docker-ce-cli=$DOCKER_VERSION" containerd.io
  kv_run apt-mark hold docker-ce docker-ce-cli containerd.io
fi

work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
kv_render "$KV_HERE/files/daemon.json.template" "$work/daemon.json"
python3 -m json.tool "$work/daemon.json" >/dev/null
kv_file "$work/daemon.json" /etc/docker/daemon.json 644 root:root && kv_run systemctl restart docker

# CIS Docker 3.x: ownership and modes of the runtime's own files.
for path in /etc/docker:755 /etc/docker/daemon.json:644; do
  p="${path%%:*}"; m="${path##*:}"
  [ -e "$p" ] && [ "$(stat -c '%a %U' "$p")" != "$m root" ] && { KV_DRIFT=1; echo "DRIFT   $p mode"; kv_run chmod "$m" "$p"; kv_run chown root:root "$p"; }
done
members="$(getent group docker | cut -d: -f4)"
[ -z "$members" ] || { KV_DRIFT=1; echo "DRIFT   docker group has members ($members): operators use sudo"; }
kv_done
