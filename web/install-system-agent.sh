#!/usr/bin/env bash
set -euo pipefail

[[ $EUID -eq 0 ]] || { echo "Run as root." >&2; exit 1; }
ROOT=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
cd "$ROOT"
[[ $# -eq 1 ]] || { echo "Usage: sudo bash web/install-system-agent.sh SERVICE_ACCOUNT" >&2; exit 2; }
account=$1
[[ $account == hdm-web ]] || { echo "This fixed helper is reserved for the hdm-web service account." >&2; exit 2; }
getent passwd "$account" >/dev/null || { echo "Service account does not exist: $account" >&2; exit 1; }
getent group "$account" >/dev/null || { echo "Service group does not exist: $account" >&2; exit 1; }
[[ -f web/backend/privileged/hdm-web-system ]] || { echo "Run this script from the HDM source root." >&2; exit 1; }

for parent_dir in /var/lib "/var/lib/$account" /var/log; do
  if [[ -L $parent_dir || ( -e $parent_dir && ! -d $parent_dir ) ]]; then
    echo "Refusing unsafe task directory parent: $parent_dir" >&2
    exit 1
  fi
done

for managed_dir in "/var/lib/$account/system-actions" /var/log/hdm-web; do
  if [[ -L $managed_dir || ( -e $managed_dir && ! -d $managed_dir ) ]]; then
    echo "Refusing unsafe task directory: $managed_dir" >&2
    exit 1
  fi
  if [[ -d $managed_dir && $(stat -c '%u' "$managed_dir") != 0 ]]; then
    echo "Existing task directory is not root-owned: $managed_dir" >&2
    exit 1
  fi
done

install -d -o root -g root -m 0755 /usr/local/sbin
if [[ -e /usr/local/sbin/hdm-web-system || -L /usr/local/sbin/hdm-web-system ]]; then
  [[ -f /usr/local/sbin/hdm-web-system && ! -L /usr/local/sbin/hdm-web-system ]] || {
    echo "Refusing to replace a non-regular system helper." >&2; exit 1;
  }
  [[ $(stat -c '%u:%a' /usr/local/sbin/hdm-web-system) == '0:755' ]] || {
    echo "Existing system helper ownership or mode is unsafe." >&2; exit 1;
  }
  grep -Fq 'Fixed-operation root helper for HDM Web software package tasks.' /usr/local/sbin/hdm-web-system || {
    echo "Existing system helper is not the HDM-managed helper." >&2; exit 1;
  }
fi

tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
cat >"$tmp" <<EOF
# HDM Web Console: fixed package-management actions only.
$account ALL=(root) NOPASSWD: /usr/local/sbin/hdm-web-system
EOF
chmod 0440 "$tmp"
visudo -cf "$tmp"
if [[ -e /etc/sudoers.d/hdm-web-system || -L /etc/sudoers.d/hdm-web-system ]]; then
  [[ -f /etc/sudoers.d/hdm-web-system && ! -L /etc/sudoers.d/hdm-web-system ]] || {
    echo "Refusing to replace a non-regular HDM system sudoers file." >&2; exit 1;
  }
  [[ $(stat -c '%u:%a' /etc/sudoers.d/hdm-web-system) == '0:440' ]] || {
    echo "Existing system sudoers ownership or mode is unsafe." >&2; exit 1;
  }
  [[ $(cat /etc/sudoers.d/hdm-web-system) == "$(cat "$tmp")" ]] || {
    echo "Existing system sudoers entry differs from the HDM fixed-operation policy." >&2; exit 1;
  }
  visudo -cf /etc/sudoers.d/hdm-web-system
fi
visudo -c >/dev/null
# Install the controller only. Neither packages nor a desktop session are selected here.
if ! getent group hdm-desktop >/dev/null; then
  groupadd --system hdm-desktop
fi
case "$(getent group hdm-desktop | cut -d: -f4)" in
  ''|'hdm-web') ;;
  *) echo "hdm-desktop 组已被其他用户占用。" >&2; exit 1 ;;
esac
if getent passwd | awk -F: -v gid="$(getent group hdm-desktop | cut -d: -f3)" '$4==gid && $1!="hdm-desktop" {found=1} END {exit !found}'; then
  echo "hdm-desktop 组不是独立服务组。" >&2; exit 1
fi
usermod -a -G hdm-desktop hdm-web
install -d -o root -g root -m 0755 /var/lib/hdm-desktop-control /usr/local/lib/hdm-web
install -o root -g root -m 0755 web/desktop-session.sh web/install-desktop.sh /usr/local/lib/hdm-web/
install -o root -g root -m 0644 web/backend/privileged/hdm-dummy.conf /usr/local/lib/hdm-web/
install -o root -g root -m 0755 web/backend/privileged/hdm_console_ops.py web/console-rustdesk.sh /usr/local/lib/hdm-web/
install -o root -g root -m 0755 web/backend/privileged/hdm_host_plan.py web/backend/privileged/hdm_system_session.py /usr/local/lib/hdm-web/
install -o root -g root -m 0644 web/backend/hdm_web/hdm_desktop_policy.py /usr/local/sbin/
install -o root -g root -m 0644 web/backend/privileged/hdm_desktop_control.py /usr/local/sbin/
install -o root -g root -m 0644 web/backend/privileged/hdm_task_io.py /usr/local/sbin/hdm_task_io.py
install -o root -g root -m 0755 web/backend/privileged/hdm-web-system /usr/local/sbin/hdm-web-system
install -o root -g root -m 0440 "$tmp" /etc/sudoers.d/hdm-web-system
for managed_file in "/var/lib/$account/system-actions/software-task.json" /var/log/hdm-web/software-task.log; do
  if [[ -L $managed_file || ( -e $managed_file && ! -f $managed_file ) ]]; then
    echo "Refusing unsafe task state/log file: $managed_file" >&2
    exit 1
  fi
  if [[ -f $managed_file ]]; then
    [[ $(stat -c '%u' "$managed_file") == 0 ]] || {
      echo "Existing task state/log file is not root-owned: $managed_file" >&2
      exit 1
    }
    chown root:"$account" "$managed_file"
    chmod 0640 "$managed_file"
  fi
done
install -d -o root -g "$account" -m 0750 "/var/lib/$account/system-actions" /var/log/hdm-web
visudo -cf /etc/sudoers.d/hdm-web-system
visudo -c >/dev/null
printf 'Installed constrained HDM Web software actions for %s.\n' "$account"
printf 'Allowed operations: plan-install, plan-remove, start-install, start-remove and status.\n'
