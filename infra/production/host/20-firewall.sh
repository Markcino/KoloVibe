#!/usr/bin/env bash
# Step 20: host firewall as code (nftables, own table only) and the container egress allowlist (DOCKER-USER).
# Usage: sudo ./20-firewall.sh [--check|--apply] [--inputs FILE]. --check renders and diffs, changing nothing.
# Lock-out guard: --apply refuses unless the current SSH client address is inside ADMIN_SSH_SOURCE_CIDRS.
. "$(dirname "$0")/lib.sh"
kv_parse_args "$@"; kv_require_root; kv_require_os; kv_load_inputs
kv_need SWARM_PEER_PRIVATE_ADDRESSES ADMIN_SSH_SOURCE_CIDRS PRIVATE_INTERFACE

work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
kv_render "$KV_HERE/files/nftables-kolovibe.conf.template" "$work/kolovibe.nft"
nft -c -f "$work/kolovibe.nft"   # syntax and semantic check without loading

if [ "$KV_MODE" = apply ] && [ -n "${SSH_CLIENT:-}" ]; then
  client="${SSH_CLIENT%% *}"
  python3 - "$client" "$ADMIN_SSH_SOURCE_CIDRS" <<'PY' || { echo "refusing: your SSH source is not in ADMIN_SSH_SOURCE_CIDRS" >&2; exit 2; }
import ipaddress, sys
client = ipaddress.ip_address(sys.argv[1])
sys.exit(0 if any(client in ipaddress.ip_network(c.strip(), strict=False) for c in sys.argv[2].split(",")) else 1)
PY
fi

if kv_file "$work/kolovibe.nft" /etc/nftables.d/kolovibe.nft 600 root:root; then
  kv_run nft -f /etc/nftables.d/kolovibe.nft
fi
# Load it at boot after the distribution's own nftables.conf (which must not `flush ruleset` after Docker starts).
if ! grep -qs 'include "/etc/nftables.d/\*.nft"' /etc/nftables.conf; then
  KV_DRIFT=1; echo "DRIFT   /etc/nftables.conf does not include /etc/nftables.d"
  if [ "$KV_MODE" = apply ]; then
    printf '#!/usr/sbin/nft -f\n# Managed by KoloVibe 20-firewall.sh. Never flush the ruleset here: Docker owns its own tables.\ninclude "/etc/nftables.d/*.nft"\n' > /etc/nftables.conf
  fi
fi
systemctl is-enabled --quiet nftables || { KV_DRIFT=1; echo "DRIFT   nftables not enabled"; kv_run systemctl enable nftables; }
# ufw would manage the same hooks; only one firewall manager is allowed.
if systemctl is-active --quiet ufw 2>/dev/null; then KV_DRIFT=1; echo "DRIFT   ufw active"; kv_run systemctl disable --now ufw; fi

kv_file "$KV_HERE/files/kolovibe-docker-egress.sh" /usr/local/sbin/kolovibe-docker-egress.sh 755 root:root || true
kv_file "$KV_HERE/files/kolovibe-docker-egress.service" /etc/systemd/system/kolovibe-docker-egress.service 644 root:root && \
  kv_run systemctl daemon-reload
systemctl is-enabled --quiet kolovibe-docker-egress 2>/dev/null || { KV_DRIFT=1; echo "DRIFT   egress unit not enabled"; kv_run systemctl enable kolovibe-docker-egress; }
kv_done
