#!/usr/bin/env bash
# HDM self-contained installer. Execute locally or fetch canonical GitHub HEADLESS source.
set -euo pipefail
REPO='nljie1103/headless-desktop-manager'
URL="https://codeload.github.com/$REPO/tar.gz/refs/heads/main"
SOURCE=''
EXPECTED_SHA256=''
MODE='main'
INSTALL_NOW=0
usage() {
  cat <<'HELP'
Usage:
  sudo bash install.sh                      # show the HDM management menu
  sudo bash install.sh --local              # require local project source (recommended for testing)
  sudo bash install.sh --install-now        # internal: execute installation after menu confirmation
  sudo bash install.sh --sha256 HASH        # pin sha256 of remote archive (independently verified)
Non-interactive execution installs immediately; interactive execution opens the minimal management menu.
HELP
}
while (($#)); do
  case "$1" in
    --local) MODE=local; shift;;
    --install-now) INSTALL_NOW=1; shift;;
    --sha256) [[ $# -ge 2 && $2 =~ ^[0-9a-fA-F]{64}$ ]] || { echo 'SHA256 格式错误' >&2; exit 2; }; EXPECTED_SHA256=$2; shift 2;;
    --help|-h) usage; exit 0;;
    *) echo "未知选项：$1" >&2; exit 2;;
  esac
done
[[ $EUID -eq 0 ]] || { echo '请用 sudo bash install.sh 运行。' >&2; exit 1; }

hdm_bootstrap_confirm() {
  local answer
  printf '确认执行？[y/N] '
  IFS= read -r answer || return 1
  [[ $answer == y || $answer == Y ]]
}
if [[ $INSTALL_NOW != 1 && -t 0 && -t 1 && ${HDM_NO_MENU:-0} != 1 ]]; then
  current_version="HDM"
  if [[ -r /opt/hdm/current/VERSION ]]; then current_version="v$(cat /opt/hdm/current/VERSION)"
  fi
  printf '\nHDM Headless Desktop Manager\n'
  printf '管理菜单\n'
  printf '版本 %s · 系统管理中心\n\n' "$current_version"
  printf '1. 安装 HDM\n'
  printf '2. 更新 HDM\n'
  printf '3. 控制台配置\n'
  printf '4. 卸载 HDM\n'
  printf '0. 退出\n\n'
  printf '请选择 > '
  IFS= read -r selection || exit 0
  case "$selection" in
    1)
      hdm_bootstrap_confirm || { printf '已取消。\n'; exit 0; }
      args=(--install-now)
      [[ $MODE == local ]] && args+=(--local)
      exec env HDM_NO_AUTO_MENU=0 bash "$0" "${args[@]}"
      ;;
    2|3|4)
      if [[ ! -x /usr/local/bin/hdm ]]; then
        printf 'HDM 尚未安装，当前操作不可用。\n' >&2
        exit 1
      fi
      case "$selection" in
        2)
          hdm_bootstrap_confirm || { printf '已取消。\n'; exit 0; }
          previous_root=$(readlink -f /opt/hdm/current)
          env HDM_QUICK_APPROVED=1 /usr/local/bin/hdm --update-release
          active_root=$(readlink -f /opt/hdm/current)
          if [[ -x $active_root/web/install-console-service.sh && -d /run/systemd/system ]] && command -v apt-get >/dev/null 2>&1 &&
             { [[ ! -f /etc/systemd/system/hdm-web.service ]] || ! grep -q -- '--sync-web)' "$previous_root/hdm.sh"; }; then
            bash "$active_root/web/install-console-service.sh" || exit 1
          fi
          exec bash "$active_root/hdm.sh"
          ;;
        3) exec /usr/local/bin/hdm --console-config ;;
        4)
          exec env HDM_QUICK_APPROVED=1 /usr/local/bin/hdm --uninstall
          ;;
      esac
      ;;
    0|q|Q) exit 0 ;;
    *) printf '无效选项。\n'; exit 2 ;;
  esac
fi
for tool in bash tar mktemp sha256sum python3; do command -v "$tool" >/dev/null || { echo "缺少基础工具：$tool" >&2; exit 1; }; done
if [[ $(uname -s) != Linux ]]; then
  echo 'HDM 只能安装到 Linux，当前内核不是 Linux。' >&2; exit 1
