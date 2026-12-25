#!/usr/bin/env bash
# HDM private desktop session
# Called only by the fixed setup job after explicit selection.
set -euo pipefail
[[ $EUID == 0 && $# == 5 ]] || exit 1
access=$1
output=$2
tech=$3
desktop=$4
display=$5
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
ready() {
  echo '{"state":"ready"}' > "$control/result.tmp"
  mv "$control/result.tmp" "$control/result.json"
}
export DEBIAN_FRONTEND=noninteractive
install_missing() {
  local pkg
  local -a missing=()
  for pkg in "$@"; do
    if [[ $(dpkg-query -W -f='${Status}' "$pkg" 2>/dev/null || true) != 'install ok installed' ]]; then
      missing+=("$pkg")
    fi
  done
  if ((${#missing[@]})); then
    apt-get update
    apt-get install -y --no-remove --no-install-recommends "${missing[@]}"
  fi
}
ensure_rustdesk() {
  stage=rustdesk
  if ! command -v rustdesk >/dev/null; then
    (
      cd /opt/hdm/current
      for module in core/common.sh core/environment.sh core/operation.sh core/backup.sh core/packages.sh core/downloader.sh modules/container/container.sh modules/rustdesk/rustdesk.sh; do
        source "./$module"
      done
      hdm_init
      HDM_QUICK_APPROVED=1 hdm_rustdesk_install_online official-latest
    )
  fi
  systemctl enable --now rustdesk.service
  systemctl is-active --quiet rustdesk.service
}
if [[ $access == deploy ]]; then
  read -r manager remote < <(/usr/bin/python3 -I -c 'import json; p=json.load(open("/var/lib/hdm-desktop-control/profile.json")); print(p["manager"].removesuffix("-auto"),p["access"])')
  packages=(xserver-xorg-core xserver-xorg-input-all x11-xserver-utils xauth dbus-x11 fonts-dejavu-core)
  case "$desktop" in
    gnome) packages+=(gnome-session gnome-shell gnome-settings-daemon nautilus gnome-terminal libgl1-mesa-dri) ;;
    xfce)
      if [[ -f /usr/share/xsessions/xfce.desktop ]] && command -v startxfce4 >/dev/null; then
        packages+=(xfce4-session xfce4-panel xfwm4 xfdesktop4 xfce4-settings)
      else
        packages+=(xfce4 xfce4-terminal)
      fi
      ;;
    mate) packages+=(mate-desktop-environment-core mate-terminal) ;;
    kde) packages+=(plasma-desktop plasma-workspace kwin-x11 konsole) ;;
    *) exit 2 ;;
  esac
  case "$manager" in
    lightdm) packages+=(lightdm lightdm-gtk-greeter) ;;
    gdm3) packages+=(gdm3 accountsservice) ;;
    sddm) packages+=(sddm) ;;
    keep|none) ;;
    *) exit 2 ;;
  esac
  case "$output" in
    dummy) [[ -f /usr/lib/xorg/modules/drivers/dummy_drv.so ]] || packages+=(xserver-xorg-video-dummy) ;;
    vkms) [[ -d /sys/module/vkms ]] || packages+=(kmod) ;;
    physical)
      # Existing DRM cards with a bound kernel driver can use Xorg modesetting.
      compgen -G '/sys/class/drm/card[0-9]*/device/driver' >/dev/null || packages+=(xserver-xorg-video-all)
      ;;
    keep) ;;
    *) exit 2 ;;
  esac
  case "$remote" in
    web|web-rustdesk) packages+=(tigervnc-scraping-server) ;;
    rustdesk) ;;
    *) exit 2 ;;
  esac
  stage=packages
  install_missing "${packages[@]}"
  if [[ $remote != web ]]; then ensure_rustdesk; fi
  stage=deployment
  if ! reason=$(/usr/local/lib/hdm-web/hdm_host_plan.py prepare); then
    case "$reason" in account|manager|desktop|pam|custom|dummy|physical|vkms) stage=$reason ;; esac
    exit 1
  fi
  echo '{"state":"deployed"}' > "$control/result.tmp"
  mv "$control/result.tmp" "$control/result.json"
  exit 0
fi
if [[ $access == rustdesk ]]; then
  ensure_rustdesk
  ready
  exit 0
fi
if [[ $access == web-rustdesk || ( $access == web && $display == - ) ]]; then
  if [[ $access == web-rustdesk ]]; then ensure_rustdesk; fi
  stage=packages
  if [[ ! -x /usr/bin/X0tigervnc || ! -x /usr/bin/xrandr ]]; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update
    apt-get install -y --no-remove --no-install-recommends tigervnc-scraping-server x11-xserver-utils
  fi
  [[ -x /usr/bin/X0tigervnc ]] || exit 1
  stage=service
  systemd-run --quiet --collect --unit=hdm-system-share.service --description="HDM shared system desktop" \
    --property=RuntimeDirectory=hdm-system-share --property=RuntimeDirectoryMode=0751 \
    --property=TimeoutStopSec=15s -- /usr/local/lib/hdm-web/hdm_system_session.py
  for _ in {1..35}; do
    if [[ -f /run/hdm-system-share/ready ]]; then ready; exit 0; fi
    if ! systemctl is-active --quiet hdm-system-share.service; then
      if grep -q '"failed"' "$control/result.json"; then trap - EXIT; fi
      exit 1
    fi
    sleep 1
  done
  systemctl stop hdm-system-share.service || true
  exit 1
fi
if [[ $access == rdp ]]; then
  stage=rdp
  install_missing xrdp xorgxrdp
  [[ -x /usr/sbin/xrdp ]] || exit 1
  systemctl start xrdp.service
  systemctl is-active --quiet xrdp.service || exit 1
  ready
  exit 0
fi
[[ $access == web && $display =~ ^:(9[0-9]|1[01][0-9])$ ]] || exit 1
unit=/etc/systemd/system/hdm-desktop.service
launcher=/usr/local/lib/hdm-web/desktop-session.sh
if [[ -e $unit || -L $unit ]]; then
  [[ -f $unit && ! -L $unit && $(stat -c %u "$unit") == 0 ]] && grep -Fxq '# HDM private desktop session' "$unit" || exit 1
fi
packages=(dbus-daemon dbus-x11 xauth x11-utils x11-xserver-utils util-linux fonts-dejavu-core fonts-wqy-zenhei)
case "$output" in
  tigervnc) packages+=(tigervnc-standalone-server) ;;
  xvfb) packages+=(xvfb tigervnc-scraping-server) ;;
  *) exit 2 ;;
esac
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
  kde) [[ $tech == xorg ]] || exit 2; packages+=(plasma-workspace plasma-desktop kwin-x11 konsole dolphin) ;;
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
if [[ $desktop == kde ]]; then command -v startplasma-x11 >/dev/null || exit 1; fi
if [[ $output == xvfb ]]; then command -v X0tigervnc >/dev/null || exit 1; fi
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
Environment=HDM_OUTPUT=$output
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
