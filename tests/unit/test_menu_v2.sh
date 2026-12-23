#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "$0")/../.." && pwd)
TMP=$(mktemp -d /tmp/hdm-v2-menu-test.XXXXXX)
trap 'rm -rf -- "$TMP"' EXIT
export HDM_TEST_MODE=1
export HDM_UNINSTALL_TEST_BASE="$TMP/installed/hdm"
export HDM_UNINSTALL_TEST_COMMAND="$TMP/bin/hdm"
mkdir -p "$HDM_UNINSTALL_TEST_BASE/releases/v4.2.0" "$TMP/bin"
echo '4.2.0' > "$HDM_UNINSTALL_TEST_BASE/releases/v4.2.0/VERSION"
printf '#!/usr/bin/env bash\n' > "$HDM_UNINSTALL_TEST_BASE/releases/v4.2.0/hdm.sh"
ln -s "$HDM_UNINSTALL_TEST_BASE/releases/v4.2.0" "$HDM_UNINSTALL_TEST_BASE/current"
ln -s "$HDM_UNINSTALL_TEST_BASE/current/hdm.sh" "$HDM_UNINSTALL_TEST_COMMAND"
source "$ROOT/core/common.sh"
source "$ROOT/ui/actions_v2.sh"
# Safe stub permits test mode only; test creates all files under mktemp.
hdm_root() { return 0; }
hdm_guard_platform() { return 0; }
hdm_warn() { printf '%s\n' "$*"; }
preview=$(hdm_v2_uninstall_preview)
[[ $preview == *'保留'* && $preview == *'4.2.0'* ]]
status=0
hdm_v2_uninstall >/dev/null <<< $'1\nn' || status=$?
[[ $status == 0 && -L $HDM_UNINSTALL_TEST_COMMAND && -L $HDM_UNINSTALL_TEST_BASE/current ]]
hdm_v2_uninstall > "$TMP/removed.log" <<< $'1\ny'
[[ ! -e $HDM_UNINSTALL_TEST_COMMAND && ! -L $HDM_UNINSTALL_TEST_BASE/current ]]
[[ ! -e $HDM_UNINSTALL_TEST_BASE/releases/v4.2.0 ]]
[[ ${HDM_UNINSTALLED:-0} == 1 ]]
# A different user's command or symlink must not be removed.
mkdir -p "$HDM_UNINSTALL_TEST_BASE/releases/v4.2.0"
echo '4.2.0' > "$HDM_UNINSTALL_TEST_BASE/releases/v4.2.0/VERSION"
printf '#!/usr/bin/env bash\n' > "$HDM_UNINSTALL_TEST_BASE/releases/v4.2.0/hdm.sh"
ln -s "$HDM_UNINSTALL_TEST_BASE/releases/v4.2.0" "$HDM_UNINSTALL_TEST_BASE/current"
echo other > "$TMP/other"
ln -s "$TMP/other" "$HDM_UNINSTALL_TEST_COMMAND"
status=0
hdm_v2_uninstall >/dev/null || status=$?
[[ $status == 2 && -L $HDM_UNINSTALL_TEST_COMMAND && -L $HDM_UNINSTALL_TEST_BASE/current ]]
# Optional configuration deletion removes only /etc/hdm, not persistent state.
export HDM_UNINSTALL_TEST_BASE="$TMP/installed/config-case"
export HDM_UNINSTALL_TEST_COMMAND="$TMP/bin/hdm-config"
export HDM_UNINSTALL_TEST_CONFIG="$TMP/etc-hdm"
mkdir -p "$HDM_UNINSTALL_TEST_BASE/releases/v4.3.0" "$HDM_UNINSTALL_TEST_CONFIG"
echo '4.3.0' > "$HDM_UNINSTALL_TEST_BASE/releases/v4.3.0/VERSION"
printf '#!/usr/bin/env bash\n' > "$HDM_UNINSTALL_TEST_BASE/releases/v4.3.0/hdm.sh"
echo auth > "$HDM_UNINSTALL_TEST_CONFIG/web-auth.json"
ln -s "$HDM_UNINSTALL_TEST_BASE/releases/v4.3.0" "$HDM_UNINSTALL_TEST_BASE/current"
ln -s "$HDM_UNINSTALL_TEST_BASE/current/hdm.sh" "$HDM_UNINSTALL_TEST_COMMAND"
hdm_v2_uninstall <<< $'2\ny' > "$TMP/config-removed.log"
[[ ! -e $HDM_UNINSTALL_TEST_CONFIG && ! -e $HDM_UNINSTALL_TEST_BASE/releases ]]
[[ ${HDM_UNINSTALLED:-0} == 1 ]]

