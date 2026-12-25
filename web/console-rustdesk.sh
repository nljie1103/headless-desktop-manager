#!/usr/bin/env bash
# HDM fixed RustDesk actions
set -uo pipefail
cd /opt/hdm/current || exit 1
for module in core/common.sh core/environment.sh core/operation.sh core/backup.sh core/packages.sh core/downloader.sh modules/container/container.sh modules/rustdesk/rustdesk.sh; do
  source "./$module" || exit 1
done
hdm_init || exit 1
export HDM_QUICK_APPROVED=1
unset SUDO_USER
# Only use the user profile of the unique active local graphical session.
mapfile -t sessions < <(loginctl list-sessions --no-legend | awk '{print $1}')
users=()
for sid in "${sessions[@]}"; do
  props=$(loginctl show-session "$sid" -p Active -p Remote -p Class -p Type -p Name 2>/dev/null) || continue
  grep -qx Active=yes <<<"$props" && grep -qx Remote=no <<<"$props" && grep -Eq '^Class=(user|user-early)$' <<<"$props" && grep -Eq '^Type=(x11|wayland)$' <<<"$props" || continue
  users+=("$(sed -n 's/^Name=//p' <<<"$props")")
done
if ((${#users[@]}==1)); then export SUDO_USER="${users[0]}"; fi
case "$1" in
  install) hdm_rustdesk_install_online official-latest ;;
  servers)
    IFS= read -r id && IFS= read -r relay && IFS= read -r key || exit 1
    hdm_rustdesk_draft_set id "$id" && hdm_rustdesk_draft_set relay "$relay" &&
      hdm_rustdesk_draft_set key "$key" && hdm_rustdesk_draft_apply ;;
  permission)
    (("${#users[@]}" <= 1)) || exit 1
    IFS= read -r flag && IFS= read -r value || exit 1
    hdm_rustdesk_permissions_apply toggle N "$flag" "$value" ;;
  password) hdm_rustdesk_password ;;
  *) exit 2 ;;
esac
