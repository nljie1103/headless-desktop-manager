#!/usr/bin/env bash
hdm_container_run() {
  hdm_root || return 1
  if ! hdm_container_mode; then hdm_warn '当前为 systemd 模式，使用原有服务管理菜单。'; return 2; fi
  if [[ ${HDM_DRY_RUN:-0} == 1 && $1 != status ]]; then printf "[DRY RUN] container"; printf " %q" "$@"; printf "\n"; return 0; fi
  python3 "$HDM_ROOT/modules/container/runtime.py" "$@"
}
hdm_container_prepare() {
  hdm_root || return 1
  local selected desktop
  printf '%s\n' '无 systemd：启动独立 X11 桌面，不创建 GDM/LightDM 登录界面。' '1. GNOME（X11）' '2. XFCE' '3. MATE'
  hdm_prompt '选择桌面：' selected || return 2
  case "$selected" in
    1) desktop=gnome; if hdm_gnome_wayland_only; then hdm_warn 'GNOME Wayland-only 不支持此 X11 实验路径。'; return 2; fi;;
    2) desktop=xfce;;
    3) desktop=mate;;
    *) return 2;;
  esac
  hdm_danger '启动 HDM 专用非 root 桌面账户及虚拟显示；不修改平台 Supervisor，继续？' || return 2
  hdm_container_run start --desktop "$desktop" --display "$HDM_XVFB_DISPLAY" --resolution "$HDM_XVFB_RESOLUTION" --depth "$HDM_XVFB_DEPTH"
}
hdm_container_stop() {
  hdm_danger '结束 HDM 自己的桌面和 RustDesk 会话？' || return 2
  hdm_container_run stop
}
hdm_container_rustdesk_service() {
  case "$1" in
    start) hdm_container_run rustdesk-start;;
    stop|restart)
      hdm_danger '可能中断当前 RustDesk 会话，继续？' || return 2
      hdm_container_run rustdesk-stop || return $?
      if [[ $1 == restart ]]; then hdm_container_run rustdesk-start; fi;;
    enable|disable) hdm_warn '无 systemd 模式不承诺平台实例重启恢复；不修改宿主服务。'; return 2;;
    *) return 2;;
  esac
}

hdm_container_resolution() {
  local value
  case "$1" in
    1.2.1) value=1280x720;; 1.2.2) value=1600x900;;
    1.2.3) value=1920x1080;; 1.2.4) value=2560x1440;;
    1.2.5) hdm_prompt '分辨率（1280x720/1600x900/1920x1080/2560x1440）：' value || return 2;;
    1.2.6) value=1920x1080;; *) return 2;;
  esac
  hdm_setting HDM_XVFB_RESOLUTION "$value" || return 1
  hdm_info "Xvfb 分辨率已保存：$value；下次启动独立会话时生效。"
}

hdm_container_resolution() {
  local value
  case "$1" in
    1.2.1) value=1280x720;; 1.2.2) value=1600x900;;
    1.2.3) value=1920x1080;; 1.2.4) value=2560x1440;;
    1.2.5) hdm_prompt '分辨率（1280x720/1600x900/1920x1080/2560x1440）：' value || return 2;;
    1.2.6) value=1920x1080;; *) return 2;;
  esac
  hdm_setting HDM_XVFB_RESOLUTION "$value" || return 1
  hdm_info "Xvfb 分辨率已保存：$value；下次启动独立会话时生效。"
}

hdm_container_resolution() {
  local value
  case "$1" in
    1.2.1) value=1280x720;; 1.2.2) value=1600x900;;
    1.2.3) value=1920x1080;; 1.2.4) value=2560x1440;;
    1.2.5) hdm_prompt '分辨率（1280x720/1600x900/1920x1080/2560x1440）：' value || return 2;;
    1.2.6) value=1920x1080;; *) return 2;;
  esac
  hdm_setting HDM_XVFB_RESOLUTION "$value" || return 1
  hdm_info "Xvfb 分辨率已保存：$value；下次启动独立会话时生效。"
}

hdm_container_resolution() {
  local value
  case "$1" in
    1.2.1) value=1280x720;; 1.2.2) value=1600x900;;
    1.2.3) value=1920x1080;; 1.2.4) value=2560x1440;;
    1.2.5) hdm_prompt '分辨率（1280x720/1600x900/1920x1080/2560x1440）：' value || return 2;;
    1.2.6) value=1920x1080;; *) return 2;;
  esac
  hdm_setting HDM_XVFB_RESOLUTION "$value" || return 1
  hdm_info "Xvfb 分辨率已保存：$value；下次启动独立会话时生效。"
}
