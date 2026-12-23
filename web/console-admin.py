#!/usr/bin/env python3
from __future__ import annotations

import argparse
import getpass
import grp
import hashlib
import json
import os
import re
import secrets
import socket
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ENV_FILE = Path("/etc/hdm/web-console.env")
AUTH_FILE = Path("/etc/hdm/web-auth.json")
SERVICE = "hdm-web.service"
SERVICE_UNIT = Path("/etc/systemd/system/hdm-web.service")
USERNAME_RE = re.compile(r"[A-Za-z0-9_.-]{3,32}\Z")
PORT_MIN = 1024
PORT_MAX = 65535
SCRYPT_N = 1 << 14
SCRYPT_R = 8
SCRYPT_P = 1


def fail(message: str, code: int = 1) -> int:
    print(message, file=sys.stderr)
    return code


def ensure_root() -> None:
    if os.geteuid() != 0:
        raise RuntimeError("请使用 sudo 运行控制台配置。")


def read_env(path: Path = ENV_FILE, owner_uid: int = 0) -> dict[str, str]:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode) or info.st_uid != owner_uid:
        raise ValueError("控制台环境配置文件类型或所有者不安全。")
    if info.st_mode & 0o022:
        raise ValueError("控制台环境配置文件不能允许组或其他用户写入。")
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "=" not in stripped:
            raise ValueError("控制台环境配置文件格式错误。")
        key, value = stripped.split("=", 1)
        if not re.fullmatch(r"HDM_WEB_[A-Z0-9_]+", key) or not re.fullmatch(r"[A-Za-z0-9_./:-]*", value):
            raise ValueError("控制台环境配置包含不允许的内容。")
        values[key] = value
    return values


def auth_data(path: Path = AUTH_FILE) -> dict:
    info = path.lstat()
    expected_gid = grp.getgrnam("hdm-web").gr_gid
    if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode) or info.st_uid != 0 or info.st_gid != expected_gid:
        raise ValueError("登录认证文件类型或所有者不安全。")
    if stat.S_IMODE(info.st_mode) != 0o640:
        raise ValueError("登录认证文件权限必须为 0640。")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("登录认证文件格式无效。")
    if data.get("schema") != 1 or not USERNAME_RE.fullmatch(str(data.get("username", ""))):
        raise ValueError("登录认证文件格式无效。")
    if data.get("kdf") != "scrypt" or data.get("n") != SCRYPT_N or data.get("r") != SCRYPT_R or data.get("p") != SCRYPT_P:
        raise ValueError("登录认证算法参数不受支持。")
    salt = data.get("salt")
    password_hash = data.get("password_hash")
    if not isinstance(salt, str) or not isinstance(password_hash, str):
        raise ValueError("登录认证数据缺失。")
    try:
        salt_bytes = bytes.fromhex(salt)
        hash_bytes = bytes.fromhex(password_hash)
    except ValueError as exc:
        raise ValueError("登录认证数据不是有效十六进制。") from exc
    if len(salt_bytes) != 16 or len(hash_bytes) != 32:
        raise ValueError("登录认证数据长度无效。")
    return data


def make_auth(username: str, password: str) -> dict:
    if not USERNAME_RE.fullmatch(username):
        raise ValueError("用户名必须为 3–32 位字母、数字、点、下划线或连字符。")
    if not 12 <= len(password) <= 1024:
        raise ValueError("密码长度必须为 12–1024 个字符。")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32)
    return {
        "schema": 1,
        "username": username,
        "kdf": "scrypt",
        "n": SCRYPT_N,
        "r": SCRYPT_R,
        "p": SCRYPT_P,
        "salt": salt.hex(),
        "password_hash": digest.hex(),
    }


def atomic_write(path: Path, content: bytes, mode: int, uid: int, gid: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() or path.is_symlink():
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode):
            raise RuntimeError(f"拒绝覆盖非普通文件：{path}")
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temp = Path(temp_name)
    try:
        os.fchmod(fd, mode)
        os.fchown(fd, uid, gid)
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
        os.chmod(path, mode)
        os.chown(path, uid, gid)
    finally:
        temp.unlink(missing_ok=True)


def write_auth(data: dict, path: Path = AUTH_FILE) -> None:
    group = grp.getgrnam("hdm-web")
    content = (json.dumps(data, ensure_ascii=True, separators=(",", ":")) + "\n").encode()
    atomic_write(path, content, 0o640, 0, group.gr_gid)


def write_env(values: dict[str, str], path: Path = ENV_FILE) -> None:
    content = "".join(f"{key}={value}\n" for key, value in sorted(values.items())).encode()
    atomic_write(path, content, 0o600, 0, 0)


def service_healthy(port: int, timeout: float = 25) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            request = urllib.request.Request(f"http://127.0.0.1:{port}/api/v1/health")
            with urllib.request.urlopen(request, timeout=2) as response:
                if response.status == 200:
                    payload = json.loads(response.read(4096))
                    if payload.get("service") == "hdm-web-api":
                        return True
        except (OSError, urllib.error.URLError, ValueError):
            pass
        time.sleep(0.5)
    return False


def restart_service() -> None:
    result = subprocess.run(
        ["/usr/bin/systemctl", "restart", SERVICE],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=30,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError("无法重启 Web 控制台服务，请检查 systemctl 状态。")


def backup_bytes(path: Path) -> bytes:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode):
        raise RuntimeError(f"拒绝读取不安全配置文件：{path}")
    return path.read_bytes()