fi
STAGE=$(mktemp -d /tmp/hdm-bootstrap.XXXXXXXX)
cleanup() { rm -rf -- "$STAGE"; }
LOG_FILE=$(mktemp /tmp/hdm-install.XXXXXXXX.log)
STATUS_FILE=$(mktemp /tmp/hdm-install-status.XXXXXXXX)
chmod 0600 "$LOG_FILE" "$STATUS_FILE"
exec 3>&1
if exec 4<>/dev/tty 2>/dev/null; then :; else exec 4<&-; fi
exec >>"$LOG_FILE" 2>&1
PROGRESS_PID=''
hdm_open_after_install() {
  if [[ -t 4 && -t 3 ]]; then
    if [[ -f /etc/hdm/web-console.env ]] && ! grep -qx 'HDM_WEB_SETUP_COMPLETE=1' /etc/hdm/web-console.env; then
      if ! python3 /opt/hdm/current/web/console-admin.py --first-run <&4 >&3 2>&3; then
        printf '\n首次配置尚未完成；以后执行 sudo hdm 即可继续，无需重新下载。\n' >&3
        return 0
      fi
    fi
    if [[ -f /etc/hdm/web-console.env ]] && grep -qx 'HDM_WEB_SETUP_COMPLETE=1' /etc/hdm/web-console.env; then
      printf '\nHDM v%s 安装成功。\n' "$(cat /opt/hdm/current/VERSION)" >&3
    else
      printf '\nHDM 核心已安装；Web 控制台首次配置尚未完成。执行 sudo hdm 即可继续。\n' >&3
    fi
  else
    printf 'HDM 已安装。首次控制台设置尚未完成时，稍后执行 sudo hdm 即可继续，无需重新下载。\n' >&3
  fi
}
hdm_finish_install() {
  local install_status=$1
  printf done >"$STATUS_FILE"
  if [[ -n $PROGRESS_PID ]]; then wait "$PROGRESS_PID" 2>/dev/null || true; fi
  if (( install_status == 0 )); then
    if [[ -t 3 ]]; then printf '\r\033[2K' >&3; fi
    rm -f -- "$LOG_FILE"
    hdm_open_after_install
  else
    if [[ -t 3 ]]; then printf '\r\033[2KHDM 安装失败。\n' >&3; else printf 'HDM 安装失败。\n' >&3; fi
    printf '错误日志：%s\n' "$LOG_FILE" >&3
    tail -n 25 "$LOG_FILE" >&3
  fi
  rm -f -- "$STATUS_FILE"
}
hdm_exit_trap() { local rc=$?; cleanup; hdm_finish_install "$rc"; }
trap hdm_exit_trap EXIT
# Print the initial progress state before the asynchronous renderer starts.
if [[ -t 3 ]]; then printf '\rHDM 安装中 [                        ]' >&3; else printf 'HDM 安装中...\n' >&3; fi
(
  BAR_WIDTH=24
  FRAME=0
  while [[ ! -s "$STATUS_FILE" ]]; do
    start=$((FRAME % (BAR_WIDTH + 8) - 8))
    bar=''
    for ((i=0; i<BAR_WIDTH; i++)); do
      if (( i >= start && i < start + 8 )); then bar+='#'; else bar+=' '; fi
    done
    if [[ -t 3 ]]; then printf '\rHDM 安装中 [%s]' "$bar" >&3; fi
    FRAME=$((FRAME + 1))
    sleep 0.12
  done
) &
PROGRESS_PID=$!
SCRIPT_PATH="${BASH_SOURCE[0]-}"
HERE=''
if [[ -n $SCRIPT_PATH && -f $SCRIPT_PATH ]]; then
  HERE=$(cd -- "$(dirname -- "$SCRIPT_PATH")" && pwd)
fi
if [[ -n $HERE && -f "$HERE/hdm.sh" && -f "$HERE/VERSION" ]]; then
  SOURCE=$HERE
  : # local source
else
  [[ $MODE == local ]] && { echo '--local 指定后当前目录必须包含完整源码。' >&2; exit 1; }
  command -v curl >/dev/null || { echo '缺少 curl，请安装系统 curl 或从 ZIP 本地安装。' >&2; exit 1; }
  curl --fail --location --silent --show-error --proto '=https' --proto-redir '=https' --tlsv1.2 --max-time 120 -o "$STAGE/source.tar.gz" "$URL"
  if [[ -n $EXPECTED_SHA256 ]]; then
    printf '%s  %s\n' "$EXPECTED_SHA256" "$STAGE/source.tar.gz" | sha256sum --status -c - || { echo 'SHA256 不匹配' >&2; exit 1; }
  fi
  # Reject absolute paths, traversal, symlinks, devices and extremely large snapshots.
  python3 - "$STAGE/source.tar.gz" <<'EOS_PY'
