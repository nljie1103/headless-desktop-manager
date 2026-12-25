#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/.."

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
if [[ -e /usr/local/sbin/hdm-web-updater || -L /usr/local/sbin/hdm-web-updater ]]; then
  [[ -f /usr/local/sbin/hdm-web-updater && ! -L /usr/local/sbin/hdm-web-updater ]] || {
    echo "Refusing to replace a non-regular updater helper." >&2
    exit 1
  }
  [[ $(stat -c '%u:%a' /usr/local/sbin/hdm-web-updater) == '0:755' ]] || {
    echo "Existing updater helper ownership or mode is unsafe." >&2
    exit 1
  }
  grep -Fq 'Narrow root helper for HDM Web Console release updates' /usr/local/sbin/hdm-web-updater || {
    echo "Existing updater helper is not the HDM-managed helper." >&2
    exit 1
  }
fi

tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
cat >"$tmp" <<EOF
# HDM Web Console: exact fixed-operation permissions only.
$account ALL=(root) NOPASSWD: /usr/local/sbin/hdm-web-updater status, /usr/local/sbin/hdm-web-updater versions, /usr/local/sbin/hdm-web-updater install-release, /usr/local/sbin/hdm-web-updater rollback-previous
EOF
chmod 0440 "$tmp"
visudo -cf "$tmp"
if [[ -e /etc/sudoers.d/hdm-web-updater || -L /etc/sudoers.d/hdm-web-updater ]]; then
  [[ -f /etc/sudoers.d/hdm-web-updater && ! -L /etc/sudoers.d/hdm-web-updater ]] || {
    echo "Refusing to replace a non-regular HDM sudoers file." >&2
    exit 1
  }
  [[ $(stat -c '%u:%a' /etc/sudoers.d/hdm-web-updater) == '0:440' ]] || {
    echo "Existing HDM sudoers ownership or mode is unsafe." >&2
    exit 1
  }
  [[ $(cat /etc/sudoers.d/hdm-web-updater) == "$(cat "$tmp")" ]] || {
    echo "Existing HDM sudoers entry differs from the managed fixed-operation policy." >&2
    exit 1
  }
  visudo -cf /etc/sudoers.d/hdm-web-updater
fi
visudo -c >/dev/null
install -o root -g root -m 0644 web/verify_console.py /usr/local/sbin/hdm_verify_console.py
install -o root -g root -m 0644 web/backend/privileged/hdm_task_io.py /usr/local/sbin/hdm_task_io.py
install -o root -g root -m 0755 web/backend/privileged/hdm-web-updater /usr/local/sbin/hdm-web-updater
install -o root -g root -m 0440 "$tmp" /etc/sudoers.d/hdm-web-updater
visudo -cf /etc/sudoers.d/hdm-web-updater
visudo -c >/dev/null
printf 'Installed restricted HDM Web updater permissions for %s.\n' "$account"
printf 'Verify as the service account: sudo -n /usr/local/sbin/hdm-web-updater status\n'
