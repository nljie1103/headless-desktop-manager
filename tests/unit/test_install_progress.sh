#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "$0")/../.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf -- "$TMP"' EXIT
cp "$ROOT/install.sh" "$TMP/install.sh"
# The smoke test exits at the explicit --local source guard; bypass only the root precondition.
sed -i 's/\[\[ $EUID -eq 0 \]\]/true/' "$TMP/install.sh"
set +e
cat "$TMP/install.sh" | bash -s -- --local >"$TMP/output" 2>&1
status=$?
set -e
[[ $status -eq 1 ]]
grep -q '^HDM 安装中' "$TMP/output"
grep -q '^HDM 安装失败。' "$TMP/output"
! grep -q 'BASH_SOURCE' "$TMP/output"
! grep -qE 'apt-get|npm ci|pip install|vite build' "$TMP/output"
log=$(sed -n 's/^错误日志：//p' "$TMP/output")
[[ -n $log && -f $log ]]
grep -q -- '--local 指定后当前目录必须包含完整源码。' "$log"
grep -q 'exec 4<>/dev/tty' "$ROOT/install.sh"
grep -q 'console-admin.py --first-run' "$ROOT/install.sh"
! grep -q 'console-admin.py.*--first-run' "$ROOT/hdm.sh"
grep -Fq "  '') hdm_simple_menu" "$ROOT/hdm.sh"
! grep -q 'getpass' "$ROOT/web/console-admin.py"
rm -f -- "$log"
echo 'PASS streamed bootstrap path and quiet progress output'
