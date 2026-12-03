#!/usr/bin/env bash
# Show DRM connectors and actual login services; optional tools are secondary.
hdm_display_status() {
  local f status any=0 count=0 entries
  hdm_show '显示设备与图形会话状态'
  if hdm_container_mode; then hdm_container_run status; return $?; fi
  if hdm_container_mode; then hdm_container_run status; return $?; fi
  if hdm_container_mode; then hdm_container_run status; return $?; fi
  if hdm_container_mode; then hdm_container_run status; return $?; fi
  printf 'DRM/KMS：%s\n' "$(hdm_env_drm_label "$(hdm_env_drm_state)")"
  for f in /sys/class/drm/card*-*/status; do
    [[ -f $f ]] || continue
    status=$(cat "$f" 2>/dev/null || printf unknown)
    printf '  %s：%s\n' "$(basename "$(dirname "$f")")" "$status"
    any=1
  done
  ((any)) || printf '  无可读取的 DRM 连接器。\n'
  printf 'Xorg（X11）：'
  if hdm_installed xserver-xorg-core; then printf '已安装'
  else printf '未安装'; fi
  if pgrep -x Xorg >/dev/null 2>&1; then printf '，正在运行\n'
  else printf '，未运行\n'; fi
  printf 'LightDM：%s；GDM3：%s\n' "$(hdm_service_state lightdm)" "$(hdm_service_state gdm3)"
  printf 'RustDesk：%s（不代表画面能被捕获）\n' "$(hdm_service_state rustdesk)"
  if declare -F hdm_session_candidates >/dev/null; then
    if entries=$(hdm_session_candidates); then
      if [[ -n $entries ]]; then
        while IFS= read -r _; do ((count+=1)); done <<< "$entries"
      fi
      printf '已登录图形用户会话：%s（SSH/TTY 与 Greeter 不计入）\n' "$count"
    else
      printf '已登录图形用户会话：待确认（扫描不完整）\n'
    fi
  else
    printf '活动图形用户会话：%s\n' "$(hdm_env_active_session)"
  fi
  printf '可选显示工具：Dummy 包 %s；Xvfb 包 %s\n' "$(hdm_pkg_version xserver-xorg-video-dummy)" "$(hdm_pkg_version xvfb)"
  printf 'HDM Dummy 配置：'
  [[ -f /etc/X11/xorg.conf.d/20-hdm-dummy.conf ]] && printf '存在\n' || printf '未配置\n'
  printf 'Xvfb 服务：%s；VKMS 模块：' "$(hdm_service_state hdm-xvfb)"
  if lsmod 2>/dev/null | grep -q '^vkms '; then printf '已加载\n'
  else printf '未加载或无法查看\n'; fi
  if hdm_has xrandr && [[ -n $(printenv DISPLAY 2>/dev/null) ]]; then
    xrandr --current 2>&1 | head -20 || :
  else
    printf 'SSH shell 没有 DISPLAY 不能证明图形输出失败；需要检查 LightDM、Xorg 和远端画面。\n'
  fi
}

hdm_display_res_validate() { [[ ${1:-} =~ ^(1280x720|1600x900|1920x1080|2560x1440)$ ]]; }
hdm_display_select_res() {
  local choice value
  printf '%s\n' '1. 1280x720' '2. 1600x900' '3. 1920x1080（推荐）' '4. 2560x1440'
  hdm_prompt '请输入分辨率编号：' choice || return 1
  case "$choice" in 1) value=1280x720;; 2) value=1600x900;; 3) value=1920x1080;; 4) value=2560x1440;; *) hdm_warn '尚不支持该分辨率；避免生成不可用的 Xorg Modeline。'; return 1;; esac
  hdm_setting HDM_DEFAULT_RESOLUTION "$value" && hdm_info "分辨率选择为 $value"
}
hdm_display_dummy_render() {
  local resolution=$1 mode
  hdm_display_res_validate "$resolution" || return 1
  case "$resolution" in
    1280x720)  mode='74.50 1280 1344 1472 1664 720 723 728 748 -hsync +vsync';;
    1600x900)  mode='118.25 1600 1696 1856 2112 900 903 908 934 -hsync +vsync';;
    1920x1080) mode='173.00 1920 2048 2248 2576 1080 1083 1088 1120 -hsync +vsync';;
    2560x1440) mode='241.50 2560 2608 2640 2720 1440 1443 1448 1481 +hsync -vsync';;
  esac
  cat <<CONF
# Managed by HDM. Backups in /var/lib/hdm/backups. Xorg Dummy without a physical monitor.
Section "Device"
    Identifier "HDM Dummy Device"
    Driver "dummy"
    VideoRam 256000
