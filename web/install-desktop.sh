#!/usr/bin/env bash
# HDM private desktop session
# Called only by the fixed setup job after explicit selection.
set -euo pipefail
[[ $EUID == 0 && $# == 3 ]] || exit 1
tech=$1
desktop=$2
display=$3
[[ $display =~ ^:(9[0-9]|1[01][0-9])$ ]] || exit 1
control=/var/lib/hdm-desktop-control
stage=preflight
finish() {
  local rc=$?
  if ((rc)); then
    printf '{"state":"failed","stage":"%s"}\n' "$stage" > "$control/result.tmp"
    mv "$control/result.tmp" "$control/result.json"
  fi
}
trap finish EXIT
exec 9>/run/lock/hdm-web-system-actions.lock
flock -n 9 || { stage=locked; exit 1; }
unit=/etc/systemd/system/hdm-desktop.service
launcher=/usr/local/lib/hdm-web/desktop-session.sh
if [[ -e $unit || -L $unit ]]; then
  [[ -f $unit && ! -L $unit && $(stat -c %u "$unit") == 0 ]] && grep -Fxq '# HDM private desktop session' "$unit" || exit 1
fi
packages=(dbus-daemon dbus-x11 xauth x11-utils x11-xserver-utils util-linux fonts-dejavu-core fonts-wqy-zenhei)
packages+=(tigervnc-standalone-server)
case "$tech" in
  xorg) ;;
  wayland) packages+=(xwayland libgl1-mesa-dri) ;;
  *) exit 2 ;;
esac
case "$desktop" in
  xfce)
    packages+=(xfce4-session xfce4-panel xfdesktop4 xfce4-settings thunar xfce4-terminal)
    if [[ $tech == wayland ]]; then packages+=(labwc); else packages+=(xfwm4); fi ;;
  gnome) packages+=(gnome-shell gnome-session-bin gnome-session-common gnome-settings-daemon nautilus gnome-terminal libgl1-mesa-dri) ;;
  mate) [[ $tech == xorg ]] || exit 2; packages+=(mate-session-manager mate-panel mate-settings-daemon mate-terminal marco caja) ;;
  *) exit 2 ;;
esac
stage=packages
export DEBIAN_FRONTEND=noninteractive
for pkg in "${packages[@]}"; do
  if [[ $(dpkg-query -W -f='${Status}' "$pkg" 2>/dev/null || true) != 'install ok installed' ]]; then
    apt-get update
    if [[ $desktop == xfce && $tech == wayland ]]; then
      stage=xfce_wayland
      candidate=$(LC_ALL=C apt-cache policy xfce4-session | awk '/Candidate:/{print $2}')
      dpkg --compare-versions "$candidate" ge 4.20 || exit 1
      stage=packages
    fi
    apt-get install -y --no-remove --no-install-recommends "${packages[@]}"
    break
  fi
done
stage=compatibility
if [[ $desktop == xfce && $tech == wayland ]]; then
  grep -q -- '--wayland' /usr/bin/startxfce4 || exit 1
fi
if [[ $desktop == gnome ]]; then
  flags=$(LC_ALL=C gnome-shell --help-all 2>&1 || true)
  if [[ $tech == wayland ]]; then
    [[ $flags == *--nested* || $flags == *--devkit* ]] || exit 1
  else
    [[ $flags == *--x11* ]] || exit 1
  fi
fi
stage=service
if ! id hdm-desktop >/dev/null 2>&1; then
  useradd --system --gid hdm-desktop --home-dir /var/lib/hdm-desktop --no-create-home --shell /usr/sbin/nologin hdm-desktop
fi
[[ $(id -u hdm-desktop) != 0 && $(id -gn hdm-desktop) == hdm-desktop && $(getent passwd hdm-desktop | cut -d: -f6-7) == /var/lib/hdm-desktop:/usr/sbin/nologin ]] || exit 1
cat > "$unit" <<UNIT
# HDM private desktop session
[Unit]
Description=HDM private desktop
After=local-fs.target
[Service]
User=hdm-desktop
Group=hdm-desktop
Environment=DISPLAY=$display
Environment=HDM_SCREEN=$tech
Environment=HDM_SESSION=$desktop
Environment=HOME=/var/lib/hdm-desktop
StateDirectory=hdm-desktop
StateDirectoryMode=0700
RuntimeDirectory=hdm-desktop
RuntimeDirectoryMode=0750
WorkingDirectory=/var/lib/hdm-desktop
ExecStart=$launcher
Restart=on-failure
RestartSec=3
TimeoutStopSec=12
NoNewPrivileges=yes
ProtectSystem=full
ProtectHome=yes
UMask=0077
UNIT
chmod 0644 "$unit"
systemctl daemon-reload
printf '%s\n' "$display" > "$control/display"
systemctl start hdm-desktop.service
stage=session
for _ in {1..45}; do
  if [[ -f /run/hdm-desktop/ready && -S /run/hdm-desktop/rfb.sock ]]; then
    echo '{"state":"ready"}' > "$control/result.tmp"
    mv "$control/result.tmp" "$control/result.json"
    exit 0
  fi
  sleep 1
done
systemctl stop hdm-desktop.service
exit 1
