#!/usr/bin/env bash
hdm_server_run() {
  hdm_root && hdm_guard_platform || return 1
  if [[ ${HDM_DRY_RUN:-0} == 1 ]]; then
    printf '[DRY RUN] RustDesk Server'; printf ' %q' "$@"; printf '\n'; return 0
  fi
  python3 "$HDM_ROOT/modules/server/server.py" "$@"
}
hdm_server_deploy() {
  hdm_root || return 1
  local host port
  printf '%s\n' 'RustDesk Server OSS：官方 hbbs / hbbr Docker 镜像；不需要桌面或客户端。' '将监听 IPv4 公网/局域网地址；只映射基础端口，不修改防火墙或云安全组。'
  hdm_prompt '客户端可访问的服务器 IP / 域名（不带端口）：' host || return 2
  hdm_prompt 'ID 端口 [21116]：' port || return 2
  port=${port:-21116}
  [[ $port =~ ^[0-9]{4,5}$ ]] && ((10#$port >= 1025 && 10#$port <= 65532)) || { hdm_warn '端口无效'; return 2; }
  hdm_danger "部署独立服务端，监听 TCP $((10#$port-1))、$((10#$port))、$((10#$port+1)) 和 UDP $((10#$port))？" || return 2
  if ! hdm_has docker; then
    [[ $(hdm_type) == apt ]] && ! hdm_container_mode || { hdm_warn '请先准备可用的本地 Docker 服务。'; return 2; }
    hdm_confirm '未安装 Docker，通过系统 APT 安装 docker.io？' || return 2
    hdm_pkg_install docker.io || return 1
  fi
  hdm_server_run deploy --host "$host" --port "$port"
}
hdm_server_action() {
  case "$1" in
    deploy) hdm_server_deploy;;
    status|client|logs) hdm_server_run "$1";;
    start) hdm_server_run start;;
    stop|restart|update|backup|uninstall)
      hdm_danger '此操作可能中断服务端连接；保留密钥和数据库，继续？' || return 2
      hdm_server_run "$1";;
    *) return 2;;
  esac
}
