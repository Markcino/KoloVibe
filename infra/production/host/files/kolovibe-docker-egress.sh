#!/usr/bin/env bash
# Container egress allowlist in Docker's DOCKER-USER chain (Docker evaluates it before its own forwarding rules).
# Only tasks attached to the non-internal kolovibe_prod_egress overlay (db-relay, r2-proxy, Identity) have a route out
# at all; every other task is on internal overlays only. This narrows what those few tasks may reach.
# Inputs: /etc/kolovibe/owner-inputs.env. PREPARED, NOT PROVEN.
set -euo pipefail
set -a; . /etc/kolovibe/owner-inputs.env; set +a
: "${PG_PRIMARY_PRIVATE_ADDRESS:?}" "${PG_STANDBY_PRIVATE_ADDRESS:?}" "${PROD_SMTP_PORT:?}"
chain=DOCKER-USER
iptables -N "$chain" 2>/dev/null || true
iptables -F "$chain"
iptables -A "$chain" -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
# Traffic that stays inside Docker networks on this host is not egress.
iptables -A "$chain" -o docker_gwbridge -j RETURN
for db in "$PG_PRIMARY_PRIVATE_ADDRESS" "$PG_STANDBY_PRIVATE_ADDRESS"; do
  iptables -A "$chain" -i docker_gwbridge -p tcp -d "$db" --dport 5432 -j RETURN
done
# HTTPS (R2 through the proxy, push notifications from Identity) and transactional mail submission from Identity.
iptables -A "$chain" -i docker_gwbridge -p tcp --dport 443 -j RETURN
iptables -A "$chain" -i docker_gwbridge -p tcp --dport "$PROD_SMTP_PORT" -j RETURN
iptables -A "$chain" -i docker_gwbridge -j LOG --log-prefix "kolovibe-egress-drop " -m limit --limit 5/min
iptables -A "$chain" -i docker_gwbridge -j DROP
iptables -A "$chain" -j RETURN
