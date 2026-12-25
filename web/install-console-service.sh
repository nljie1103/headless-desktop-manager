#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$ROOT"
[[ $EUID -eq 0 ]] || { echo "请使用 sudo 运行。" >&2; exit 1; }
[[ -f $ROOT/web/backend/requirements.txt && -f $ROOT/web/frontend/package.json ]] || {
  echo "Web Console 源码不完整。" >&2
  exit 1
}
command -v systemctl >/dev/null || { echo "需要 systemd 系统。" >&2; exit 1; }
command -v apt-get >/dev/null || { echo "当前安装器仅支持 Debian/Ubuntu 的 apt 软件包管理。" >&2; exit 1; }

missing=()
if ! /usr/bin/python3 -I -c 'import tomllib' 2>/dev/null && ! /usr/bin/python3 -I -c 'import tomli' 2>/dev/null; then
  missing+=(python3-tomli)
fi
venv_probe=$(mktemp -d /tmp/hdm-venv-probe.XXXXXX)
if ! python3 -m venv "$venv_probe/test" >/dev/null 2>&1; then missing+=(python3-venv); fi
rm -rf -- "$venv_probe"
command -v visudo >/dev/null 2>&1 || missing+=(sudo)
dpkg-query -W -f='${Status}' novnc 2>/dev/null | grep -q 'install ok installed' || missing+=(novnc)
need_frontend_build=0
need_nodesource=0
if [[ ! -s $ROOT/web/frontend/dist/index.html ]] || ! grep -Fq "name=\"hdm-version\" content=\"$(cat "$ROOT/VERSION")\"" "$ROOT/web/frontend/dist/index.html"; then
  need_frontend_build=1
  command -v runuser >/dev/null 2>&1 || missing+=(util-linux)
  node_major_probe=0
  if command -v node >/dev/null 2>&1; then
    node_major_probe=$(node -p 'Number(process.versions.node.split(".")[0])')
  fi
  if ((node_major_probe < 18)); then
    need_nodesource=1
    command -v curl >/dev/null 2>&1 || missing+=(curl)
    command -v gpg >/dev/null 2>&1 || missing+=(gnupg)
    dpkg-query -W -f='${Status}' ca-certificates 2>/dev/null | grep -q 'install ok installed' || missing+=(ca-certificates)
  fi
fi
if (("${#missing[@]}" > 0)); then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update
  apt-get install -y python3-venv sudo novnc util-linux "${missing[@]}"
  if ((need_nodesource)); then apt-get install -y ca-certificates curl gnupg; fi
fi

if ! getent group hdm-web >/dev/null; then
  groupadd --system hdm-web
fi
if ! id hdm-web >/dev/null 2>&1; then
  useradd --system --gid hdm-web --home-dir /var/lib/hdm-web --no-create-home --shell /usr/sbin/nologin hdm-web
fi
install -d -o hdm-web -g hdm-web -m 0700 /var/lib/hdm-web