import sys,tarfile
from pathlib import PurePosixPath
with tarfile.open(sys.argv[1],'r:gz') as tar:
    items=tar.getmembers()
    if len(items)>3000: raise SystemExit('too many archive members')
    total=0
    for item in items:
        p=PurePosixPath(item.name)
        if p.is_absolute() or '..' in p.parts or not (item.isfile() or item.isdir()) or p.parts[0]!='headless-desktop-manager-main':
            raise SystemExit('unsafe archive member: '+item.name)
        total+=item.size
        if total>100*1024*1024: raise SystemExit('oversized archive')
EOS_PY
  mkdir -p "$STAGE/source"
  tar -xzf "$STAGE/source.tar.gz" --strip-components=1 --no-same-owner --no-same-permissions -C "$STAGE/source"
  SOURCE="$STAGE/source"
fi
[[ -f $SOURCE/hdm.sh && -f $SOURCE/VERSION && -f $SOURCE/ui/menus.tsv && -f $SOURCE/core/common.sh ]] || { echo '源码不完整，拒绝安装' >&2; exit 1; }
VERSION=$(cat "$SOURCE/VERSION")
[[ $VERSION =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo '版本文件不合法' >&2; exit 1; }
bash -n "$SOURCE/hdm.sh"
python3 "$SOURCE/scripts/verify-menus.py" >/dev/null
TARGET="/opt/hdm/releases/v$VERSION"
mkdir -p /opt/hdm/releases /etc/hdm /var/lib/hdm /var/cache/hdm /var/log/hdm
[[ ! -L /etc/hdm ]] || exit 1
if [[ ! -f /etc/hdm/web-auth.json ]]; then chmod 700 /etc/hdm; fi
chmod 700 /var/lib/hdm /var/cache/hdm /var/log/hdm
if [[ -e $TARGET ]]; then
  [[ -f $TARGET/hdm.sh && -f $TARGET/VERSION && $(cat "$TARGET/VERSION") == "$VERSION" ]] || {
    echo "现有 HDM v$VERSION 目录不完整，拒绝覆盖。" >&2
    exit 1
  }
  bash -n "$TARGET/hdm.sh"
  python3 "$TARGET/scripts/verify-menus.py" >/dev/null
  if [[ $(readlink -f /opt/hdm/current 2>/dev/null) != "$TARGET" ]]; then
    ln -s "$TARGET" "/opt/hdm/.current.$$"
    mv -Tf "/opt/hdm/.current.$$" /opt/hdm/current
    ln -sfn /opt/hdm/current/hdm.sh /usr/local/bin/hdm
    echo "HDM v$VERSION 已恢复为当前版本"
  else
    echo "HDM v$VERSION 已安装"
  fi
  if [[ $(readlink -f /opt/hdm/current 2>/dev/null) == "$TARGET" && -x $TARGET/web/install-console-service.sh && -d /run/systemd/system ]] && command -v systemctl >/dev/null 2>&1 && command -v apt-get >/dev/null 2>&1; then
    bash "$TARGET/web/install-console-service.sh"
  elif [[ $(readlink -f /opt/hdm/current 2>/dev/null) != "$TARGET" ]]; then
    echo "该版本不是当前活动版本，未更改 Web Console 服务。" >&2
  else
    echo "当前系统未检测到可用的 systemd；HDM 核心已安装，Web Console 常驻服务暂不部署。" >&2
  fi
  exit 0
fi
mkdir -p "$STAGE/release"
cp -a "$SOURCE/." "$STAGE/release/"
find "$STAGE/release" -name '__pycache__' -type d -prune -exec rm -rf {} +
mkdir -p "$TARGET"
cp -a "$STAGE/release/." "$TARGET/"
chmod +x "$TARGET/hdm.sh" "$TARGET/install.sh"
ln -s "$TARGET" "/opt/hdm/.current.$$"
mv -Tf "/opt/hdm/.current.$$" /opt/hdm/current
ln -sfn /opt/hdm/current/hdm.sh /usr/local/bin/hdm
if [[ -x $TARGET/web/install-console-service.sh && -d /run/systemd/system ]] && command -v systemctl >/dev/null 2>&1 && command -v apt-get >/dev/null 2>&1; then
  bash "$TARGET/web/install-console-service.sh"
else
  echo "当前系统未检测到可用的 systemd；HDM 核心已安装，Web Console 常驻服务暂不部署。" >&2
fi
printf 'HDM v%s 安装成功\n' "$VERSION"
