#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "$0")/../.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf -- "$TMP"' EXIT
export HDM_ETC="$TMP/etc" HDM_STATE="$TMP/state" HDM_CACHE="$TMP/cache" HDM_LOG_DIR="$TMP/log"

output=$(printf '0\n' | COLUMNS=100 bash "$ROOT/hdm.sh")
[[ $output == *'HDM Headless Desktop Manager'* && $output == *'版本 v'$(cat "$ROOT/VERSION")* ]]
[[ $output == *'1. 安装 HDM'* && $output == *'2. 更新 HDM'* && $output == *'3. 控制台配置'* && $output == *'4. 卸载 HDM'* ]]
[[ $output == *'0. 退出'* && $output == *'系统管理中心'* && $output != *'显示输出'* && $output != *'RustDesk 客户端'* ]]
output=$(printf '0\n' | COLUMNS=54 bash "$ROOT/hdm.sh")
[[ $output == *'1. 安装 HDM'* && $output == *'4. 卸载 HDM'* ]]
python3 - "$ROOT" <<'PYTEST'
import pathlib,sys
root=pathlib.Path(sys.argv[1])
rows=[line.split('|') for line in (root/'ui/menus.tsv').read_text().splitlines() if line and not line.startswith('#')]
assert len(rows)<=105 and len({r[3] for r in rows}) == len(rows)
assert [r[2] for r in rows if r[0]=='root'] == [
    '显示输出','登录管理器','图形协议','桌面环境',
    '图形会话','RustDesk 客户端','RustDesk 服务端','HDM 管理']
assert max(r[3].count('.') for r in rows)<=2
assert not any('高级协议诊断' in r[2] or '高级工具' in r[2] for r in rows)
assert 'hdm_open_after_install' in (root/'install.sh').read_text()
PYTEST
[[ $output == *"版本 v$(cat "$ROOT/VERSION")"* && $output == *'0. 退出'* ]]
nested=$(printf '8\nq\n0\n' | COLUMNS=92 bash "$ROOT/hdm.sh" --legacy-menu)
[[ $nested == *'快速部署 / 补齐缺失组件'* && $nested == *'查看推荐安装计划'* ]]
[[ $nested == *'0/q 返回    Q 退出'* ]]
[[ $(grep -c 'HDM 管理' <<< "$nested") -ge 2 ]]
dm_menu=$(printf '2\nq\n0\n' | COLUMNS=92 bash "$ROOT/hdm.sh" --legacy-menu)
[[ $dm_menu == *'启动登录管理器'* && $dm_menu == *'启用开机自启'* ]]
[[ $dm_menu == *'卸载 GDM3'* && $dm_menu == *'卸载 LightDM'* ]]
desktop_menu=$(printf '4\nq\n0\n' | COLUMNS=92 bash "$ROOT/hdm.sh" --legacy-menu)
[[ $desktop_menu == *'安装 XFCE'* ]]
[[ $(grep '^4|' "$ROOT/ui/menus.tsv") != *'图形会话'* ]]
session_menu=$(printf '5\nq\n0\n' | COLUMNS=92 bash "$ROOT/hdm.sh" --legacy-menu)
[[ $session_menu == *'结束指定图形会话'* && $session_menu == *'新建登录入口'* ]]
rustdesk_menu=$(printf '6\n0\n0\n' | COLUMNS=92 bash "$ROOT/hdm.sh" --legacy-menu)
[[ $rustdesk_menu == *'安装 RustDesk'* && $rustdesk_menu == *'启动 RustDesk'* ]]
[[ $rustdesk_menu == *'设置 RustDesk 密码'* && $rustdesk_menu == *'禁用开机自启'* ]]
[[ $rustdesk_menu == *'访问权限管理'* && $rustdesk_menu == *'查看设备 ID'* && $rustdesk_menu == *'自建 ID / 中继服务器'* ]]
permission_menu=$(printf '6\n11\n0\n0\n0\n' | COLUMNS=92 bash "$ROOT/hdm.sh" --legacy-menu)
[[ $permission_menu == *'权限灰色 / 授权诊断'* && $permission_menu == *'键盘和鼠标'* && $permission_menu == *'会话录制'* ]]
script_menu=$(printf '8\n0\n0\n' | COLUMNS=92 bash "$ROOT/hdm.sh" --legacy-menu)
[[ $script_menu == *'更新 HDM（最新正式版）'* ]]
protocol_menu=$(printf '3\nq\n0\n' | COLUMNS=92 bash "$ROOT/hdm.sh" --legacy-menu)
[[ $protocol_menu == *'X11 / Wayland / Xorg 状态'* ]]
[[ $protocol_menu == *'选择 XFCE / MATE 的 X11 会话'* ]]
[[ $protocol_menu == *'选择 GNOME Wayland'* ]]
server_menu=$(printf '7\nq\n0\n' | COLUMNS=92 bash "$ROOT/hdm.sh" --legacy-menu)
[[ $server_menu == *'一键部署 OSS 服务端'* && $server_menu == *'卸载服务端（保留数据）'* ]]
echo 'PASS compact task-first menu and direct service controls'
