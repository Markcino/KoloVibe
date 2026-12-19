#!/usr/bin/env bash
# Step 40: Swarm on the verified private interface, with autolock, node labels and the encrypted overlays.
# Usage on the FIRST manager:   sudo ./40-swarm.sh --apply --init
#       on the other managers:  sudo ./40-swarm.sh --apply --join   (reads the manager join token from operator input)
#       on any manager:         sudo ./40-swarm.sh --check          (read back labels, networks, autolock)
# The unlock key is shown ONCE by Docker on init: copy it to the offline custody described in the runbook
# (section "Key custody"); it is never written to disk by this script.
. "$(dirname "$0")/lib.sh"
ACTION=""
args=()
for a in "$@"; do case "$a" in --init) ACTION=init ;; --join) ACTION=join ;; *) args+=("$a") ;; esac; done
kv_parse_args "${args[@]}"; kv_require_root; kv_require_os; kv_load_inputs
kv_need NODE_PRIVATE_ADDRESS NODE_LABEL

state="$(docker info --format '{{.Swarm.LocalNodeState}}')"
if [ "$state" != active ]; then
  KV_DRIFT=1; echo "DRIFT   node not in a swarm"
  case "$ACTION" in
    init) kv_run docker swarm init --autolock --advertise-addr "$NODE_PRIVATE_ADDRESS" \
            --listen-addr "$NODE_PRIVATE_ADDRESS:2377" --data-path-addr "$NODE_PRIVATE_ADDRESS" ;;
    join) kv_need SWARM_FIRST_MANAGER_ADDRESS
          if [ "$KV_MODE" = apply ]; then
            read -r -s -p "Manager join token (from 'docker swarm join-token -q manager' on the first manager): " token; echo
            docker swarm join --token "$token" --advertise-addr "$NODE_PRIVATE_ADDRESS" \
              --listen-addr "$NODE_PRIVATE_ADDRESS:2377" --data-path-addr "$NODE_PRIVATE_ADDRESS" \
              "$SWARM_FIRST_MANAGER_ADDRESS:2377"
            unset token
          else echo "would join $SWARM_FIRST_MANAGER_ADDRESS:2377 as a manager"; fi ;;
    *) echo "not in a swarm: pass --init (first manager) or --join" ;;
  esac
  kv_done; exit 0
fi

[ "$(docker info --format '{{.Swarm.ControlAvailable}}')" = true ] || { echo "run on a manager" >&2; exit 2; }
autolock="$(docker swarm unlock-key -q >/dev/null 2>&1 && echo on || echo off)"
[ "$autolock" = on ] || { KV_DRIFT=1; echo "DRIFT   autolock off"; kv_run docker swarm update --autolock=true; }

self="$(docker info --format '{{.Swarm.NodeID}}')"
labels="$(docker node inspect "$self" --format '{{json .Spec.Labels}}')"
case "$labels" in *"\"kolovibe.node\":\"$NODE_LABEL\""*) echo "ok      label kolovibe.node=$NODE_LABEL" ;;
  *) KV_DRIFT=1; echo "DRIFT   label kolovibe.node"; kv_run docker node update --label-add "kolovibe.node=$NODE_LABEL" "$self" ;; esac
if [ "${NODE_INGRESS:-false}" = true ]; then
  case "$labels" in *'"kolovibe.ingress":"true"'*) echo "ok      label kolovibe.ingress" ;;
    *) KV_DRIFT=1; echo "DRIFT   label kolovibe.ingress"; kv_run docker node update --label-add kolovibe.ingress=true "$self" ;; esac
fi

# Encrypted overlays. Only `egress` is not internal; nothing is attachable by standalone containers.
for net in services data messaging r2 egress; do
  name="kolovibe_prod_$net"
  internal="$( [ "$net" = egress ] && echo false || echo true )"
  if docker network inspect "$name" >/dev/null 2>&1; then
    got="$(docker network inspect "$name" --format '{{.Driver}} {{index .Options "encrypted"}} {{.Internal}}')"
    if [ "$got" = "overlay  $internal" ]; then echo "ok      $name ($got)"
    else KV_DRIFT=1; echo "MISMATCH $name is '$got', want 'overlay <encrypted> $internal': recreate under change control" >&2; fi
  else
    KV_DRIFT=1; echo "DRIFT   network $name missing"
    if [ "$internal" = true ]; then kv_run docker network create --driver overlay --opt encrypted --internal "$name"
    else kv_run docker network create --driver overlay --opt encrypted "$name"; fi
  fi
done
# Edge-bridge socket directory: uid 99 (haproxy) writes the sockets, group 33 (www-data, host Nginx) connects.
if [ "${NODE_INGRESS:-false}" = true ] && [ "$(stat -c '%a %u %g' /srv/kolovibe-edge/run 2>/dev/null)" != "750 99 33" ]; then
  KV_DRIFT=1; echo "DRIFT   /srv/kolovibe-edge/run"; kv_run install -d -m 750 -o 99 -g 33 /srv/kolovibe-edge/run
fi
kv_done