EndSection
Section "Monitor"
    Identifier "HDM Dummy Monitor"
    HorizSync 28.0-90.0
    VertRefresh 48.0-76.0
    Modeline "${resolution}_60.00" ${mode}
    Option "PreferredMode" "${resolution}_60.00"
EndSection
Section "Screen"
    Identifier "HDM Dummy Screen"
    Device "HDM Dummy Device"
    Monitor "HDM Dummy Monitor"
    DefaultDepth 24
    SubSection "Display"
        Depth 24
        Modes "${resolution}_60.00"
    EndSubSection
EndSection
Section "ServerLayout"
    Identifier "HDM Dummy Layout"
    Screen 0 "HDM Dummy Screen"
EndSection
CONF
}
hdm_display_dummy_config() {
  hdm_root && hdm_guard_platform || return 1
  if hdm_gnome_wayland_only; then
    hdm_warn '当前 GNOME 为 Wayland-only：Xorg Dummy 全局配置不会提供 GNOME Wayland 虚拟显示。'
    hdm_warn '可独立测试 Xorg Dummy，但不会自动重启 GDM3 或宣称 RustDesk 画面可用。'
  fi
  hdm_installed xserver-xorg-video-dummy || { hdm_error '请先安装 Xorg Dummy 软件包'; return 1; }
  local target=/etc/X11/xorg.conf.d/20-hdm-dummy.conf tmp
  hdm_display_dummy_render "$HDM_DEFAULT_RESOLUTION" || return 1
  # Never overwrite an unrecognized, manually authored file at our target path.
  if [[ -e $target ]] && ! grep -Fq 'Managed by HDM' "$target"; then
    hdm_error '目标配置不是 HDM 创建的文件，拒绝覆盖；请手动检查冲突。'; return 1
  fi
  if [[ ${HDM_QUICK_APPROVED:-0} != 1 ]]; then
    hdm_danger '会创建 Xorg Dummy 全局配置，可能改变 GDM/已有显示器。请确保保留 SSH 和云控制台恢复入口。' || return 2
  fi
  if [[ ! -e $HDM_STATE/pending-rollback ]]; then
    hdm_snapshot_create "$target" /etc/gdm3/custom.conf || return 1
    hdm_recovery_arm "$HDM_LAST_SNAPSHOT" || return 1
  fi
  mkdir -p /etc/X11/xorg.conf.d
  tmp=$(mktemp /etc/X11/xorg.conf.d/.hdm-dummy.XXXXXX) || return 1
  hdm_display_dummy_render "$HDM_DEFAULT_RESOLUTION" > "$tmp"
  chmod 644 "$tmp"
  mv -f -- "$tmp" "$target"
  hdm_info "写入 Dummy 配置：$target；分辨率 $HDM_DEFAULT_RESOLUTION。请先测试图形显示，再 sudo hdm --confirm-display。"
  hdm_info '不自动重启 GDM3/系统，避免断开当前远程操作。'
}
hdm_display_install_dummy() {
  hdm_root && hdm_guard_platform || return 1
  hdm_pkg_install xserver-xorg-video-dummy xserver-xorg-core || return 1
  hdm_display_dummy_config
}
# Experimental Xvfb is a separate display server; it is not GDM3's login screen.
hdm_xvfb_render() {
  local number=${HDM_XVFB_DISPLAY:-99} resolution=${HDM_XVFB_RESOLUTION:-1920x1080} depth=${HDM_XVFB_DEPTH:-24}
  [[ $number =~ ^(9[0-9]|1[0-9][0-9])$ ]] || return 1
  hdm_display_res_validate "$resolution" || return 1
  [[ $depth =~ ^(16|24|32)$ ]] || return 1
  cat <<CONF
[Unit]
Description=HDM isolated Xvfb display :$number (not GDM or GNOME login)
After=network.target
[Service]
Type=simple
ExecStart=/usr/bin/Xvfb :$number -screen 0 ${resolution}x${depth} -nolisten tcp
Restart=on-failure
RestartSec=2
[Install]
WantedBy=multi-user.target
CONF
}
hdm_xvfb_set_display() {
  local val
  hdm_prompt 'Xvfb DISPLAY 编号（90-199，输入数字，不含冒号）：' val || return 1
  hdm_setting HDM_XVFB_DISPLAY "$val" || return 1
  hdm_info "已保存 Xvfb 显示编号 :$val（需重新生成服务配置后生效）。"
}
hdm_xvfb_set_resolution() {
  local choice val
  printf '%s\n' '1. 1280x720' '2. 1600x900' '3. 1920x1080' '4. 2560x1440'
  hdm_prompt '选择 Xvfb 分辨率：' choice || return 1
  case "$choice" in 1) val=1280x720;; 2) val=1600x900;; 3) val=1920x1080;; 4) val=2560x1440;; *) return 1;; esac
  hdm_setting HDM_XVFB_RESOLUTION "$val" && hdm_info "已保存 $val（重新生成服务后生效）。"
}
hdm_xvfb_set_depth() {
  local val
  hdm_prompt 'Xvfb 色深（16、24 或 32，默认24）：' val || return 1
  hdm_setting HDM_XVFB_DEPTH "$val" && hdm_info '色深已保存，需重新生成服务。'
}
hdm_xvfb_configure() {
  hdm_root && hdm_guard_platform || return 1
  hdm_installed xvfb || { hdm_error '请先安装 Xvfb 软件包'; return 1; }
  local path=/etc/systemd/system/hdm-xvfb.service n=${HDM_XVFB_DISPLAY:-99} tmp
  # Do not silently replace a non-HDM X server on the requested display.
  if [[ -S /tmp/.X11-unix/X${n} ]] && [[ $(hdm_service_state hdm-xvfb) != active ]]; then
    hdm_error "DISPLAY :$n 已被其他显示服务占用"; return 1
  fi
  if [[ -e $path ]] && ! grep -q '^Description=HDM isolated Xvfb' "$path"; then
    hdm_error '现有 hdm-xvfb.service 并非 HDM 生成的配置，拒绝覆盖'; return 1
  fi
  hdm_xvfb_render || return 1
  hdm_danger '写入独立 Xvfb systemd 服务；不保证能与 GNOME/RustDesk 配合。继续？' || return 2
  hdm_snapshot_create "$path" || return 1
  tmp=$(mktemp /etc/systemd/system/.hdm-xvfb.XXXXXX) || return 1
  hdm_xvfb_render > "$tmp" || { rm -f "$tmp"; return 1; }
  chmod 644 "$tmp"; mv -f -- "$tmp" "$path"
  systemctl daemon-reload
  hdm_info 'Xvfb 服务已配置，但未启用。可通过 2.5 服务管理菜单自行启动。'
}
hdm_xvfb_verify() {
  local n=${HDM_XVFB_DISPLAY:-99}
  printf 'Xvfb 软件包：%s\n' "$(hdm_pkg_version xvfb)"
  printf 'hdm-xvfb.service：%s\n' "$(hdm_service_state hdm-xvfb)"
  if [[ -S /tmp/.X11-unix/X${n} ]]; then
    printf '[存在] X11 Unix socket :%s\n' "$n"
    if hdm_has xdpyinfo; then
      timeout 5 xdpyinfo -display ":$n" 2>&1 | grep -E 'dimensions:|depth of root window:' || hdm_warn '无法访问 Xvfb；可能是 X11 授权或服务问题。'
    fi
  else printf '[未检测到] X11 Unix socket :%s\n' "$n"; fi
  printf '[待人工验证] GNOME 会话 / RustDesk 画面是否可用\n'
}
hdm_display_install_xvfb() {
  hdm_warn 'Xvfb 是独立显示服务，不会直接替代 GNOME/GDM3 的图形登录。'
  if hdm_container_mode; then
    hdm_pkg_install xvfb x11-utils xauth dbus dbus-x11 mesa-utils libgl1-mesa-dri || return 1
    hdm_info '虚拟显示已安装；从菜单 5 → 2 启动独立桌面，无需 systemd。'
    return 0
  fi
  hdm_pkg_install xvfb x11-utils || return 1
  hdm_xvfb_configure
}
hdm_display_vkms_check() {
  printf '内核：%s\n' "$(uname -r)"
  if modinfo vkms >/dev/null 2>&1; then printf 'VKMS 模块：内核包含\n'; else printf 'VKMS 模块：不可用（请勿盲目编译未知模块）\n'; return 1; fi
}
hdm_display_vkms_load() {
  hdm_root && hdm_guard_platform || return 1
  hdm_display_vkms_check || return 1
  hdm_danger '加载 VKMS 内核模块（可能影响图形设备选择）？' || return 0
  modprobe vkms && hdm_info 'VKMS 内核模块已加载。此时未验证 GNOME / RustDesk 捕获。'
}
hdm_display_vkms_persist() {
  hdm_display_vkms_check || return 1
  hdm_danger '让 VKMS 内核模块在开机时自动加载？' || return 0
  hdm_snapshot_create /etc/modules-load.d/hdm-vkms.conf || return 1
  printf 'vkms\n' > /etc/modules-load.d/hdm-vkms.conf
  chmod 644 /etc/modules-load.d/hdm-vkms.conf
}
hdm_display_vkms_unset() {
  hdm_danger '移除 HDM VKMS 自启配置，不会卸载系统内核？' || return 0
  rm -f /etc/modules-load.d/hdm-vkms.conf
  hdm_info 'VKMS 自启配置已删除。当前已加载的模块未强制移除。'
}
hdm_display_change_res() {
  hdm_display_select_res || return 1
  if [[ -f /etc/X11/xorg.conf.d/20-hdm-dummy.conf ]]; then hdm_display_dummy_config; else hdm_info '已保存下次 Dummy 安装使用的分辨率。'; fi
}
# Never delete a custom file with an HDM-looking name or a symlink.
hdm_display_owned_dummy_config() {
  [[ -f $1 && ! -L $1 ]] && grep -Fq 'Managed by HDM' "$1"
}
hdm_display_remove_config() {
  local path=/etc/X11/xorg.conf.d/20-hdm-dummy.conf
  hdm_root && hdm_guard_platform || return 1
  if [[ ! -e $path && ! -L $path ]]; then
    printf '[无需清理] 本机不存在 HDM Dummy 配置。\n'
    return 0
  fi
  if ! hdm_display_owned_dummy_config "$path"; then
    hdm_warn '拒绝删除：目标不是可验证的 HDM 自建 Dummy 配置，或是符号链接。'
    return 2
  fi
  hdm_danger '删除 HDM 自建 Dummy 配置（可能造成远程黑屏）？' || return 2
  hdm_snapshot_create "$path" || return 1
  hdm_recovery_arm "$HDM_LAST_SNAPSHOT" || return 1
  rm -f -- "$path" || return 1
  hdm_info '仅清理 HDM Dummy 配置，未删除系统驱动软件包。'
}
hdm_display_current_package() {
  if [[ -f /etc/X11/xorg.conf.d/20-hdm-dummy.conf ]]; then printf 'xserver-xorg-video-dummy'; elif hdm_installed xvfb; then printf 'xvfb'; else printf ''; fi
}

