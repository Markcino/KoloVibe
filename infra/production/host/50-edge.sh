#!/usr/bin/env bash
# Step 50 (ingress managers only, NODE_INGRESS=true): host Nginx on loopback and the cloudflared connector.
# Usage: sudo ./50-edge.sh [--check|--apply] [--inputs FILE].
# The tunnel credentials JSON is placed by the operator (owner's Cloudflare account) at
# /etc/cloudflared/<CLOUDFLARE_TUNNEL_ID>.json, mode 0400 cloudflared; this step only checks it exists and is private.
. "$(dirname "$0")/lib.sh"
kv_parse_args "$@"; kv_require_root; kv_require_os; kv_load_inputs
kv_need NODE_INGRESS NGINX_VERSION CLOUDFLARED_VERSION CLOUDFLARE_TUNNEL_ID PROD_API_HOSTNAME PROD_CONSOLE_HOSTNAME
[ "$NODE_INGRESS" = true ] || { echo "not an ingress node: nothing to do"; exit 0; }
PRODUCTION_ROOT="$KV_HERE/.."

for pkg in "nginx=$NGINX_VERSION" "cloudflared=$CLOUDFLARED_VERSION"; do
  name="${pkg%%=*}"; version="${pkg##*=}"
  if [ "$(dpkg-query -W -f='${Version}' "$name" 2>/dev/null || true)" != "$version" ]; then
    KV_DRIFT=1; echo "DRIFT   $name not at pinned $version"
    # cloudflared comes from Cloudflare's signed apt repository (pkg.cloudflare.com); add it under change control.
    kv_run apt-get install -y --no-install-recommends "$pkg"; kv_run apt-mark hold "$name"
  fi
done
id cloudflared >/dev/null 2>&1 || { KV_DRIFT=1; echo "DRIFT   cloudflared user"; kv_run useradd --system --no-create-home --shell /usr/sbin/nologin cloudflared; }

work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
kv_render "$PRODUCTION_ROOT/nginx/kolovibe-production.conf.template" "$work/kolovibe.conf"
kv_render "$PRODUCTION_ROOT/cloudflared/config.yml.template" "$work/config.yml"
# The internal CA (public certificate only) lets Nginx verify the Gateway and console certificates.
[ -s /etc/nginx/kolovibe/internal-ca.crt ] || { KV_DRIFT=1; echo "DRIFT   /etc/nginx/kolovibe/internal-ca.crt missing (operator installs the CA certificate)"; }
if [ -e /etc/nginx/sites-enabled/default ]; then KV_DRIFT=1; echo "DRIFT   default Nginx site enabled"; kv_run rm -f /etc/nginx/sites-enabled/default; fi
if kv_file "$work/kolovibe.conf" /etc/nginx/conf.d/kolovibe.conf 644 root:root; then
  kv_run nginx -t
  kv_run systemctl reload nginx
fi
creds="/etc/cloudflared/$CLOUDFLARE_TUNNEL_ID.json"
if [ "$(stat -c '%a %U' "$creds" 2>/dev/null)" != "400 cloudflared" ]; then KV_DRIFT=1; echo "DRIFT   $creds missing or not 0400 cloudflared"; fi
kv_file "$work/config.yml" /etc/cloudflared/config.yml 640 root:cloudflared || true
kv_file "$KV_HERE/files/cloudflared.service" /etc/systemd/system/cloudflared.service 644 root:root && kv_run systemctl daemon-reload
systemctl is-enabled --quiet cloudflared 2>/dev/null || { KV_DRIFT=1; echo "DRIFT   cloudflared not enabled"; kv_run systemctl enable --now cloudflared; }
# Readback: Nginx listens on loopback only; nothing listens publicly on 80/443.
if ss -Hltn '( sport = :80 or sport = :443 )' | awk '{print $4}' | grep -vqE '^(127\.0\.0\.1|\[::1\]):'; then
  echo "FAIL    a non-loopback listener exists on 80/443" >&2; KV_DRIFT=1
fi
kv_done
