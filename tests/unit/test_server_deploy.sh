#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "$0")/../.." && pwd)
source "$ROOT/core/common.sh"
source "$ROOT/modules/server/server.sh"
hdm_root() { return 0; }
hdm_guard_platform() { return 0; }
hdm_confirm() { echo 'unexpected confirm' >&2; return 99; }
hdm_danger() { echo 'unexpected danger' >&2; return 99; }
hdm_info() { printf '%s\n' "$*"; }
hdm_warn() { printf '%s\n' "$*"; }
hdm_error() { printf '%s\n' "$*" >&2; return 1; }
hdm_type() { echo apt; }
hdm_container_mode() { return 1; }
hdm_has() { [[ $1 == docker && $has_docker == yes ]]; }
hdm_pkg_install() { [[ $1 == docker.io && $HDM_MENU_SELECTED == 1 && $HDM_SOURCE_POLICY == system-only ]]; printf 'INSTALL docker.io\n'; }
hdm_server_docker_ready() { [[ $ready == yes ]]; }
hdm_run_quiet() {
  printf 'RUN %s\n' "$*"
  if [[ $* == *'systemctl start docker.service'* ]]; then ready=yes; fi
}
systemctl() { [[ $* == 'is-enabled --quiet docker.service' ]]; }
hdm_server_run() { printf 'DEPLOY:%s\n' "$*"; }
hdm_server_input_check() {
  case "$1" in
    detect-host) [[ -n $detected ]] && printf '%s\n' "$detected";;
    validate-host) case "$2" in --host=8.8.8.8|--host=rd.example.com) printf '%s\n' "${2#--host=}";; *) return 1;; esac;;
    preflight) [[ $3 != --port=21116 || $conflict == no ]] || return 3;;
    *) return 1;;
  esac
}
detected=8.8.8.8 has_docker=no ready=no conflict=no
output=$(printf '\n\n\n' | hdm_server_deploy)
[[ $output == *'INSTALL docker.io'* && $output == *'systemctl start docker.service'* && $output == *'systemctl enable docker.service'* && $output == *'DEPLOY:deploy --host 8.8.8.8 --port 21116 --relay-port 21117'* ]]
has_docker=yes ready=yes conflict=yes
output=$(printf 'rd.example.com\n\n\n32116\n43117\n' | hdm_server_deploy)
[[ $output == *'端口冲突'* && $output == *'DEPLOY:deploy --host rd.example.com --port 32116 --relay-port 43117'* && $output != *'INSTALL docker.io'* && $output != *'systemctl start'* ]]
conflict=no
output=$(printf 'rd.example.com\n32116\n32115\n32116\n70000\n\n' | hdm_server_deploy)
[[ $output == *'不得与 ID 或 NAT'* && $output == *'中继端口必须'* && $output == *'DEPLOY:deploy --host rd.example.com --port 32116 --relay-port 21117'* ]]
[[ $output != *WebSocket* && $output != *'[y/N]'* ]]
rc=0
output=$(printf 'rd.example.com\n\nq\n' | hdm_server_deploy) || rc=$?
[[ $rc == 2 && $output != *DEPLOY:* ]]
detected='' conflict=no
output=$(printf '\nrd.example.com\nbad\n\n\n' | hdm_server_deploy)
[[ $output == *'无法检测公网 IPv4'* && $output == *'端口必须'* && $output == *'DEPLOY:deploy --host rd.example.com --port 21116 --relay-port 21117'* ]]
rc=0
output=$(printf 'q\n' | hdm_server_deploy) || rc=$?
[[ $rc == 2 && $output != *DEPLOY:* && $output != *INSTALL* ]]
has_docker=no ready=no
hdm_container_mode() { return 0; }
rc=0
output=$(printf 'rd.example.com\n\n\n' | hdm_server_deploy) || rc=$?
[[ $rc == 2 && $output != *DEPLOY:* && $output != *INSTALL* ]]
has_docker=yes
rc=0
output=$(printf 'rd.example.com\n\n\n' | hdm_server_deploy) || rc=$?
[[ $rc == 2 && $output != *'systemctl start'* && $output != *DEPLOY:* ]]
echo 'PASS no extra confirmation, automatic Docker install/start, default address/port, retry, cancellation, container guard'
