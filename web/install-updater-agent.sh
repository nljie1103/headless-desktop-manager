#!/usr/bin/env bash
set -euo pipefail

usage() {
  echo "Usage: sudo bash web/install-updater-agent.sh SERVICE_ACCOUNT"
  echo "Installs the fixed-operation root helper and grants only update/status access."
}

[[ $EUID -eq 0 ]] || { echo "Run as root." >&2; exit 1; }
[[ $# -eq 1 ]] || { usage >&2; exit 2; }
account=$1
[[ $account =~ ^[a-z_][a-z0-9_-]{0,31}\$?$ ]] || { echo "Invalid service account name." >&2; exit 2; }
getent passwd "$account" >/dev/null || { echo "Service account does not exist: $account" >&2; exit 1; }
[[ -f web/backend/privileged/hdm-web-updater ]] || { echo "Run this script from the HDM source root." >&2; exit 1; }

install -d -o root -g root -m 0755 /usr/local/sbin
install -o root -g root -m 0755 web/backend/privileged/hdm-web-updater /usr/local/sbin/hdm-web-updater

tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
cat >"$tmp" <<EOF
# HDM Web Console: exact fixed-operation permissions only.
$account ALL=(root) NOPASSWD: /usr/local/sbin/hdm-web-updater status, /usr/local/sbin/hdm-web-updater versions, /usr/local/sbin/hdm-web-updater install-release, /usr/local/sbin/hdm-web-updater rollback-previous
EOF
chmod 0440 "$tmp"
visudo -cf "$tmp"
install -o root -g root -m 0440 "$tmp" /etc/sudoers.d/hdm-web-updater
visudo -cf /etc/sudoers.d/hdm-web-updater
printf 'Installed restricted HDM Web updater permissions for %s.\n' "$account"
printf 'Verify as the service account: sudo -n /usr/local/sbin/hdm-web-updater status\n'
