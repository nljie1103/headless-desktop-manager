#!/usr/bin/env bash
hdm_server_run() {
  hdm_root && hdm_guard_platform || return 1
  if [[ ${HDM_DRY_RUN:-0} == 1 ]]; then
    printf '[DRY RUN] RustDesk Server'; printf ' %q' "$@"; printf '\n'; return 0
  fi
  python3 "$HDM_ROOT/modules/server/server.py" "$@"
}
hdm_server_input_check() {
  # These three subcommands are read-only and do not require Docker.
  if [[ $1 == detect-host ]]; then
    timeout 10 python3 "$HDM_ROOT/modules/server/server.py" "$@"
  else
    python3 "$HDM_ROOT/modules/server/server.py" "$@"
  fi
}
hdm_server_docker_ready() {
  timeout 10 docker --host unix:///var/run/docker.sock info --format '{{.ServerVersion}}' >/dev/null 2>&1
}
hdm_server_prepare_docker() {
  local installed_now=0
  if ! hdm_has docker; then
    [[ $(hdm_type) == apt ]] && ! hdm_container_mode || {
      hdm_warn '当前系统无法自动安装 Docker，请先准备可用的本地 Docker 服务。'; return 2;
    }
    hdm_info '未安装 Docker，将通过系统 APT 自动安装 docker.io。'
    local HDM_MENU_SELECTED=1 HDM_SOURCE_POLICY=system-only
    hdm_pkg_install docker.io || return $?
    installed_now=1
  fi
  if [[ ${HDM_DRY_RUN:-0} == 1 ]]; then
    printf '[DRY RUN] 检查并启动本地 Docker（如需要）\n'
    return 0
  fi
  if ! hdm_server_docker_ready; then
    if hdm_container_mode; then
      hdm_warn '无 systemd 模式下本地 Docker 不可用；请先启动可用的本地 Docker 服务。'
      return 2
    fi
    hdm_info '本地 Docker 未就绪，尝试启动 docker.service（不重启运行中的服务）。'
    hdm_run_quiet '启动 Docker' systemctl start docker.service || return $?
  fi
  hdm_server_docker_ready || { hdm_error '本地 Docker 服务仍不可用；请检查 docker.service 日志。'; return 1; }
  if ((installed_now)); then
    hdm_run_quiet '启用新安装 Docker 的开机自启' systemctl enable docker.service || hdm_warn 'Docker 自启设置失败；请手动检查。'
  elif ! hdm_container_mode && ! systemctl is-enabled --quiet docker.service 2>/dev/null; then
    hdm_warn '现有 Docker 未设置开机自启；保留原设置，系统重启后服务端可能无法自动恢复。'
  fi
  hdm_info '本地 Docker 已就绪。'
}
hdm_server_deploy() {
  hdm_root && hdm_guard_platform || return 1
  local host port relay default_host='' normalized rc
  printf '%s\n' 'RustDesk Server OSS：官方 hbbs / hbbr Docker 镜像；不需要桌面或客户端。' \
    '选择本菜单即授权部署；Ubuntu/Debian 标准系统缺少 Docker 时自动安装并启动。' \
    '将监听 IPv4 公网/局域网地址；只映射基础端口，不修改防火墙或云安全组。' \
    '输入 q 取消；默认地址检测优先使用本机公网 IPv4，否则向 api.ipify.org 查询出口 IPv4。'
  default_host=$(hdm_server_input_check detect-host) || default_host=''
  if [[ -n $default_host ]]; then
    printf '检测到 IPv4：%s（可能为 NAT 出口，不代表外部可入站）。\n' "$default_host"
  else
    printf '无法检测公网 IPv4，请手动填写客户端可访问的 IP 或域名。\n'
  fi
  while :; do
    hdm_prompt "客户端可访问的服务器 IP / 域名${default_host:+ [$default_host]}：" host || return 2
    [[ $host != q && $host != Q ]] || return 2
    host=${host:-$default_host}
    if normalized=$(hdm_server_input_check validate-host --host="$host"); then host=$normalized; break; fi
    hdm_warn '请重新输入合法的 IPv4 或域名（不带协议、端口），或输入 q 取消。'
  done
  while :; do
    hdm_prompt 'ID 服务器端口 [21116]：' port || return 2
    [[ $port != q && $port != Q ]] || return 2
    port=${port:-21116}
    if [[ ! $port =~ ^[0-9]{4,5}$ ]] || ((10#$port < 1025 || 10#$port > 65532)); then
      hdm_warn '端口必须为 1025–65532，请重新输入。'
      continue
    fi
    port=$((10#$port))
    while :; do
      hdm_prompt '中继服务器端口 [21117]：' relay || return 2
      [[ $relay != q && $relay != Q ]] || return 2
      relay=${relay:-21117}
      if [[ ! $relay =~ ^[0-9]{4,5}$ ]] || ((10#$relay < 1025 || 10#$relay > 65533)); then
        hdm_warn '中继端口必须为 1025–65533，请重新输入。'
        continue
      fi
      relay=$((10#$relay))
      if ((relay == port || relay == port-1)); then
        hdm_warn '中继 TCP 端口不得与 ID 或 NAT 检测端口重复。'
        continue
      fi
      break
    done
    rc=0
    hdm_server_input_check preflight --host="$host" --port="$port" --relay-port="$relay" || rc=$?
    case "$rc" in
      0) break;;
      3) hdm_warn '端口冲突，请重新选择 ID 和中继端口或输入 q 取消。';;
      *) return "$rc";;
    esac
  done
  printf '将部署服务端：%s:%s；TCP %s、%s、%s / UDP %s。\n' "$host" "$port" "$((port-1))" "$port" "$relay" "$port"
  hdm_server_prepare_docker || return $?
  hdm_server_run deploy --host "$host" --port "$port" --relay-port "$relay"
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