# Desktop cleanup is limited to named desktop packages and blocks APT cascades.
cat > "$TMP/bin/apt-get" <<'MOCK'
#!/usr/bin/env bash
if [[ $1 == -s ]]; then
  if [[ $APT_UNINSTALL_UNSAFE == 1 ]]; then
    printf 'Remv openssh-server [1.0]\n'
  else
    printf 'Remv xfce4-session [4.18]\nRemv gdm3 [45]\n'
  fi
else
  printf '%s\n' "$*" >> "$APT_UNINSTALL_CALLS"
fi
MOCK
chmod +x "$TMP/bin/apt-get"
export PATH="$TMP/bin:$PATH" APT_UNINSTALL_CALLS="$TMP/apt-calls.log" APT_UNINSTALL_UNSAFE=0
hdm_installed() { [[ $1 == xfce4-session || $1 == gdm3 ]]; }
hdm_type() { echo apt; }
hdm_has() { command -v "$1" >/dev/null 2>&1; }
hdm_v2_desktop_cleanup_plan
set -- "${HDM_UNINSTALL_DESKTOP_PACKAGES[@]}"
[[ $# == 2 ]]
hdm_v2_desktop_cleanup_execute
grep -q '^-y remove xfce4-session gdm3$' "$APT_UNINSTALL_CALLS"
APT_UNINSTALL_UNSAFE=1
status=0
hdm_v2_desktop_cleanup_plan >/dev/null || status=$?
[[ $status == 2 ]]

# Each numbered option always removes HDM; the two independent flags match the displayed scope.
APT_UNINSTALL_UNSAFE=0
(
  hdm_v2_uninstall_preview() { return 0; }
  hdm_v2_uninstall_preflight_files() { return 0; }
  hdm_v2_install_paths() { return 0; }
  hdm_v2_uninstall_progress() { printf 'FLAGS:%s:%s\n' "$1" "$2"; }
  for row in '1:0:0' '2:1:0' '3:0:1' '4:1:1'; do
    IFS=: read -r choice cfg desktop <<< "$row"
    output=$(hdm_v2_uninstall <<< "$choice"$'\n'y)
    grep -q "FLAGS:$cfg:$desktop" <<< "$output"
    grep -Fq '3. 卸载 HDM、桌面环境及登录管理器（保留 /etc/hdm 配置文件）' <<< "$output"
    grep -Fq '4. 卸载 HDM、配置文件、桌面环境及登录管理器' <<< "$output"
    grep -Fq '卸载内容：HDM 程序' <<< "$output"
  done
  output=$(hdm_v2_uninstall <<< '0')
  [[ $output != *FLAGS:* ]]
)

# The compact menu exposes real service management and no legacy diagnosis maze.
source "$ROOT/ui/menu.sh"
HDM_ROOT=$ROOT
[[ $(hdm_menu_action_target 1.1) == 'new:display-status' ]]
[[ $(hdm_menu_action_target 1.2.3) == '2.4.3' ]]
[[ $(hdm_menu_action_target 1.3.1) == '1.1.1' ]]
[[ $(hdm_menu_action_target 1.3.2) == '1.2.1' ]]
[[ $(hdm_menu_action_target 1.3.3) == '1.3.2' ]]
[[ $(hdm_menu_action_target 1.3.4) == '2.8.1' ]]
[[ $(hdm_menu_action_target 2.1) == 'new:dm-install-lightdm' ]]
[[ $(hdm_menu_action_target 2.2) == 'new:dm-install-gdm3' ]]
[[ $(hdm_menu_action_target 2.3) == 'new:dm-start' ]]
[[ $(hdm_menu_action_target 2.4) == 'new:dm-stop' ]]
[[ $(hdm_menu_action_target 2.5) == 'new:dm-restart' ]]
[[ $(hdm_menu_action_target 2.6) == 'new:dm-autostart-on' ]]
[[ $(hdm_menu_action_target 2.7) == 'new:dm-autostart-off' ]]
[[ $(hdm_menu_action_target 2.9) == 'new:dm-remove-lightdm' ]]
[[ $(hdm_menu_action_target 2.10) == 'new:dm-remove-gdm3' ]]
[[ $(hdm_menu_action_target 2.11.1) == 'new:dm-select-lightdm' ]]
[[ $(hdm_menu_action_target 3.1) == 'new:protocol-status' ]]
[[ $(hdm_menu_action_target 3.2) == 'new:session-select' ]]
[[ $(hdm_menu_action_target 3.3) == 'new:protocol-select-wayland' ]]
[[ $(hdm_menu_action_target 3.4) == 'new:protocol-install-xorg' ]]
[[ $(hdm_menu_action_target 4.1) == 'new:desktop-install-xfce' ]]
[[ $(hdm_menu_action_target 4.2) == 'new:desktop-install-gnome' ]]
[[ $(hdm_menu_action_target 4.3) == 'new:desktop-install-mate' ]]
[[ $(hdm_menu_action_target 4.5) == 'new:desktop-remove-xfce' ]]
[[ $(hdm_menu_action_target 4.6) == 'new:desktop-remove-gnome' ]]
[[ $(hdm_menu_action_target 4.7) == 'new:desktop-remove-mate' ]]
[[ $(hdm_menu_action_target 5.1) == 'new:session-list' ]]
[[ $(hdm_menu_action_target 5.2) == 'new:session-prepare' ]]
[[ $(hdm_menu_action_target 5.3) == 'new:session-detail' ]]
[[ $(hdm_menu_action_target 5.4) == 'new:session-terminate' ]]
[[ $(hdm_menu_action_target 6.1) == 'new:rustdesk-install' ]]
[[ $(hdm_menu_action_target 6.2) == 'new:rustdesk-start' ]]
[[ $(hdm_menu_action_target 6.3) == 'new:rustdesk-stop' ]]
[[ $(hdm_menu_action_target 6.5) == 'new:rustdesk-autostart-on' ]]
[[ $(hdm_menu_action_target 6.6) == 'new:rustdesk-autostart-off' ]]
[[ $(hdm_menu_action_target 6.9) == 'new:rustdesk-password' ]]
hdm_menu_has_children 6.11
[[ $(hdm_menu_action_target 6.11.1) == 'new:permission-custom' ]]
[[ $(hdm_menu_action_target 6.11.12) == 'new:permission-remote-config' ]]
[[ $(hdm_menu_action_target 6.11.13) == 'new:rustdesk-permission-diagnose' ]]
[[ $(hdm_menu_action_target 6.12) == 'new:rustdesk-local' ]]
[[ $(hdm_menu_action_target 6.13) == '7.8.1' ]]
[[ $(hdm_menu_action_target 6.14) == 'new:rustdesk-server' ]]
[[ $(hdm_menu_action_target 6.15) == 'new:id-server-status' ]]
[[ $(hdm_menu_action_target 7.1) == 'new:server-deploy' ]]
[[ $(hdm_menu_action_target 7.10) == 'new:server-uninstall' ]]
[[ $(hdm_menu_action_target 8.1) == 'new:quick-install' ]]
[[ $(hdm_menu_action_target 8.2) == 'new:quick-plan' ]]
[[ $(hdm_menu_action_target 8.3) == 'new:readiness' ]]
[[ $(hdm_menu_action_target 8.4) == 'new:script-update' ]]
[[ $(hdm_menu_action_target 8.5) == 'new:script-uninstall' ]]
[[ $(hdm_menu_action_target 8.7) == '10.8.7' ]]
hdm_update_install() { printf '%s:%s\n' "$1" "${HDM_QUICK_APPROVED:-0}"; }
[[ $(hdm_v2_update_release) == latest:1 ]]
[[ ${HDM_QUICK_APPROVED:-0} != 1 ]]
[[ $(hdm_menu_label 1) == '显示输出' ]]
[[ $(hdm_menu_label 8) == 'HDM 管理' ]]
# Service actions must resolve selected DM and never touch live systemd in dry-run.
hdm_v2_default_dm() { echo lightdm; }
hdm_installed() { [[ $1 == lightdm || $1 == xfce4-session || $1 == rustdesk ]]; }
hdm_has() { [[ $1 == systemctl ]]; }
hdm_confirm() { return 0; }
hdm_service_state() { echo inactive; }
export HDM_DRY_RUN=1
[[ $(hdm_v2_dm_service start) == *'[DRY RUN] systemctl start lightdm'* ]]
[[ $(hdm_v2_dm_service enable) == *'[DRY RUN] systemctl enable lightdm'* ]]
[[ $(hdm_v2_dm_service stop) == *'[DRY RUN] systemctl stop lightdm'* ]]
[[ $(hdm_v2_dm_service disable) == *'[DRY RUN] systemctl disable lightdm'* ]]
[[ $(hdm_v2_rustdesk_service start) == *'[DRY RUN] systemctl start rustdesk'* ]]
[[ $(hdm_v2_rustdesk_service stop) == *'[DRY RUN] systemctl stop rustdesk'* ]]
[[ $(hdm_v2_rustdesk_service enable) == *'[DRY RUN] systemctl enable rustdesk'* ]]
unset HDM_DRY_RUN
# Legacy actions remain in their original dispatch; the new menu only lists useful tasks.
python3 "$ROOT/scripts/build-menus-v2.py" --check >/dev/null
python3 "$ROOT/scripts/audit-menu-actions.py" >/dev/null
echo 'PASS task-first dispatch, service controls, script uninstall safety'
