#!/usr/bin/env bash
set -uo pipefail
HDM_ENTRY_ROOT="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd)"
# Only local installed scripts, no remote source, eval or arbitrary plugin execution.
for module in \
  core/common.sh core/environment.sh core/operation.sh core/backup.sh core/packages.sh core/downloader.sh \
  modules/container/container.sh modules/display/display.sh modules/desktop/desktop.sh modules/desktop/session.sh modules/rustdesk/rustdesk.sh modules/server/server.sh \
  modules/updater/updater.sh modules/diagnostics/diagnostics.sh modules/diagnostics/readiness.sh \
  modules/quick-install/quick-install.sh ui/actions.sh ui/remove_packages.sh ui/actions_v2.sh ui/menu.sh ui/simple-menu.sh; do
  # shellcheck disable=SC1090
  source "$HDM_ENTRY_ROOT/$module"
done
# Diagnostic and informational operations must be read-only, even when run as root.
case "${1:-}" in
  --help|-h|--version|--menu-tree|--self-test|--diagnose|--doctor|--doctor-json|--status-json|--resources-json|--software-json|--quick-status|--preflight|--rustdesk-permissions|--check-update|--server-status|--container-status|--session-status|--readiness|--chain|--chain-json)
    hdm_init readonly ;;
  *) hdm_init ;;
esac
# Always show the management menu before resuming an incomplete Web Console setup.

case "${1:-}" in
  --help|-h) cat <<'HELP'
Headless Desktop Manager (HDM)
  sudo hdm                      Interactive menu
  hdm --version                  Print version
  hdm --menu-tree                Print every menu path
  hdm --self-test                Local non-destructive basic check
  sudo hdm --sync-web            Synchronize the installed Web Console and verify its running version
  sudo hdm --diagnose            Read-only system check
  hdm --doctor                   Chinese read-only actionable diagnosis
  hdm --session-status           Check GNOME/GDM3 user graphical session
  sudo hdm --session-start       Start GDM3 once and verify service and user session
  sudo hdm --session-repair      Check DRM/VKMS and try to restore a graphical login
  sudo hdm --export-diagnostics Export full HDM/APT/journal diagnostic bundle
  hdm --preflight                Detect installed desktop and usable display outputs
  sudo hdm --server-status       Inspect managed RustDesk OSS server
  hdm --container-status         Inspect HDM-managed no-systemd session (root)
  hdm --readiness                Show installed, missing and unconfigured components
  hdm --chain                    Seven-stage local desktop dependency diagram
  hdm --chain-json               Seven-stage machine-readable status (includes device ID)
  hdm --rustdesk-permissions     Read-only privileged settings / service diagnosis
  hdm --doctor-json              Sanitized diagnosis JSON
  sudo hdm --quick-status        Read-only resumable install progress
  sudo hdm --quick-resume        Resume missing/failed install steps (confirms safety)
  hdm --status-json              Read-only machine-readable health report
  hdm --resources-json           Fast live CPU, memory, disk and network snapshot
  hdm --software-json            Read-only installed packages and desktop applications
  hdm --check-update             Check GitHub Releases and main preview branch
  sudo hdm --update-main         Update manager from pinned GitHub main commit
  sudo hdm --confirm-display     Confirm new Xorg/GDM config, cancel recovery timer
  sudo hdm --rollback-pending    Apply pending config restoration (systemd recovery)