if ((need_frontend_build)); then
  node_major=$node_major_probe
  if ((need_nodesource)); then
    install -d -o root -g root -m 0755 /etc/apt/keyrings
    curl -fsSL https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key       | gpg --dearmor --yes -o /etc/apt/keyrings/nodesource.gpg
    chmod 0644 /etc/apt/keyrings/nodesource.gpg
    arch=$(dpkg --print-architecture)
    printf 'deb [arch=%s signed-by=/etc/apt/keyrings/nodesource.gpg] https://deb.nodesource.com/node_22.x nodistro main\n' "$arch"       >/etc/apt/sources.list.d/nodesource.list
    apt-get update
    apt-get install -y nodejs
    node_major=$(node -p 'Number(process.versions.node.split(".")[0])')
  fi
  ((node_major >= 18)) || { echo "Web Console 构建需要 Node.js 18 或更高版本。" >&2; exit 1; }
  command -v npm >/dev/null 2>&1 || { echo "Node.js 安装后未找到 npm。" >&2; exit 1; }
  [[ -s $ROOT/web/frontend/package-lock.json ]] || {
    echo "缺少前端 package-lock.json，拒绝执行非锁定依赖安装。" >&2
    exit 1
  }
  BUILD_DIR=$(mktemp -d /var/tmp/hdm-web-build.XXXXXX)
  cleanup_frontend_build() {
    if [[ -n ${BUILD_DIR:-} && -d $BUILD_DIR && ! -L $BUILD_DIR ]]; then
      rm -rf -- "$BUILD_DIR"
    fi
  }
  trap cleanup_frontend_build EXIT
  chown hdm-web:hdm-web "$BUILD_DIR"
  chmod 0700 "$BUILD_DIR"
  cp -a "$ROOT/web/frontend/." "$BUILD_DIR/"
  chown -R hdm-web:hdm-web "$BUILD_DIR"
  runuser -u hdm-web -- env HOME=/var/lib/hdm-web npm --prefix "$BUILD_DIR" ci --no-audit --no-fund
  runuser -u hdm-web -- env HOME=/var/lib/hdm-web HDM_BUILD_VERSION="$(cat "$ROOT/VERSION")" npm --prefix "$BUILD_DIR" run build
  [[ -s $BUILD_DIR/dist/index.html ]] || { echo "Web Console 前端构建未生成 dist/index.html。" >&2; exit 1; }
  if [[ -e $ROOT/web/frontend/dist || -L $ROOT/web/frontend/dist ]]; then
    [[ -d $ROOT/web/frontend/dist && ! -L $ROOT/web/frontend/dist && $(stat -c '%u' "$ROOT/web/frontend/dist") == 0 ]] || {
      echo "现有前端 dist 目录不是安全的 root 普通目录。" >&2
      exit 1
    }
    rm -rf -- "$ROOT/web/frontend/dist"
  fi
  install -d -o root -g root -m 0755 "$ROOT/web/frontend/dist"
  cp -a "$BUILD_DIR/dist/." "$ROOT/web/frontend/dist/"
  chown -R root:root "$ROOT/web/frontend/dist"
  find "$ROOT/web/frontend/dist" -type d -exec chmod 0755 {} +
  find "$ROOT/web/frontend/dist" -type f -exec chmod 0644 {} +
  cleanup_frontend_build
  BUILD_DIR=
  trap - EXIT
fi
[[ -s $ROOT/web/frontend/dist/index.html ]] || { echo "Web Console 前端构建文件缺失。" >&2; exit 1; }

[[ ! -L /opt/hdm && ! -L /etc/hdm && ! -L /usr/local/lib/hdm-web ]] || {
  echo "HDM installation/configuration paths must not be symlinks." >&2
  exit 1
}
install -d -o root -g root -m 0755 /opt/hdm
install -d -o root -g hdm-web -m 0710 /etc/hdm
chown root:hdm-web /etc/hdm
chmod 0710 /etc/hdm
install -d -o root -g root -m 0755 /usr/local/lib/hdm-web
[[ ! -L /var/lib/hdm-web ]] || { echo "Web service home must not be a symlink." >&2; exit 1; }
install -d -o root -g root -m 0755 /var/lib/hdm /var/log/hdm
chmod 0700 /var/lib/hdm /var/log/hdm

VENV=/opt/hdm/web-venv
[[ ! -L $VENV ]] || { echo "Web Python virtualenv path must not be a symlink." >&2; exit 1; }
# hdm_init sets 0077 for secrets. Public package files and directories
# created by pip must also be readable by the non-root Web service.
(
umask 022
if [[ ! -x $VENV/bin/python ]]; then
  python3 -m venv "$VENV"
fi
"$VENV/bin/python" -m pip install --only-binary=:all: --disable-pip-version-check --no-warn-script-location -r "$ROOT/web/backend/requirements.txt"
)
runuser -u hdm-web -- "$VENV/bin/python" -I -c 'import fastapi, uvicorn' || {
  echo "hdm-web 无法加载 Web 运行环境，请检查 /opt/hdm/web-venv 的目录权限。" >&2
  exit 1
}

