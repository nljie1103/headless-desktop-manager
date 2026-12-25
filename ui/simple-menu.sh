#!/usr/bin/env bash

hdm_simple_menu_confirm() {
  local answer
  printf '确认执行？[y/N] '
  IFS= read -r answer || return 1
  [[ $answer == y || $answer == Y ]]
}

hdm_simple_menu() {
  local choice rc=0
  while :; do
    printf '\n'
    printf 'HDM Headless Desktop Manager\n'
    printf '管理菜单\n'
    printf '版本 v%s · 系统管理中心\n' "$HDM_VERSION"
    printf '\n'
    printf '1. 安装 HDM\n'
    printf '2. 更新 HDM\n'
    printf '3. 控制台配置\n'
    printf '4. 卸载 HDM\n'
    printf '0. 退出\n'
    printf '\n'
    printf '请选择 > '
    IFS= read -r choice || return 0
    case "$choice" in
      1)
        if [[ $EUID -ne 0 && ${HDM_MENU_TEST_MODE:-0} != 1 ]]; then
          hdm_warn '安装需要 root 权限，请使用 sudo hdm。'
          rc=1
        elif ! hdm_simple_menu_confirm; then
          printf '已取消。\n'
          continue
        elif [[ -x $HDM_ROOT/install.sh ]]; then
          HDM_NO_AUTO_MENU=1 bash "$HDM_ROOT/install.sh" --local --install-now || rc=$?
        else
          hdm_warn '安装器不存在，请重新下载 HDM 安装包。'
          rc=1
        fi
        ;;
      2)
        if [[ $EUID -ne 0 && ${HDM_MENU_TEST_MODE:-0} != 1 ]]; then
          hdm_warn '更新需要 root 权限，请使用 sudo hdm。'
          rc=1
        elif ! hdm_simple_menu_confirm; then
          printf '已取消。\n'
          continue
        else
          HDM_QUICK_APPROVED=1 hdm_update_install latest || rc=$?
          if ((rc == 0)); then
            local active_root
            active_root=$(readlink -f -- "${HDM_UPDATE_BASE:-/opt/hdm}/current" 2>/dev/null) || active_root=''
            if [[ -n $active_root && -f $active_root/hdm.sh ]]; then
              if [[ ! -f /etc/systemd/system/hdm-web.service && -x $active_root/web/install-console-service.sh && -d /run/systemd/system ]]; then
                if ! bash "$active_root/web/install-console-service.sh"; then
                  rc=1
                  hdm_warn 'HDM 核心已更新，但 Web 控制台服务更新或健康检查失败；请检查 systemctl status hdm-web.service。'
                fi
              fi
              if ((rc == 0)) && [[ $active_root != "$HDM_ROOT" ]]; then exec bash "$active_root/hdm.sh"; fi
            fi
          fi
        fi
        ;;
      3)
        hdm_console_config
        rc=$?
        ;;
      4)
        if [[ $EUID -ne 0 && ${HDM_MENU_TEST_MODE:-0} != 1 ]]; then
          hdm_warn '卸载需要 root 权限，请使用 sudo hdm。'
          rc=1
        else
          HDM_QUICK_APPROVED=1 hdm_v2_uninstall || rc=$?
          [[ ${HDM_UNINSTALLED:-0} == 1 ]] && return 0
        fi
        ;;
      0|q|Q) return 0 ;;
      *) printf '无效选项。\n' ;;
    esac
    if ((rc != 0)); then
      printf '操作未完成（退出码 %s）。\n' "$rc"
    fi
    rc=0
  done
}

hdm_console_config() {
  if [[ $EUID -ne 0 ]]; then
    hdm_warn '控制台配置需要 root 权限，请使用 sudo hdm。'
    return 1
  fi
  if [[ ! -f /etc/systemd/system/hdm-web.service ]]; then
    hdm_warn 'Web 控制台服务尚未安装，请先完成 HDM 安装。'
    return 1
  fi
  if [[ ! -f $HDM_ROOT/web/console-admin.py ]]; then
    hdm_warn '控制台配置程序不存在，请先更新 HDM。'
    return 1
  fi
  python3 "$HDM_ROOT/web/console-admin.py"
}
