#!/usr/bin/env bash
# Step 10: OS hardening (CIS Ubuntu 24.04 Level 1 subset), unattended security upgrades, auditd, time sync.
# Usage: sudo ./10-harden.sh [--check|--apply] [--inputs FILE]. Default --check changes nothing.
. "$(dirname "$0")/lib.sh"
kv_parse_args "$@"; kv_require_root; kv_require_os; kv_load_inputs
kv_need OPERATOR_ACCOUNTS

PACKAGES="unattended-upgrades auditd audispd-plugins apparmor apparmor-utils chrony nftables"
missing=""
for p in $PACKAGES; do dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q "install ok installed" || missing="$missing $p"; done
if [ -n "$missing" ]; then KV_DRIFT=1; echo "DRIFT   packages missing:$missing"; kv_run apt-get install -y --no-install-recommends $missing; fi
# CIS 2.x: remove legacy network clients and services that have no role on these hosts.
for p in telnet rsh-client talk nis ftp; do
  if dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q "install ok installed"; then KV_DRIFT=1; echo "DRIFT   $p installed"; kv_run apt-get purge -y "$p"; fi
done

kv_file "$KV_HERE/files/sshd-kolovibe.conf" /etc/ssh/sshd_config.d/10-kolovibe.conf 600 root:root && {
  kv_run sshd -t; kv_run systemctl reload ssh; }
kv_file "$KV_HERE/files/sysctl-kolovibe.conf" /etc/sysctl.d/60-kolovibe.conf 644 root:root && kv_run sysctl --system
kv_file "$KV_HERE/files/modprobe-kolovibe.conf" /etc/modprobe.d/kolovibe-disable.conf 644 root:root || true
kv_file "$KV_HERE/files/auditd-kolovibe.rules" /etc/audit/rules.d/60-kolovibe.rules 640 root:root && kv_run augenrules --load
kv_file "$KV_HERE/files/unattended-upgrades-kolovibe.conf" /etc/apt/apt.conf.d/52kolovibe-unattended-upgrades 644 root:root || true
kv_file "$KV_HERE/files/20auto-upgrades" /etc/apt/apt.conf.d/20auto-upgrades 644 root:root || true

# Named operator accounts only, in the kolovibe-ops group allowed by sshd. Keys are installed by the operator
# from their own hardware-backed keys; this step never creates a password.
getent group kolovibe-ops >/dev/null || { KV_DRIFT=1; echo "DRIFT   group kolovibe-ops"; kv_run groupadd --system kolovibe-ops; }
for account in ${OPERATOR_ACCOUNTS//,/ }; do
  if ! id "$account" >/dev/null 2>&1; then
    KV_DRIFT=1; echo "DRIFT   operator $account missing"
    kv_run useradd --create-home --shell /bin/bash --groups kolovibe-ops,sudo "$account"
    kv_run passwd --lock "$account"
  fi
done

for unit in auditd apparmor chrony unattended-upgrades; do
  systemctl is-enabled --quiet "$unit" 2>/dev/null || { KV_DRIFT=1; echo "DRIFT   $unit not enabled"; kv_run systemctl enable --now "$unit"; }
done
# CIS 1.6: no core dumps from setuid programs (sysctl above) and none stored by systemd.
mkdir -p /etc/systemd/coredump.conf.d 2>/dev/null || true
if ! grep -qs '^Storage=none' /etc/systemd/coredump.conf.d/kolovibe.conf; then
  KV_DRIFT=1; echo "DRIFT   coredump storage"
  [ "$KV_MODE" = apply ] && printf '[Coredump]\nStorage=none\nProcessSizeMax=0\n' > /etc/systemd/coredump.conf.d/kolovibe.conf
fi
kv_done