env_created=0
if [[ -e /etc/hdm/web-console.env || -L /etc/hdm/web-console.env ]]; then
  [[ -f /etc/hdm/web-console.env && ! -L /etc/hdm/web-console.env ]] || {
    echo "Web 控制台环境配置不是安全的普通文件。" >&2
    exit 1
  }
  [[ $(stat -c '%u' /etc/hdm/web-console.env) == 0 ]] || {
    echo "Web 控制台环境配置必须由 root 所有。" >&2
    exit 1
  }
  env_mode=$(stat -c '%a' /etc/hdm/web-console.env)
  (( (8#$env_mode & 022) == 0 )) || {
    echo "Web 控制台环境配置不能允许组或其他用户写入。" >&2
    exit 1
  }
else
  env_created=1
  cat >/etc/hdm/web-console.env <<'ENV'
HDM_WEB_HOST=127.0.0.1
HDM_WEB_PORT=8765
HDM_WEB_HDM_EXECUTABLE=/usr/local/bin/hdm
HDM_WEB_AUTH_FILE=/etc/hdm/web-auth.json
HDM_WEB_COOKIE_SECURE=0
HDM_WEB_VNC_HOST=127.0.0.1
HDM_WEB_VNC_PORT=5901
HDM_WEB_NOVNC_DIR=/usr/share/novnc
HDM_WEB_DISPLAY=:1
ENV
fi
HDM_INSTALL_ROOT="$ROOT" HDM_WEB_ENV_CREATED="$env_created" python3 - <<'PYENV'
from pathlib import Path
import ipaddress, os, re, secrets
path = Path("/etc/hdm/web-console.env")
defaults = {
    "HDM_WEB_HOST": "127.0.0.1",
    "HDM_WEB_PORT": "8765",
    "HDM_WEB_HDM_EXECUTABLE": "/usr/local/bin/hdm",
    "HDM_WEB_AUTH_FILE": "/etc/hdm/web-auth.json",
    "HDM_WEB_ADVERTISE_HOST": "",
    "HDM_WEB_COOKIE_SECURE": "0",
    "HDM_WEB_VNC_HOST": "127.0.0.1",
    "HDM_WEB_VNC_PORT": "5901",
    "HDM_WEB_NOVNC_DIR": "/usr/share/novnc",
    "HDM_WEB_DISPLAY": ":1",
}
values = {}
for line in path.read_text(encoding="utf-8").splitlines():
    if not line or line.startswith("#") or "=" not in line:
        continue
    key, value = line.split("=", 1)
    if not key.startswith("HDM_WEB_") or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_./:-" for ch in value):
        raise SystemExit("Unsafe value in existing Web Console environment file.")
    values[key] = value
for key, value in defaults.items():
    values.setdefault(key, value)
if "HDM_WEB_BASE_PATH" not in values:
    values["HDM_WEB_BASE_PATH"] = "/" + secrets.token_urlsafe(18)
    if values.get("HDM_WEB_SETUP_COMPLETE") == "1":
        values["HDM_WEB_SETUP_COMPLETE"] = "0"
        values["HDM_WEB_SETUP_FRESH"] = "0"
if "HDM_WEB_SETUP_COMPLETE" not in values:
    values["HDM_WEB_SETUP_COMPLETE"] = "0"
    values["HDM_WEB_SETUP_FRESH"] = "1" if os.environ.get("HDM_WEB_ENV_CREATED") == "1" else "0"
values.setdefault("HDM_WEB_SETUP_FRESH", "0")
try:
    ipaddress.IPv4Address(values["HDM_WEB_HOST"])
except ValueError as exc:
    raise SystemExit("HDM_WEB_HOST must be a valid IPv4 address.") from exc
if not re.fullmatch(r"/[A-Za-z0-9_-]{1,64}", values["HDM_WEB_BASE_PATH"]):
    raise SystemExit("HDM_WEB_BASE_PATH must be one URL-safe path segment of 1–64 characters.")
advertised = values["HDM_WEB_ADVERTISE_HOST"]
if advertised:
    try:
        ipaddress.IPv4Address(advertised)
    except ValueError:
        label = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
        if not re.fullmatch(rf"{label}(?:\.{label})*", advertised):
            raise SystemExit("HDM_WEB_ADVERTISE_HOST must be an IPv4 address or DNS name.")
if values["HDM_WEB_SETUP_COMPLETE"] not in {"0", "1"} or values["HDM_WEB_SETUP_FRESH"] not in {"0", "1"}:
    raise SystemExit("Invalid HDM Web first-run setup state.")
values["HDM_WEB_COOKIE_SECURE"] = "0"
if values["HDM_WEB_AUTH_FILE"] != "/etc/hdm/web-auth.json":
    raise SystemExit("HDM_WEB_AUTH_FILE must use the managed /etc/hdm/web-auth.json path.")
try:
    port = int(values["HDM_WEB_PORT"])
except ValueError as exc:
    raise SystemExit("HDM_WEB_PORT must be numeric.") from exc
if not 1024 <= port <= 65535:
    raise SystemExit("HDM_WEB_PORT must be between 1024 and 65535.")
if values["HDM_WEB_COOKIE_SECURE"] not in {"0", "1"}:
    raise SystemExit("HDM_WEB_COOKIE_SECURE must be 0 or 1.")
import os, subprocess, tempfile
validation_env = os.environ.copy()
validation_env.update(values)
validation_env["PYTHONPATH"] = str(Path(os.environ["HDM_INSTALL_ROOT"]) / "web/backend")
subprocess.run(
    ["/opt/hdm/web-venv/bin/python", "-c", "from hdm_web.config import Settings; Settings.from_env()"],
    env=validation_env,
    check=True,
)

fd, temporary_name = tempfile.mkstemp(prefix=".web-console.env.", dir=path.parent)
try:
    os.fchown(fd, 0, 0)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write("".join(f"{key}={value}\n" for key, value in sorted(values.items())))
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary_name, path)
finally:
    try:
        os.unlink(temporary_name)
    except FileNotFoundError:
        pass
PYENV
chown root:root /etc/hdm/web-console.env
chmod 0600 /etc/hdm/web-console.env

if [[ -e /etc/hdm/web-auth.json || -L /etc/hdm/web-auth.json ]]; then
  [[ -f /etc/hdm/web-auth.json && ! -L /etc/hdm/web-auth.json ]] || {
    echo "Web 控制台认证文件不是安全的普通文件。" >&2
    exit 1
  }
  chown root:hdm-web /etc/hdm/web-auth.json
  chmod 0640 /etc/hdm/web-auth.json
  python3 "$ROOT/web/console-admin.py" --initialize
else
  python3 "$ROOT/web/console-admin.py" --initialize
fi
chown root:hdm-web /etc/hdm/web-auth.json
chmod 0640 /etc/hdm/web-auth.json

if [[ -e /usr/local/lib/hdm-web/start.sh || -L /usr/local/lib/hdm-web/start.sh ]]; then
  [[ -f /usr/local/lib/hdm-web/start.sh && ! -L /usr/local/lib/hdm-web/start.sh ]] || { echo "拒绝覆盖非普通 start.sh。" >&2; exit 1; }
  [[ $(stat -c '%u:%a' /usr/local/lib/hdm-web/start.sh) == '0:755' ]] || { echo "现有 start.sh 所有权或权限异常。" >&2; exit 1; }
  grep -Fq '/opt/hdm/web-venv/bin/uvicorn hdm_web.main:app' /usr/local/lib/hdm-web/start.sh || { echo "现有 start.sh 不是 HDM 管理的启动脚本。" >&2; exit 1; }
fi
cat >/usr/local/lib/hdm-web/start.sh <<'START'
#!/usr/bin/env bash
set -euo pipefail
host="$HDM_WEB_HOST"
port="$HDM_WEB_PORT"
python3 - "$host" <<'PYHOST'
import ipaddress, sys
try:
    ipaddress.IPv4Address(sys.argv[1])
except ValueError:
    raise SystemExit("Invalid HDM_WEB_HOST.")
PYHOST
[[ $port =~ ^[0-9]{1,5}$ ]] && ((port >= 1024 && port <= 65535)) || {
  echo "Invalid HDM_WEB_PORT." >&2
  exit 1
}
exec /opt/hdm/web-venv/bin/uvicorn hdm_web.main:app \
  --host "$host" --port "$port" \
  --proxy-headers --forwarded-allow-ips=127.0.0.1
START
chmod 0755 /usr/local/lib/hdm-web/start.sh
chown root:root /usr/local/lib/hdm-web/start.sh

if [[ -e /etc/systemd/system/hdm-web.service || -L /etc/systemd/system/hdm-web.service ]]; then
  [[ -f /etc/systemd/system/hdm-web.service && ! -L /etc/systemd/system/hdm-web.service ]] || { echo "拒绝覆盖非普通 hdm-web.service。" >&2; exit 1; }
  [[ $(stat -c '%u' /etc/systemd/system/hdm-web.service) == 0 ]] || { echo "现有 hdm-web.service 不是 root 所有。" >&2; exit 1; }
  unit_mode=$(stat -c '%a' /etc/systemd/system/hdm-web.service)
  (( (8#$unit_mode & 022) == 0 )) || { echo "现有 hdm-web.service 不允许组或其他用户写入。" >&2; exit 1; }
  grep -Fqx 'Description=HDM Web Console' /etc/systemd/system/hdm-web.service || { echo "现有 hdm-web.service 不是 HDM 管理的单元。" >&2; exit 1; }
  grep -Fqx 'ExecStart=/usr/local/lib/hdm-web/start.sh' /etc/systemd/system/hdm-web.service || { echo "现有 hdm-web.service 启动命令不匹配。" >&2; exit 1; }
fi
cat >/etc/systemd/system/hdm-web.service <<'UNIT'
[Unit]
Description=HDM Web Console
Documentation=https://github.com/nljie1103/headless-desktop-manager
Wants=network-online.target
After=network-online.target

[Service]
Type=simple
User=hdm-web
Group=hdm-web
WorkingDirectory=/opt/hdm/current/web/backend
EnvironmentFile=/etc/hdm/web-console.env
Environment=PYTHONPATH=/opt/hdm/current/web/backend
ExecStart=/usr/local/lib/hdm-web/start.sh
Restart=on-failure
RestartSec=3
TimeoutStartSec=30
TimeoutStopSec=15
UMask=0077
ProtectSystem=full
ProtectHome=read-only
ProtectKernelTunables=true
ProtectControlGroups=true
LockPersonality=true
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
ReadOnlyPaths=/etc/hdm
NoNewPrivileges=false

[Install]
WantedBy=multi-user.target
UNIT
chmod 0644 /etc/systemd/system/hdm-web.service
chown root:root /etc/systemd/system/hdm-web.service

if [[ -f $ROOT/web/install-updater-agent.sh && -f $ROOT/web/backend/privileged/hdm-web-updater ]]; then
  bash "$ROOT/web/install-updater-agent.sh" hdm-web
fi
if [[ -f $ROOT/web/install-system-agent.sh && -f $ROOT/web/backend/privileged/hdm-web-system ]]; then
  bash "$ROOT/web/install-system-agent.sh" hdm-web
fi

# Verify traversal as the actual service user before starting the restart loop.
runuser -u hdm-web -- /usr/bin/test -r /etc/hdm/web-auth.json || {
  echo "hdm-web 无法读取认证文件，请检查 /etc/hdm 的 0710 和 web-auth.json 的 0640 权限。" >&2
  exit 1
}
systemctl daemon-reload
systemctl enable hdm-web.service

setup_complete=$(sed -n 's/^HDM_WEB_SETUP_COMPLETE=//p' /etc/hdm/web-console.env | tail -n1)
if [[ $setup_complete == 1 ]]; then
  systemctl restart hdm-web.service

  port=$(sed -n 's/^HDM_WEB_PORT=//p' /etc/hdm/web-console.env | tail -n1)
  host=$(sed -n 's/^HDM_WEB_HOST=//p' /etc/hdm/web-console.env | tail -n1)
  base_path=$(sed -n 's/^HDM_WEB_BASE_PATH=//p' /etc/hdm/web-console.env | tail -n1)
  [[ $port =~ ^[0-9]{1,5}$ ]] || port=8765
  [[ -n $host ]] || host=127.0.0.1
  [[ $host == 0.0.0.0 ]] && host=127.0.0.1
  if ! /usr/bin/python3 -I "$ROOT/web/verify_console.py"; then
    systemctl --no-pager --full status hdm-web.service || true
    journalctl -u hdm-web.service -n 60 --no-pager || true
    echo "HDM Web 服务未通过健康检查。" >&2
    exit 1
  fi

  printf '\nHDM Web 控制台服务已更新并启动。\n'
  printf '监听地址：%s:%s\n' "$host" "$port"
  printf '访问路径：%s/\n' "$base_path"
else
  printf '\nHDM Web 服务组件已准备，等待首次配置向导选择监听模式和端口后启动。\n'
fi
printf '服务状态：systemctl status hdm-web.service\n'
printf '配置入口：sudo hdm -> 3. 控制台配置\n'

printf 'HTTP / HTTPS 均可使用；公网 HTTP 不提供 TLS 传输加密。\n'
