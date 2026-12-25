#!/usr/bin/env bash
set -euo pipefail

[[ $EUID -eq 0 ]] || { echo "请使用 root 运行。" >&2; exit 1; }
UNIT=/etc/systemd/system/hdm-web.service
SUDOERS=/etc/sudoers.d/hdm-web-updater
HELPER=/usr/local/sbin/hdm-web-updater
SYSTEM_SUDOERS=/etc/sudoers.d/hdm-web-system
SYSTEM_HELPER=/usr/local/sbin/hdm-web-system
START=/usr/local/lib/hdm-web/start.sh
have_unit=0
[[ ! -e /var/lib/hdm-desktop-control/boot-backup.json ]] || { echo "请先在远程桌面恢复启动配置。" >&2; exit 1; }

# Preflight every managed file before stopping or removing anything.
if [[ -e $UNIT || -L $UNIT ]]; then
  [[ -f $UNIT && ! -L $UNIT ]] || { echo "拒绝处理非普通 hdm-web.service 文件。" >&2; exit 1; }
  [[ $(stat -c '%u' "$UNIT") == 0 ]] || { echo "hdm-web.service 不是 root 所有。" >&2; exit 1; }
  unit_mode=$(stat -c '%a' "$UNIT")
  (( (8#$unit_mode & 022) == 0 )) || { echo "hdm-web.service 允许非 root 写入，拒绝删除。" >&2; exit 1; }
  grep -Fqx 'Description=HDM Web Console' "$UNIT" || { echo "服务单元不是 HDM 管理的版本，拒绝删除。" >&2; exit 1; }
  grep -Fqx 'User=hdm-web' "$UNIT" || { echo "服务账户不匹配，拒绝删除服务单元。" >&2; exit 1; }
  grep -Fqx 'ExecStart=/usr/local/lib/hdm-web/start.sh' "$UNIT" || { echo "服务启动命令不匹配，拒绝删除服务单元。" >&2; exit 1; }
  command -v systemctl >/dev/null 2>&1 || { echo "systemctl 不可用，拒绝留下运行中的孤立服务。" >&2; exit 1; }
  have_unit=1
fi

if [[ -e $SUDOERS || -L $SUDOERS ]]; then
  [[ -f $SUDOERS && ! -L $SUDOERS ]] || { echo "拒绝处理非普通 HDM sudoers 文件。" >&2; exit 1; }
  [[ $(stat -c '%u:%a' "$SUDOERS") == '0:440' ]] || { echo "HDM sudoers 文件所有权或权限异常，拒绝删除。" >&2; exit 1; }
  expected='# HDM Web Console: exact fixed-operation permissions only.
hdm-web ALL=(root) NOPASSWD: /usr/local/sbin/hdm-web-updater status, /usr/local/sbin/hdm-web-updater versions, /usr/local/sbin/hdm-web-updater install-release, /usr/local/sbin/hdm-web-updater rollback-previous'
  [[ $(cat "$SUDOERS") == "$expected" ]] || { echo "sudoers 内容与 HDM 安装模板不一致，拒绝删除。" >&2; exit 1; }
  visudo -cf "$SUDOERS" >/dev/null
  visudo -c >/dev/null
fi

if [[ -e $HELPER || -L $HELPER ]]; then
  [[ -f $HELPER && ! -L $HELPER && $(stat -c '%u:%a' "$HELPER") == '0:755' ]] || {
    echo "Updater helper 所有权或权限异常，拒绝删除。" >&2
    exit 1
  }
  grep -Fq 'Narrow root helper for HDM Web Console release updates' "$HELPER" || {
    echo "Updater helper 内容不匹配，拒绝删除。" >&2
    exit 1
  }
fi
if [[ -e $SYSTEM_SUDOERS || -L $SYSTEM_SUDOERS ]]; then
  [[ -f $SYSTEM_SUDOERS && ! -L $SYSTEM_SUDOERS ]] || { echo "拒绝处理非普通 HDM system sudoers 文件。" >&2; exit 1; }
  [[ $(stat -c '%u:%a' "$SYSTEM_SUDOERS") == '0:440' ]] || { echo "HDM system sudoers 文件所有权或权限异常。" >&2; exit 1; }
  expected_system='# HDM Web Console: fixed package-management actions only.
hdm-web ALL=(root) NOPASSWD: /usr/local/sbin/hdm-web-system'
  [[ $(cat "$SYSTEM_SUDOERS") == "$expected_system" ]] || { echo "HDM system sudoers 内容不匹配，拒绝删除。" >&2; exit 1; }
  visudo -cf "$SYSTEM_SUDOERS" >/dev/null
  visudo -c >/dev/null
fi
if [[ -e $SYSTEM_HELPER || -L $SYSTEM_HELPER ]]; then
  [[ -f $SYSTEM_HELPER && ! -L $SYSTEM_HELPER && $(stat -c '%u:%a' "$SYSTEM_HELPER") == '0:755' ]] || {
    echo "System helper 所有权或权限异常，拒绝删除。" >&2; exit 1;
  }
  grep -Fq 'Fixed-operation root helper for HDM Web software package tasks.' "$SYSTEM_HELPER" || {
    echo "System helper 内容不匹配，拒绝删除。" >&2; exit 1;
  }
fi

if [[ -e $START || -L $START ]]; then
  [[ -f $START && ! -L $START && $(stat -c '%u:%a' "$START") == '0:755' ]] || {
    echo "Web 启动脚本所有权或权限异常，拒绝删除。" >&2
    exit 1
  }
  grep -Fq '/opt/hdm/web-venv/bin/uvicorn hdm_web.main:app' "$START" || {
    echo "Web 启动脚本内容不匹配，拒绝删除。" >&2
    exit 1
  }
fi

desktop_unit=/etc/systemd/system/hdm-desktop.service
desktop_setup=/usr/local/lib/hdm-web/install-desktop.sh
desktop_launcher=/usr/local/lib/hdm-web/desktop-session.sh
for managed in "$desktop_unit" "$desktop_setup" "$desktop_launcher"; do
  if [[ -e $managed || -L $managed ]]; then
    [[ -f $managed && ! -L $managed && $(stat -c %u "$managed") == 0 ]] && grep -Fxq '# HDM private desktop session' "$managed" || exit 1
  fi
done
if systemctl is-active --quiet hdm-desktop-setup.service; then echo "请等待桌面安装完成。" >&2; exit 1; fi
if [[ $(systemctl show hdm-system-share.service -p Description --value 2>/dev/null || true) == 'HDM shared system desktop' ]]; then
  systemctl stop hdm-system-share.service
fi
if grep -Fq 'HDM host boot plan' /usr/local/lib/hdm-web/hdm_host_plan.py 2>/dev/null; then
  rm -f -- /usr/local/lib/hdm-web/hdm_host_plan.py /usr/local/lib/hdm-web/hdm-dummy.conf
fi
if grep -Fq 'HDM active seat bridge' /usr/local/lib/hdm-web/hdm_system_session.py 2>/dev/null; then
  rm -f -- /usr/local/lib/hdm-web/hdm_system_session.py
fi
if grep -Fq 'Single compatibility policy shared' /usr/local/sbin/hdm_desktop_policy.py 2>/dev/null; then
  rm -f -- /usr/local/sbin/hdm_desktop_policy.py
fi
if [[ -f $desktop_unit ]]; then systemctl stop hdm-desktop.service; fi
if grep -Fq 'Fixed, explicitly selected desktop profiles' /usr/local/sbin/hdm_desktop_control.py 2>/dev/null; then
  rm -f -- /usr/local/sbin/hdm_desktop_control.py
fi
rm -f -- "$desktop_unit" "$desktop_setup" "$desktop_launcher"
systemctl daemon-reload
rm -f -- /etc/hdm/web-password.cred
if grep -Fq 'HDM console operations' /usr/local/lib/hdm-web/hdm_console_ops.py 2>/dev/null; then
  rm -f -- /usr/local/lib/hdm-web/hdm_console_ops.py /usr/local/lib/hdm-web/console-rustdesk.sh
fi
# All checks passed. Stop the managed service before removing its unit.
if ((have_unit)); then
  systemctl disable --now hdm-web.service
  rm -- "$UNIT"
  systemctl daemon-reload
  systemctl reset-failed hdm-web.service >/dev/null 2>&1 || true
fi
if [[ -f $SUDOERS ]]; then
  rm -- "$SUDOERS"
  visudo -c >/dev/null
fi
if [[ -f $SYSTEM_SUDOERS ]]; then
  rm -- "$SYSTEM_SUDOERS"
  visudo -c >/dev/null
fi
[[ ! -f $HELPER ]] || rm -- "$HELPER"
[[ ! -f $SYSTEM_HELPER ]] || rm -- "$SYSTEM_HELPER"
verifier=/usr/local/sbin/hdm_verify_console.py
if [[ -f $verifier && ! -L $verifier && $(stat -c '%u' "$verifier") == 0 ]] && grep -Fq 'Check the process serving the console' "$verifier"; then
  rm -- "$verifier"
fi
io_module=/usr/local/sbin/hdm_task_io.py
if [[ -f $io_module && ! -L $io_module && $(stat -c '%u' "$io_module") == 0 ]] && grep -Fq "atomic snapshots for HDM's fixed operation helpers" "$io_module"; then
  rm -- "$io_module"
fi
if [[ -f $START ]]; then
  rm -- "$START"
  rmdir /usr/local/lib/hdm-web 2>/dev/null || true
fi

printf 'HDM Web Console 服务已停止并移除。\n'
printf '保留：/etc/hdm 中的端口/登录配置和密码哈希、/var/lib/hdm-web（含任务记录）、/var/lib/hdm、/var/log/hdm、/var/log/hdm-web、历史版本与所有桌面软件。\n'
printf 'hdm-web 系统账户、Python 虚拟环境和 noVNC 软件包保留，便于以后重新安装。\n'
