#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "$0")/.." && pwd)
source "$ROOT/ui/simple-menu.sh"
HDM_VERSION=5.6.1
HDM_ROOT=$ROOT
HDM_ETC=$(mktemp -d)
HDM_MENU_TEST_MODE=1
trap 'rm -rf "$HDM_ETC"' EXIT
mkdir -p "$HDM_ETC/fake-root"
cat > "$HDM_ETC/fake-root/install.sh" <<'INSTALL'
#!/usr/bin/env bash
printf 'ACTION:install:%s:%s\n' "$*" "${HDM_NO_AUTO_MENU:-}"
INSTALL
chmod +x "$HDM_ETC/fake-root/install.sh"
HDM_ROOT="$HDM_ETC/fake-root"

hdm_warn() { printf 'WARN:%s\n' "$*"; }
hdm_update_install() { printf 'ACTION:update:%s\n' "$*"; }
hdm_v2_uninstall() { printf 'ACTION:uninstall\n'; HDM_UNINSTALLED=1; }
hdm_console_config() { printf 'ACTION:console-config\n'; }
export -f hdm_warn hdm_update_install hdm_v2_uninstall hdm_console_config

out=$(printf '1\ny\n0\n' | hdm_simple_menu)
[[ $(grep -c '确认执行？\[y/N\]' <<<"$out") -eq 1 ]]
grep -q 'ACTION:install:--local --install-now:1' <<<"$out"

out=$(printf '2\ny\n0\n' | hdm_simple_menu)
[[ $(grep -c '确认执行？\[y/N\]' <<<"$out") -eq 1 ]]
grep -q 'ACTION:update:latest' <<<"$out"

out=$(printf '2\nn\n0\n' | hdm_simple_menu)
[[ $(grep -c '确认执行？\[y/N\]' <<<"$out") -eq 1 ]]
! grep -q 'ACTION:update' <<<"$out"
grep -q '已取消' <<<"$out"

out=$(printf '4\ny\n' | hdm_simple_menu)
[[ $(grep -c '确认执行？\[y/N\]' <<<"$out") -eq 1 ]]
grep -q 'ACTION:uninstall' <<<"$out"

out=$(printf '3\n0\n' | hdm_simple_menu)
grep -q 'ACTION:console-config' <<<"$out"

printf 'PASS: simple menu actions require exactly one y/N confirmation; cancel performs no action.\n'
