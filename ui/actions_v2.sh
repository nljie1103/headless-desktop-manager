#!/usr/bin/env bash
# Task-first menu handlers. Legacy action functions remain available internally.
hdm_v2_display_manager_info() {
  local dm pkg
  dm=$(hdm_v2_default_dm)
  printf '当前默认登录管理器：%s\n' "$dm"
  for pkg in lightdm gdm3; do
    if hdm_installed "$pkg"; then
      printf '  %-8s 已安装 / 运行: %-9s / 自启: ' "$pkg" "$(hdm_service_state "$pkg")"
      systemctl is-enabled "$pkg" 2>/dev/null || :
    else
      printf '  %-8s 未安装\n' "$pkg"
    fi
  done
  if hdm_installed xfce4-session; then
    printf '  XFCE 会话：已安装（请在登录界面实际验证）\n'
  elif hdm_installed gnome-session-bin; then
    printf '  GNOME 会话：已安装（请在登录界面实际验证）\n'
  elif hdm_installed mate-session-manager; then
    printf '  MATE 会话：已安装（请在登录界面实际验证）\n'
  else
    printf '  桌面会话：未检测到 XFCE / GNOME / MATE；请先安装一个桌面环境。\n'
  fi
  printf '安装、服务运行与图形会话是不同状态。\n'
}
hdm_v2_display_manager_install_lightdm() {
  hdm_warn 'LightDM 是登录管理器，不是虚拟显示器。安装软件包可能触发系统登录管理器选择。'
  hdm_warn '请保留 SSH / 云控制台。HDM 不会自动重启图形会话，也不会自动卸载 GDM3。'
  hdm_pkg_install lightdm lightdm-gtk-greeter
}
hdm_v2_display_manager_install_gdm3() {
  hdm_warn 'GDM3 和 LightDM 同属登录管理器，仅需一个默认运行。安装 GDM3 不会自动卸载 LightDM。'
  hdm_pkg_install gdm3
}
hdm_v2_display_manager_upgrade() {
  local pkg=$1
  case "$pkg" in gdm3|lightdm) ;; *) return 2;; esac
  hdm_root && hdm_guard_platform || return 1
  if ! hdm_installed "$pkg"; then
    hdm_warn "$pkg 尚未安装。请先通过安装菜单安装。"
    return 2
  fi
  hdm_warn "升级 $pkg 可能影响远程登录界面；请保留 SSH/云平台控制台。"
  hdm_pkg_upgrade "$pkg"
}
hdm_v2_rustdesk_install() {
  # The explicit menu choice authorizes the install, including package
  # dependency checks. Existing RustDesk config and device ID are retained.
  local HDM_QUICK_APPROVED=1
  hdm_rustdesk_install_online latest
}
hdm_v2_update_release() {
  # Choosing this one menu item is explicit intent. The updater still checks
  # Release metadata, SHA256, archive safety and the version before switching.
  local HDM_QUICK_APPROVED=1
  hdm_update_install latest
}
hdm_v2_display_manager_upgrade_current() {
  local selected
  selected=$(hdm_v2_default_dm)
  if [[ $selected == unknown ]]; then
    if [[ $(hdm_service_state lightdm) == active ]]; then selected=lightdm
    elif [[ $(hdm_service_state gdm3) == active ]]; then selected=gdm3
    fi
  fi
  case "$selected" in
    lightdm|gdm3) hdm_v2_display_manager_upgrade "$selected" ;;
    *) hdm_warn '未检测到正在使用的登录管理器，请先安装 GDM3 或 LightDM。'; return 2;;
  esac
}
# Only display managers are directly managed here. Xorg and XFCE do not
# have independent always-on systemd services to toggle.
hdm_v2_dm_service() {
  local action=$1 selected
  case "$action" in start|stop|restart|enable|disable) ;; *) return 2 ;; esac
  hdm_root && hdm_guard_platform || return 1
  if hdm_container_mode; then hdm_warn "无 systemd 模式：请使用图形会话菜单启动独立桌面。"; return 2; fi
  if ! hdm_has systemctl; then hdm_warn '当前系统不支持 systemd 服务管理。'; return 2; fi
  selected=$(hdm_v2_default_dm)
  case "$selected" in
    lightdm|gdm3) ;;
    *) hdm_warn '未识别默认登录管理器。请从菜单 2 → 11 选择 LightDM 或 GDM3。'; return 2 ;;
  esac
  if ! hdm_installed "$selected"; then
    hdm_warn "$selected 尚未安装，请先安装登录管理器。"
    return 2
  fi
  if [[ $(hdm_service_state lightdm) == active && $(hdm_service_state gdm3) == active ]]; then
    hdm_warn '检测到两个登录管理器均在运行，拒绝自动操作。请先人工处理冲突。'
    return 2
  fi
  if [[ $action == start || $action == restart ]]; then
    local other=lightdm
    [[ $selected == lightdm ]] && other=gdm3
    if [[ $(hdm_service_state "$other") == active ]]; then
      hdm_warn "另一个登录管理器 $other 正在运行，拒绝并发启动 $selected。"
      return 2
    fi
  fi
  printf '默认登录管理器：%s；操作：%s\n' "$selected" "$action"
  if [[ $action == start && $selected == lightdm ]] && ! hdm_installed xfce4-session && ! hdm_installed mate-session-manager; then
    hdm_warn '没有检测到 XFCE/MATE 桌面会话：LightDM 即使启动，仍可能没有可登录的桌面。建议先安装 XFCE。'
  fi
  case "$action" in
    stop|restart)
      hdm_warn '警告：操作登录管理器可能中断当前图形会话和 RustDesk。请确保 SSH / 云控制台可用。'
      hdm_confirm "确认对 $selected 执行 $action？" || { hdm_warn '已取消，未修改服务状态。'; return 2; }
      ;;
  esac
  if [[ ${HDM_DRY_RUN:-0} == 1 ]]; then
    printf '[DRY RUN] systemctl %s %s\n' "$action" "$selected"
    return 0
  fi
  if ! systemctl "$action" "$selected"; then
    hdm_warn "操作失败：请查看 systemctl status $selected 和 journalctl -b -u $selected。"
    systemctl status "$selected" --no-pager -l 2>&1 | tail -n 18 || :
    return 1
  fi
  printf '完成操作。运行状态：%s；开机自启：' "$(hdm_service_state "$selected")"
  systemctl is-enabled "$selected" 2>/dev/null || :
  if [[ $action == enable ]]; then printf '注意：启用开机自启不会立即启动服务。请另选“启动当前登录管理器”。\n'; fi
  if [[ $action == start || $action == restart ]]; then
    printf '注意：服务启动不等于桌面会话可用，也不等于 RustDesk 已能控制登录界面。\n'
  fi
}