HELP
    exit 0;;
  --version) printf 'HDM %s\n' "$HDM_VERSION"; exit 0;;
  --menu-tree) hdm_menu_tree; exit 0;;
  --self-test) hdm_update_integrity && python3 "$HDM_ROOT/scripts/verify-menus.py"; exit $?;;
  --diagnose) hdm_diag_full; exit 0;;
  --server-status) hdm_server_run status; exit $?;;
  --container-status) hdm_container_run status; exit $?;;
  --session-status) hdm_session_report; exit $?;;
  --session-start) hdm_session_start_gdm; exit $?;;
  --session-repair) hdm_session_repair; exit $?;;
  --export-diagnostics) hdm_diag_export_full; exit $?;;
  --preflight) hdm_env_report; exit $?;;
  --readiness) hdm_readiness_report; exit $?;;
  --chain) python3 -B "$HDM_ROOT/modules/diagnostics/desktop_chain.py" --details --width "$(hdm_menu_terminal_cols)"; exit $?;;
  --chain-json) python3 -B "$HDM_ROOT/modules/diagnostics/desktop_chain.py" --json; exit $?;;
  --rustdesk-permissions) hdm_rustdesk_permission_report; exit $?;;
  --doctor) hdm_diag_doctor; exit $?;;
  --doctor-json) hdm_diag_doctor_json; exit $?;;
  --quick-status) hdm_quick_status; exit 0;;
  --quick-resume) hdm_quick_install; exit $?;;
  --status-json) hdm_diag_status_json; exit $?;;
  --resources-json) python3 -B "$HDM_ROOT/modules/diagnostics/resources_json.py"; exit $?;;
  --software-json) python3 -B "$HDM_ROOT/modules/diagnostics/software_json.py"; exit $?;;
  --check-update) hdm_update_check; exit $?;;
  --update-preview|--update-main) hdm_update_preview_install; exit $?;;
  --update-release)
    hdm_update_install latest
    update_rc=$?
    if ((update_rc == 0)); then
      active_root=$(readlink -f -- "${HDM_UPDATE_BASE:-/opt/hdm}/current" 2>/dev/null) || active_root=''
      if [[ -n $active_root && -f $active_root/hdm.sh ]]; then
        if [[ $(printenv HDM_UPDATE_LOCK_HELD 2>/dev/null || :) == 1 ]]; then
          exec bash "$active_root/hdm.sh"
        fi
      fi
    fi
    exit "$update_rc"
    ;;
  --uninstall) HDM_QUICK_APPROVED=1 hdm_v2_uninstall; exit $?;;
  --legacy-menu) hdm_menu root; exit $?;;
  --sync-web)
    hdm_root || exit 1
    [[ $HDM_ROOT == /opt/hdm/releases/* && $(readlink -f /opt/hdm/current) == "$HDM_ROOT" ]] || exit 1
    exec bash "$HDM_ROOT/web/install-console-service.sh"
    ;;
  --console-config) hdm_console_config; exit $?;;
  --confirm-display) hdm_recovery_confirm; exit $?;;
  --rollback-pending) hdm_recovery_rollback_pending; exit $?;;
  '')
    # The online updater switches to the new release by re-entering hdm.sh
    # with this inherited marker. Provision newly introduced fixed agents
    # before the updater restarts the Web service.
    if [[ $(printenv HDM_UPDATE_LOCK_HELD 2>/dev/null || :) == 1 ]] && getent passwd hdm-web >/dev/null 2>&1 && [[ -x $HDM_ROOT/web/install-system-agent.sh ]]; then
      # The Web service mounts /usr and /etc read-only. Run only the two
      # release-owned installers in fresh system units, with fixed arguments.
      [[ $HDM_ROOT == /opt/hdm/releases/* && $(readlink -f /opt/hdm/current) == "$HDM_ROOT" ]] || exit 1
      /usr/bin/systemd-run --quiet --pipe --wait --collect -- /usr/bin/bash "$HDM_ROOT/web/install-updater-agent.sh" hdm-web || exit $?
      /usr/bin/systemd-run --quiet --pipe --wait --collect -- /usr/bin/bash "$HDM_ROOT/web/install-system-agent.sh" hdm-web || exit $?
      exit 0
    fi
    # Pre-5.6.16 CLI updaters re-enter this menu immediately after switching
    # the release symlink, without restarting the old Web process.
    if [[ $EUID == 0 && $HDM_ROOT == /opt/hdm/releases/* && -f /etc/systemd/system/hdm-web.service &&
          $(readlink -f /opt/hdm/current) == "$HDM_ROOT" && -d /run/systemd/system ]]; then
      web_pid=$(systemctl show -p MainPID --value hdm-web.service 2>/dev/null || :)
      if [[ $web_pid =~ ^[1-9][0-9]*$ && $(readlink -f "/proc/$web_pid/cwd") != "$HDM_ROOT/web/backend" ]]; then
        hdm_warn "检测到网页仍在运行旧版，正在同步到 v$HDM_VERSION。"
        bash "$HDM_ROOT/web/install-console-service.sh" || exit 1
      fi
    fi
    hdm_simple_menu
    exit 0
    ;;
  *) printf '未知参数：%s\n' "$1" >&2; exit 2;;
esac
