#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "$0")/../.." && pwd)
source "$ROOT/core/common.sh"
source "$ROOT/modules/rustdesk/rustdesk.sh"
source "$ROOT/ui/actions_v2.sh"
source "$ROOT/ui/menu.sh"
hdm_container_mode() { return 1; }
hdm_rustdesk_permissions_apply() { printf 'APPLY:%s\n' "$*"; }
hdm_rustdesk_permissions_show() { printf 'SHOW\n'; }
hdm_rustdesk_permission_report() { printf 'DIAG\n'; }
hdm_rustdesk_install_xfce_polkit() { printf 'POLKIT\n'; }
flags=(enable-keyboard enable-clipboard enable-file-transfer enable-audio enable-tunnel enable-remote-restart enable-record-session allow-remote-config-modification)
for i in "${!flags[@]}"; do
  id="6.11.$((i+5))"
  output=$(printf '1\n' | hdm_menu_execute "$id")
  [[ $output == *"APPLY:toggle N ${flags[i]} Y"* ]]
  output=$(printf '2\n' | hdm_menu_execute "$id")
  [[ $output == *"APPLY:toggle N ${flags[i]} N"* ]]
  output=$(printf '0\n' | hdm_menu_execute "$id")
  [[ $output != *APPLY:* ]]
done
[[ $(hdm_menu_execute 6.11.1) == 'APPLY:custom N' ]]
[[ $(hdm_menu_execute 6.11.2) == 'APPLY:full N' ]]
[[ $(hdm_menu_execute 6.11.3) == 'APPLY:view N' ]]
[[ $(hdm_menu_execute 6.11.4) == SHOW ]]
[[ $(hdm_menu_execute 6.11.13) == DIAG ]]
[[ $(hdm_menu_execute 6.11.14) == POLKIT ]]
hdm_container_mode() { return 0; }
rc=0
output=$(printf '1\n' | hdm_menu_execute 6.11.5) || rc=$?
[[ $rc == 2 && $output != *APPLY:* ]]
echo 'PASS direct permission routing, both values, cancellation, presets, diagnostics and container guard'