# RustDesk is a systemd service; the graphical session itself is managed
# by a display manager rather than by a fictitious "XFCE service".
hdm_v2_rustdesk_service() {
  local action=$1
  case "$action" in start|stop|restart|enable|disable) ;; *) return 2 ;; esac
  hdm_root && hdm_guard_platform || return 1
  if hdm_container_mode; then hdm_container_rustdesk_service "$action"; return $?; fi
  hdm_has systemctl || { hdm_warn '当前系统没有 systemctl，无法管理 RustDesk 服务。'; return 2; }
  hdm_installed rustdesk || { hdm_warn 'RustDesk 尚未安装，请先选择安装。'; return 2; }
  case "$action" in
    stop|restart)
      hdm_warn '此操作可能中断 RustDesk 远控，务必保留 SSH / 云控制台。'
      hdm_confirm "确认对 RustDesk 执行 $action？" || { hdm_warn '已取消，没有修改服务。'; return 2; }
      ;;
  esac
  if [[ ${HDM_DRY_RUN:-0} == 1 ]]; then
    printf '[DRY RUN] systemctl %s rustdesk\n' "$action"
    return 0
  fi
  if ! systemctl "$action" rustdesk; then
    hdm_warn 'RustDesk 操作失败：'
    systemctl status rustdesk --no-pager -l 2>&1 | tail -n 18 || :
    return 1
  fi
  printf 'RustDesk 当前：%s；开机自启：' "$(hdm_service_state rustdesk)"
  systemctl is-enabled rustdesk 2>/dev/null || :
  if [[ $action == enable ]]; then
    printf '启用自启不等于立即启动，请另选“启动 RustDesk”。\n'
  fi
  printf '服务运行不等于远端能捕获图形会话，请从另一设备测试。\n'
}