def restore_file(path: Path, data: bytes, mode: int, uid: int, gid: int) -> None:
    atomic_write(path, data, mode, uid, gid)


def configure() -> int:
    ensure_root()
    try:
        unit_info = SERVICE_UNIT.lstat()
    except FileNotFoundError:
        return fail("Web 控制台服务尚未安装。请先完成 HDM 安装。")
    if not stat.S_ISREG(unit_info.st_mode) or stat.S_ISLNK(unit_info.st_mode) or unit_info.st_uid != os.geteuid():
        raise ValueError("Web 控制台 systemd 单元类型或所有者不安全。")
    if unit_info.st_mode & 0o022:
        raise ValueError("Web 控制台 systemd 单元不能允许组或其他用户写入。")
    values = read_env()
    current_port = int(values.get("HDM_WEB_PORT", "8765"))
    current_auth = auth_data()
    current_username = current_auth["username"]

    print("\nHDM Web 控制台配置")
    print("监听地址固定为 127.0.0.1；远程访问必须使用 HTTPS 反向代理，可通过 FRP 转发。")
    raw_port = input(f"控制台端口 [{current_port}]: ").strip()
    try:
        port = current_port if not raw_port else int(raw_port)
    except ValueError as exc:
        raise ValueError("端口必须为数字。") from exc
    if not PORT_MIN <= port <= PORT_MAX:
        raise ValueError(f"端口必须在 {PORT_MIN}–{PORT_MAX} 之间。")
    raw_username = input(f"登录用户名 [{current_username}]: ").strip()
    username = raw_username or current_username
    if not USERNAME_RE.fullmatch(username):
        raise ValueError("用户名必须为 3–32 位字母、数字、点、下划线或连字符。")

    password = getpass.getpass("新密码（留空表示保持不变）: ")
    if password:
        confirmation = getpass.getpass("再次输入新密码: ")
        if password != confirmation:
            raise ValueError("两次输入的密码不一致。")
        new_auth = make_auth(username, password)
    else:
        new_auth = dict(current_auth)
        new_auth["username"] = username

    if port != current_port:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(("127.0.0.1", port))
            except OSError as exc:
                raise ValueError(f"端口 {port} 已被占用或无法绑定。") from exc

    changed = port != current_port or username != current_username or bool(password)
    if not changed:
        print("配置没有变化。")
        return 0

    old_env = backup_bytes(ENV_FILE)
    old_auth = backup_bytes(AUTH_FILE)
    auth_info = AUTH_FILE.stat()
    env_info = ENV_FILE.stat()
    values["HDM_WEB_PORT"] = str(port)
    try:
        write_auth(new_auth)
        write_env(values)
        restart_service()
        if not service_healthy(port):
            raise RuntimeError("Web 控制台重启后健康检查未通过。")
    except BaseException as original_error:
        restore_file(AUTH_FILE, old_auth, stat.S_IMODE(auth_info.st_mode), auth_info.st_uid, auth_info.st_gid)
        restore_file(ENV_FILE, old_env, stat.S_IMODE(env_info.st_mode), env_info.st_uid, env_info.st_gid)
        try:
            restart_service()
            if not service_healthy(current_port):
                raise RuntimeError("旧配置已恢复，但 Web 控制台健康检查仍未通过。")
        except Exception as rollback_error:
            raise RuntimeError(
                "新配置未生效，旧配置文件已恢复；但服务恢复检查失败，请检查 systemctl status hdm-web.service。"
            ) from rollback_error
        raise original_error

    print("\n控制台配置已更新并通过健康检查。")
    print(f"监听地址：http://127.0.0.1:{port}")
    print(f"登录用户名：{username}")
    print("密码：已安全更新" if password else "密码：保持不变")
    print("远程访问请将 FRP/反向代理目标指向 127.0.0.1 对应端口；公网访问必须使用 HTTPS。")
    return 0


def initialize_dev(path: Path) -> int:
    if path.exists() or path.is_symlink():
        raise RuntimeError(f"开发认证文件已存在，拒绝覆盖：{path}")
    username = "admin"
    password = secrets.token_urlsafe(20)
    data = make_auth(username, password)
    content = (json.dumps(data, separators=(",", ":")) + "\n").encode()
    atomic_write(path, content, 0o600, os.getuid(), os.getgid())
    print("HDM Web 本地开发登录凭据：")
    print(f"用户名：{username}")
    print(f"密码：{password}")
    print(f"认证文件：{path}")
    return 0


def initialize() -> int:
    ensure_root()
    if AUTH_FILE.exists():
        auth_data()
        print("HDM Web 登录认证已存在，未重置现有密码。")
        return 0
    username = "admin"
    password = secrets.token_urlsafe(20)
    write_auth(make_auth(username, password))
    print("HDM Web 控制台初始登录凭据（请立即保存）：")
    print(f"用户名：{username}")
    print(f"密码：{password}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--initialize-dev", action="store_true")
    parser.add_argument("--auth-file", type=Path, default=AUTH_FILE)
    args = parser.parse_args()
    try:
        if args.initialize_dev:
            return initialize_dev(args.auth_file)
        return initialize() if args.initialize else configure()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        return fail(str(exc))
    except (EOFError, KeyboardInterrupt):
        print("\n已取消。")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