hdm_display_compare() {
  cat <<'END_DISPLAY'
显示方式    典型额外内存*   用途                       注意
Xorg Dummy  40–200 MB       X11 虚拟显示、部分旧版 GNOME  不等于 Wayland 显示
Xvfb        20–120 MB       独立 X11 虚拟帧缓冲         不自动成为 GDM 登录屏幕
VKMS        依合成器与分辨率  DRM/KMS 虚拟显示驱动         需要内核支持及会话适配

* 仅粗略估算。1920×1080 RGBA 帧缓冲约 8 MiB/帧；多缓冲、
  合成器与远控编码会显著增加实际占用。
必须根据桌面协议、内核 DRM、GPU/软件渲染及真实会话选择。
END_DISPLAY
}

# Individual menu actions must report the data their labels promise.
hdm_display_packages_report() {
  hdm_show '显示驱动与软件包版本'
  for package in xserver-xorg-core xserver-xorg-video-dummy xvfb; do
    printf '%-30s %s\n' "$package" "$(hdm_pkg_version "$package")"
  done
  printf 'VKMS 内核模块：'
  if command -v lsmod >/dev/null 2>&1 && lsmod 2>/dev/null | grep -q '^vkms '; then printf '已加载\n'; else printf '未加载\n'; fi
}
hdm_display_session_report() {
  hdm_show '显示服务与图形会话'
  printf 'GDM3：%s\n' "$(hdm_service_state gdm3)"
  printf 'Xvfb：%s\n' "$(hdm_service_state hdm-xvfb)"
  printf 'DRM 连接：%s\n' "$(hdm_env_drm_label "$(hdm_env_drm_state)")"
  printf '活动图形用户会话：%s\n' "$(hdm_env_active_session)"
  for socket in /tmp/.X11-unix/X0 /tmp/.X11-unix/X1 /tmp/.X11-unix/X99; do
    [[ ! -S "$socket" ]] || printf 'X11 socket：%s\n' "$socket"
  done
  printf 'DRM 连接状态与图形会话是独立检查；有 DRM 输出不代表桌面正在运行。\n'
}
hdm_display_modes_report() {
  hdm_show '当前分辨率与显示日志'
  if [[ -n ${DISPLAY:-} ]] && command -v xrandr >/dev/null 2>&1; then
    timeout 5 xrandr --current 2>&1 | head -32 || :
  else
    printf '当前终端没有可用 X11 DISPLAY；不猜测实际分辨率。\n'
  fi
  if command -v journalctl >/dev/null 2>&1; then
    journalctl -b -u hdm-xvfb -u gdm3 --no-pager -n 35 2>/dev/null || :
  fi
}