hdm_v2_wayland_session_available() {
  local file
  for file in /usr/share/wayland-sessions/*.desktop; do
    [[ -f $file ]] && return 0
  done
  return 1
}
hdm_v2_protocol_select_wayland() {
  hdm_root && hdm_guard_platform || return 1
  if ! hdm_installed gnome-shell || ! hdm_installed gdm3; then
    hdm_warn 'GNOME/Wayland 需要先安装 GNOME 和 GDM3（桌面菜单 4、登录管理器菜单 2）。'
    return 2
  fi
  if ! hdm_v2_wayland_session_available; then
    hdm_warn '未找到 Wayland 桌面会话文件，不能切换。'
    return 2
  fi
  if [[ $(hdm_v2_default_dm) == gdm3 ]]; then
    printf 'GDM3 已是默认登录管理器，请在 GDM3 登录界面选择 GNOME Wayland 会话。\n'
    return 0
  fi
  printf '将选择 GDM3 为默认登录管理器，系统选择界面仅需选择一次。\n'
  hdm_v2_choose_dm gdm3 || return $?
  printf '下次在 GDM3 登录界面选择 GNOME Wayland 会话并登录。\n'
}

hdm_v2_protocol_info() {
  printf 'X11 是图形显示协议，Xorg 是常用 X11 服务器实现；Wayland 是另一套显示协议。\n'
  printf 'GDM3/LightDM 负责登录认证与桌面会话启动，不是虚拟显示器。\n'
  printf '已登录桌面、锁屏、注销后的登录界面，以及 RustDesk 是否可远控，须分别验证。\n'
  printf '查看完整链路：sudo hdm --chain；显示输出设置：主菜单 1。\n'
}

# The uninstall removes only the HDM command entry and current-version pointer.
# Keep versioned releases, configuration, rollback data, and all desktops intact.
# Test paths are confined to /tmp and require HDM_TEST_MODE=1.
hdm_v2_install_paths() {
  HDM_V2_INSTALL_BASE=/opt/hdm
  HDM_V2_COMMAND_PATH=/usr/local/bin/hdm
  HDM_V2_CONFIG_PATH=/etc/hdm
  if [[ ${HDM_TEST_MODE:-0} == 1 ]]; then
    local base=${HDM_UNINSTALL_TEST_BASE:-} cmd=${HDM_UNINSTALL_TEST_COMMAND:-}
    local config=${HDM_UNINSTALL_TEST_CONFIG:-}
    if [[ $base == /tmp/* && $cmd == /tmp/* && $base != *'..'* && $cmd != *'..'* ]]; then
      HDM_V2_INSTALL_BASE=$base HDM_V2_COMMAND_PATH=$cmd
      if [[ $config == /tmp/* && $config != *'..'* ]]; then HDM_V2_CONFIG_PATH=$config; fi
    else
      hdm_warn '测试模式卸载路径无效，拒绝执行。'; return 2
    fi
  fi
}


hdm_v2_validate_safe_parent_chain() {
  local dir
  dir=$(dirname -- "$1") || return 2
  while [[ $dir != / && $dir != /etc ]]; do
    [[ -d $dir && ! -L $dir && $(stat -c '%u' -- "$dir" 2>/dev/null) == 0 ]] || return 2
    dir=$(dirname -- "$dir")
  done
}

hdm_v2_validate_owned_unit() {
  local path=$1 template=$2 mode
  [[ -e $path || -L $path ]] || return 0
  hdm_v2_validate_safe_parent_chain "$path" || return 2
  [[ -f $path && ! -L $path && $(stat -c '%u' -- "$path" 2>/dev/null) == 0 ]] || return 2
  mode=$(stat -c '%a' -- "$path" 2>/dev/null) || return 2
  (( (8#$mode & 022) == 0 )) || return 2
  cmp -s -- "$template" "$path"
}

hdm_v2_validate_xvfb_unit() {
  local path=/etc/systemd/system/hdm-xvfb.service mode
  [[ -e $path || -L $path ]] || return 0
  hdm_v2_validate_safe_parent_chain "$path" || return 2
  [[ -f $path && ! -L $path && $(stat -c '%u' -- "$path" 2>/dev/null) == 0 ]] || return 2
  mode=$(stat -c '%a' -- "$path" 2>/dev/null) || return 2
  (( (8#$mode & 022) == 0 )) || return 2
  grep -Fxq 'Description=HDM isolated Xvfb' "$path"
}

hdm_v2_validate_owned_display_file() {
  local path=$1 mode
  [[ -e $path || -L $path ]] || return 0
  hdm_v2_validate_safe_parent_chain "$path" || return 2
  [[ -f $path && ! -L $path && $(stat -c '%u' -- "$path" 2>/dev/null) == 0 ]] || return 2
  mode=$(stat -c '%a' -- "$path" 2>/dev/null) || return 2
  (( (8#$mode & 022) == 0 )) || return 2
  case "$path" in
    /etc/X11/xorg.conf.d/20-hdm-dummy.conf) grep -Fq 'Managed by HDM' "$path";;
    /etc/modules-load.d/hdm-vkms.conf) [[ $(cat "$path") == vkms ]];;
    /etc/lightdm/lightdm.conf.d/99-zz-hdm-session.conf)
      [[ $(cat "$path") == $'[Seat:*]\nuser-session=xfce' || $(cat "$path") == $'[Seat:*]\nuser-session=mate' ]];;
    *) return 2;;
  esac
}

hdm_v2_uninstall_preflight_files() {
  local delete_config=$1 remove_desktop=$2 installed unit path
  [[ ${HDM_TEST_MODE:-0} == 1 ]] && return 0
  installed=$(readlink -f -- "$HDM_V2_INSTALL_BASE/current") || return 2
  for unit in hdm-recovery.service hdm-recovery.timer; do
    hdm_v2_validate_owned_unit "/etc/systemd/system/$unit" "$installed/templates/systemd/$unit" || {
      hdm_warn "检测到已修改或非 HDM 所有的 $unit，拒绝删除。"; return 2;
    }
  done
  if ((delete_config || remove_desktop)); then
    hdm_v2_validate_xvfb_unit || {
      hdm_warn '检测到已修改或非 HDM 所有的 hdm-xvfb.service，拒绝删除。'; return 2;
    }
    for path in /etc/X11/xorg.conf.d/20-hdm-dummy.conf /etc/modules-load.d/hdm-vkms.conf /etc/lightdm/lightdm.conf.d/99-zz-hdm-session.conf; do
      hdm_v2_validate_owned_display_file "$path" || {
        hdm_warn "检测到非 HDM 自建的配置文件 $path，拒绝删除。"; return 2;
      }
    done
  fi
  if [[ -e $HDM_STATE || -L $HDM_STATE ]]; then
    [[ -d $HDM_STATE && ! -L $HDM_STATE && $(stat -c '%u' -- "$HDM_STATE" 2>/dev/null) == 0 ]] || {
      hdm_warn 'HDM 状态目录类型或所有者异常，拒绝卸载。'; return 2;
    }
    hdm_v2_validate_safe_parent_chain "$HDM_STATE/pending-rollback" || return 2
  fi
  if [[ -e $HDM_STATE/pending-rollback || -L $HDM_STATE/pending-rollback ]]; then
    [[ -f $HDM_STATE/pending-rollback && ! -L $HDM_STATE/pending-rollback ]] || {
      hdm_warn '待回滚状态文件类型异常，拒绝卸载。'; return 2;
    }
  fi
}

hdm_v2_uninstall_cleanup_owned_files() {
  local delete_config=$1 remove_desktop=$2 changed=0
  local pending=$HDM_STATE/pending-rollback
  [[ ${HDM_TEST_MODE:-0} == 1 ]] && return 0
  if [[ -e /etc/systemd/system/hdm-recovery.timer || -e /etc/systemd/system/hdm-recovery.service ]]; then
    command -v systemctl >/dev/null 2>&1 || return 1
    if systemctl is-active --quiet hdm-recovery.service; then
      systemctl stop hdm-recovery.service >/dev/null 2>&1 || return 1
    fi
    if [[ -e /etc/systemd/system/hdm-recovery.timer ]]; then
      systemctl disable --now hdm-recovery.timer >/dev/null 2>&1 || return 1
    fi
    rm -f -- /etc/systemd/system/hdm-recovery.timer /etc/systemd/system/hdm-recovery.service || return 1
    changed=1
  fi
  if ((delete_config || remove_desktop)); then
    if [[ -e /etc/systemd/system/hdm-xvfb.service ]]; then
      command -v systemctl >/dev/null 2>&1 || return 1
      systemctl disable --now hdm-xvfb.service >/dev/null 2>&1 || return 1
      rm -f -- /etc/systemd/system/hdm-xvfb.service || return 1
      changed=1
    fi
    rm -f -- /etc/X11/xorg.conf.d/20-hdm-dummy.conf \
      /etc/modules-load.d/hdm-vkms.conf \
      /etc/lightdm/lightdm.conf.d/99-zz-hdm-session.conf || return 1
  fi
  if [[ -e $pending ]]; then rm -f -- "$pending" || return 1; fi
  if ((changed)); then systemctl daemon-reload || return 1; fi
}

hdm_v2_uninstall_preview() {
  hdm_v2_install_paths || return $?
  local base=$HDM_V2_INSTALL_BASE cmd=$HDM_V2_COMMAND_PATH current installed expected
  current=$base/current
  [[ -L $current ]] || { hdm_warn '未发现 HDM 当前版本符号链接。'; return 2; }
  installed=$(readlink -f -- "$current" 2>/dev/null) || return 2
  case "$installed" in "$base"/releases/v*) ;; *) hdm_warn '当前版本不是 HDM 管理的目录。'; return 2;; esac
  [[ -f $installed/hdm.sh && -f $installed/VERSION ]] || { hdm_warn 'HDM 当前版本文件不完整。'; return 2; }
  if [[ -e $cmd || -L $cmd ]]; then
    [[ -L $cmd ]] || { hdm_warn '现有 hdm 命令不是符号链接。'; return 2; }
    expected=$(readlink -f -- "$cmd" 2>/dev/null) || return 2
    [[ $expected == "$installed/hdm.sh" ]] || { hdm_warn 'hdm 命令链接到其他程序。'; return 2; }
  fi
  if [[ ${HDM_TEST_MODE:-0} != 1 ]]; then
    [[ ! -L $base && ( ! -e $base/releases || ( -d $base/releases && ! -L $base/releases ) ) ]] || { hdm_warn 'HDM 安装目录结构异常。'; return 2; }
    [[ ! -L $HDM_V2_CONFIG_PATH && ( ! -e $HDM_V2_CONFIG_PATH || -d $HDM_V2_CONFIG_PATH ) ]] || { hdm_warn 'HDM 配置目录结构异常。'; return 2; }
    [[ ! -L $base/web-venv && ( ! -e $base/web-venv || -d $base/web-venv ) ]] || { hdm_warn 'Web Python 环境路径异常。'; return 2; }
  fi
  if [[ ${HDM_TEST_MODE:-0} != 1 ]] && {
    [[ -e /etc/systemd/system/hdm-web.service || -L /etc/systemd/system/hdm-web.service ||
       -e /etc/sudoers.d/hdm-web-updater || -L /etc/sudoers.d/hdm-web-updater ||\
       -e /etc/sudoers.d/hdm-web-system || -L /etc/sudoers.d/hdm-web-system ||
       -e /usr/local/sbin/hdm-web-updater || -L /usr/local/sbin/hdm-web-updater ||\
       -e /usr/local/sbin/hdm-web-system || -L /usr/local/sbin/hdm-web-system ||
       -e /usr/local/lib/hdm-web/start.sh || -L /usr/local/lib/hdm-web/start.sh ]]
  }; then
    [[ -x $installed/web/uninstall-console-service.sh ]] || { hdm_warn '找不到 Web 控制台卸载程序。'; return 2; }
  fi
  hdm_v2_uninstall_preflight_files 0 0 || return $?
  printf 'HDM %s：移除程序、服务和命令入口；配置及桌面软件默认保留。\n' "$(cat "$installed/VERSION")"
}

hdm_v2_desktop_cleanup_plan() {
  local pkg line name found output
  local -a candidates=(ubuntu-desktop ubuntu-desktop-minimal gnome-shell gnome-session gnome-session-bin xfce4 xfce4-goodies xfce4-session mate-desktop-environment mate-desktop-environment-core mate-desktop-environment-extras mate-session-manager gdm3 lightdm xserver-xorg-video-dummy xvfb)
  HDM_UNINSTALL_DESKTOP_PACKAGES=()
  for pkg in "${candidates[@]}"; do hdm_installed "$pkg" && HDM_UNINSTALL_DESKTOP_PACKAGES+=("$pkg"); done
  ((${#HDM_UNINSTALL_DESKTOP_PACKAGES[@]} == 0)) && return 0
  [[ $(hdm_type) == apt ]] && hdm_has apt-get || { hdm_warn '桌面组件自动卸载需要 Debian/Ubuntu APT。'; return 2; }
  output=$(LC_ALL=C apt-get -s remove "${HDM_UNINSTALL_DESKTOP_PACKAGES[@]}" 2>&1) || { hdm_warn '桌面组件卸载预检查失败。'; return 2; }
  local -a removed=()
  while IFS= read -r line; do
    if [[ $line =~ ^Remv[[:space:]]+([^[:space:]]+) ]]; then
      name=${BASH_REMATCH[1]%%:*}; found=0
      for pkg in "${HDM_UNINSTALL_DESKTOP_PACKAGES[@]}"; do [[ $name == "$pkg" ]] && found=1; done
      if (( ! found )); then hdm_warn "APT 计划额外删除 $name，已阻止。"; return 2; fi
      case "$name" in
        xserver-xorg-video-dummy) ;;
        bash|sudo|systemd*|libc6|apt|dpkg|coreutils|base-files|openssh-server|network-manager|linux-image*|xorg|xserver-xorg*|rustdesk)
          hdm_warn "APT 计划删除受保护组件 $name，已阻止。"; return 2;;
      esac
      removed+=("$name")
    fi
  done <<< "$output"
  ((${#removed[@]} > 0)) || { hdm_warn 'APT 未返回可确认的桌面软件删除计划。'; return 2; }
}

hdm_v2_desktop_cleanup_execute() {
  hdm_v2_desktop_cleanup_plan || return $?
  ((${#HDM_UNINSTALL_DESKTOP_PACKAGES[@]} == 0)) && return 0
  DEBIAN_FRONTEND=noninteractive LC_ALL=C apt-get -y remove "${HDM_UNINSTALL_DESKTOP_PACKAGES[@]}"
}

hdm_v2_uninstall_worker() {
  local delete_config=$1 remove_desktop=$2
  local base=$HDM_V2_INSTALL_BASE cmd=$HDM_V2_COMMAND_PATH config=$HDM_V2_CONFIG_PATH installed
  installed=$(readlink -f -- "$base/current") || return 1
  case "$installed" in "$base"/releases/v*) ;; *) echo 'HDM 当前版本路径发生变化，停止卸载。' >&2; return 1;; esac
  [[ -f $installed/hdm.sh && -f $installed/VERSION ]] || { echo 'HDM 当前版本文件不完整，停止卸载。' >&2; return 1; }
  if [[ ${HDM_TEST_MODE:-0} != 1 ]] && getent passwd hdm-web >/dev/null 2>&1; then
    local account home shell
    account=$(getent passwd hdm-web); IFS=: read -r _ _ _ _ _ home shell <<< "$account"
    [[ $home == /var/lib/hdm-web && $shell == /usr/sbin/nologin ]] || { echo 'hdm-web 账户属性异常。' >&2; return 1; }
  fi
  hdm_v2_uninstall_preflight_files "$delete_config" "$remove_desktop" || return $?
  if ((remove_desktop)); then hdm_v2_desktop_cleanup_execute || return $?; fi
  hdm_v2_uninstall_cleanup_owned_files "$delete_config" "$remove_desktop" || return 1
  if [[ ${HDM_TEST_MODE:-0} != 1 ]]; then
    if [[ -e /etc/systemd/system/hdm-web.service || -L /etc/systemd/system/hdm-web.service ||
          -e /etc/sudoers.d/hdm-web-updater || -L /etc/sudoers.d/hdm-web-updater ||\
       -e /etc/sudoers.d/hdm-web-system || -L /etc/sudoers.d/hdm-web-system ||
          -e /usr/local/sbin/hdm-web-updater || -L /usr/local/sbin/hdm-web-updater ||\
       -e /usr/local/sbin/hdm-web-system || -L /usr/local/sbin/hdm-web-system ||
          -e /usr/local/lib/hdm-web/start.sh || -L /usr/local/lib/hdm-web/start.sh ]]; then
      bash "$installed/web/uninstall-console-service.sh" || return 1
    fi
    if getent passwd hdm-web >/dev/null 2>&1; then
      userdel hdm-web || return 1
    fi
    if getent group hdm-web >/dev/null 2>&1; then
      local group_line members
      group_line=$(getent group hdm-web); members=${group_line##*:}
      [[ -n $members ]] || groupdel hdm-web || return 1
    fi
  fi
  if ((delete_config)); then
    [[ ${HDM_TEST_MODE:-0} == 1 ]] || [[ ! -L $config && ( ! -e $config || -d $config ) ]] || return 1
    [[ ! -d $config ]] || rm -rf -- "$config"
  fi
  [[ ! -L $base/web-venv && ( ! -e $base/web-venv || -d $base/web-venv ) ]] || return 1
  [[ ! -L $base/releases && ( ! -e $base/releases || -d $base/releases ) ]] || return 1
  [[ ! -L $cmd || $(readlink -f -- "$cmd" 2>/dev/null) == "$installed/hdm.sh" ]] || return 1
  [[ -L $cmd ]] && rm -- "$cmd"
  [[ -L $base/current ]] && rm -- "$base/current"
  [[ -d $base/web-venv ]] && rm -rf -- "$base/web-venv"
  [[ -d $base/releases ]] && rm -rf -- "$base/releases"
  rmdir "$base" 2>/dev/null || true
}

hdm_v2_uninstall_progress() {
  local delete_config=$1 remove_desktop=$2 log pid rc=0 frame=0 width=24 start bar i
  log=$(mktemp /tmp/hdm-uninstall.XXXXXXXX.log) || return 1
  (hdm_v2_uninstall_worker "$delete_config" "$remove_desktop") >"$log" 2>&1 &
  pid=$!
  if [[ -t 1 ]]; then
    while kill -0 "$pid" 2>/dev/null; do
      start=$((frame % (width + 8) - 8)); bar=''
      for ((i=0; i<width; i++)); do
        if (( i >= start && i < start + 8 )); then bar+='#'; else bar+=' '; fi
      done
      printf '\rHDM 卸载中 [%s]' "$bar"; frame=$((frame + 1)); sleep 0.12
    done
  else
    printf 'HDM 卸载中...\n'
  fi
  wait "$pid" || rc=$?
  if [[ -t 1 ]]; then printf '\r\033[2K'; fi
  if ((rc == 0)); then
    rm -f -- "$log"; HDM_UNINSTALLED=1
    printf 'HDM 卸载完成（配置：%s；桌面组件：%s）。\n' "$([[ $delete_config == 1 ]] && echo 已删除 || echo 保留)" "$([[ $remove_desktop == 1 ]] && echo 已卸载 || echo 保留)"
    return 0
  fi
  printf 'HDM 卸载失败，日志：%s\n' "$log" >&2
  return "$rc"
}

hdm_v2_uninstall() {
  hdm_root && hdm_guard_platform || return 1
  hdm_v2_uninstall_preview >/dev/null || return $?
  local choice delete_config=0 remove_desktop=0 answer
  printf '\nHDM 卸载范围\n1. 卸载 HDM（保留配置文件及桌面环境）\n2. 卸载 HDM 及配置文件（保留桌面环境）\n3. 卸载 HDM、桌面环境及登录管理器（保留 /etc/hdm 配置文件）\n4. 卸载 HDM、配置文件、桌面环境及登录管理器\n0. 返回\n'
  hdm_prompt '请选择 > ' choice || return 0
  case "$choice" in
    1) ;;
    2) delete_config=1;;
    3) remove_desktop=1;;
    4) delete_config=1; remove_desktop=1;;
    0|q|Q|'') printf '已取消。\n'; return 0;;
    *) hdm_warn '无效选择，未执行卸载。'; return 2;;
  esac
  hdm_v2_uninstall_preflight_files "$delete_config" "$remove_desktop" || return $?
  if ((remove_desktop)); then
    hdm_v2_desktop_cleanup_plan >/dev/null || return $?
    printf '注意：卸载桌面环境可能中断图形远程会话，并清理 HDM 自有显示配置；保留 Xorg 核心、RustDesk 和用户文件。\n'
  fi
  printf '卸载内容：HDM 程序；/etc/hdm 配置：%s；桌面环境及登录管理器：%s。\n' "$([[ $delete_config == 1 ]] && echo 删除 || echo 保留)" "$([[ $remove_desktop == 1 ]] && echo 卸载 || echo 保留)"
  printf '确认卸载所选内容？输入 y 继续，其他输入取消。'
  IFS= read -r answer || return 0
  [[ $answer == y || $answer == Y ]] || { printf '已取消。\n'; return 0; }
  hdm_v2_install_paths || return $?
  hdm_v2_uninstall_progress "$delete_config" "$remove_desktop"
}

hdm_v2_dispatch() {
  case "$1" in
    display-status) hdm_display_status ;;
    quick-install) hdm_quick_install ;;
    quick-plan) hdm_quick_plan ;;
    readiness) hdm_readiness_report ;;
    doctor) hdm_diag_doctor ;;
    dm-install-gdm3) hdm_v2_display_manager_install_gdm3 ;;
    rustdesk-start) hdm_v2_rustdesk_service start ;;
    rustdesk-stop) hdm_v2_rustdesk_service stop ;;
    rustdesk-restart) hdm_v2_rustdesk_service restart ;;
    rustdesk-autostart-on) hdm_v2_rustdesk_service enable ;;
    rustdesk-autostart-off) hdm_v2_rustdesk_service disable ;;
    rustdesk-server) if hdm_container_mode; then hdm_warn "请在容器 RustDesk 客户端配置 ID/中继服务器；系统服务配置事务未适配。"; return 2; else hdm_rustdesk_server_wizard; fi ;;
    rustdesk-password) if hdm_container_mode; then hdm_container_run rustdesk-password; else hdm_rustdesk_password; fi ;;
    rustdesk-status) hdm_rustdesk_status ;;
    rustdesk-permissions) if hdm_container_mode; then hdm_warn "容器客户端权限请在其图形窗口设置；系统服务权限事务不适用于此模式。"; return 2; else hdm_rustdesk_permissions_menu; fi ;;
    rustdesk-permission-diagnose) hdm_rustdesk_permission_report ;;
    permission-custom) hdm_rustdesk_permission_action custom ;;
    permission-full) hdm_rustdesk_permission_action full ;;
    permission-view) hdm_rustdesk_permission_action view ;;
    permission-show) hdm_rustdesk_permission_action show ;;
    permission-keyboard) hdm_rustdesk_permission_action keyboard ;;
    permission-clipboard) hdm_rustdesk_permission_action clipboard ;;
    permission-file) hdm_rustdesk_permission_action file ;;
    permission-audio) hdm_rustdesk_permission_action audio ;;
    permission-tunnel) hdm_rustdesk_permission_action tunnel ;;
    permission-restart) hdm_rustdesk_permission_action restart ;;
    permission-record) hdm_rustdesk_permission_action record ;;
    permission-remote-config) hdm_rustdesk_permission_action remote-config ;;
    permission-polkit) hdm_rustdesk_permission_action polkit ;;
    dm-install-lightdm) hdm_v2_display_manager_install_lightdm ;;
    dm-uninstall-preview-gdm) hdm_action_remove_preview gdm3 ;;
    dm-remove-gdm3) hdm_v2_remove_real gdm3 ;;
    dm-remove-lightdm) hdm_v2_remove_real lightdm ;;
    dm-select-lightdm) hdm_v2_choose_dm lightdm ;;
    dm-select-gdm3) hdm_v2_choose_dm gdm3 ;;
    desktop-remove-gnome) hdm_v2_remove_real gnome ;;
    desktop-remove-xfce) hdm_v2_remove_real xfce ;;
    desktop-remove-mate) hdm_v2_remove_real mate ;;
    dm-uninstall-preview-lightdm) hdm_action_remove_preview lightdm ;;
    dm-uninstall-guide)
      hdm_warn '支持先卸载旧桌面再安装新桌面。APT 自动检查依赖，执行前确认一次；卸载当前图形登录组件可能立即中断 RustDesk，请使用 SSH/云控制台。' ;;
    dm-versions) hdm_v2_display_manager_info ;;
    dm-upgrade-current) hdm_v2_display_manager_upgrade_current ;;
    dm-upgrade-gdm) hdm_v2_display_manager_upgrade gdm3 ;;
    desktop-install-gnome) hdm_desktop_install_gnome_only ;;
    desktop-install-xfce) hdm_desktop_install_light xfce standard ;;
    desktop-install-mate) hdm_desktop_install_light mate standard ;;
    desktop-update) hdm_desktop_update ;;
    dm-upgrade-lightdm) hdm_v2_display_manager_upgrade lightdm ;;
    dm-start) hdm_v2_dm_service start ;;
    dm-stop) hdm_v2_dm_service stop ;;
    dm-restart) hdm_v2_dm_service restart ;;
    dm-autostart-on) hdm_v2_dm_service enable ;;
    dm-autostart-off) hdm_v2_dm_service disable ;;
    session-list) if hdm_container_mode; then hdm_container_run status; else hdm_session_list_graphical; fi ;;
    session-detail) if hdm_container_mode; then hdm_container_run status; else hdm_session_show_detail; fi ;;
    session-logs) hdm_session_greeter_logs ;;
    session-terminate) if hdm_container_mode; then hdm_container_stop; else hdm_session_terminate_graphical; fi ;;
    session-prepare) if hdm_container_mode; then hdm_container_prepare; else hdm_session_prepare_login; fi ;;
    session-select) if hdm_container_mode; then hdm_warn "在菜单 5 → 2 选择独立 X11 桌面。"; else hdm_session_select_default; fi ;;
    protocol-status) hdm_session_protocol_report ;;
    protocol-select-wayland) if hdm_container_mode; then hdm_warn "无 systemd 实验模式目前仅支持 X11。"; return 2; else hdm_v2_protocol_select_wayland; fi ;;
    protocol-install-xorg) hdm_pkg_install xorg xserver-xorg-core ;;
    id-server-status) hdm_rustdesk_server_status ;;
    protocol-guide) hdm_v2_protocol_info ;;
    rustdesk-install) hdm_v2_rustdesk_install ;;
    rustdesk-update) hdm_v2_rustdesk_install ;;
    rustdesk-local) hdm_rustdesk_install_local ;;
    server-deploy) hdm_server_action deploy ;;
    server-status) hdm_server_action status ;;
    server-start) hdm_server_action start ;;
    server-stop) hdm_server_action stop ;;
    server-restart) hdm_server_action restart ;;
    server-update) hdm_server_action update ;;
    server-client) hdm_server_action client ;;
    server-logs) hdm_server_action logs ;;
    server-backup) hdm_server_action backup ;;
    server-uninstall) hdm_server_action uninstall ;;
    rustdesk-remove) hdm_rustdesk_uninstall ;;
    script-update) hdm_v2_update_release ;;
    script-uninstall-preview) hdm_v2_uninstall_preview ;;
    script-uninstall) hdm_v2_uninstall ;;
    *) hdm_warn "未识别的新版菜单动作：$1"; return 2 ;;
  esac
}
