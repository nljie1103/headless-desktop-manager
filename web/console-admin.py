#!/usr/bin/env python3
from __future__ import annotations

import argparse
import ipaddress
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
    if not password:
        raise ValueError("密码不能为空。")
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


def service_healthy(host: str, port: int, base_path: str, timeout: float = 25) -> bool:
    deadline = time.monotonic() + timeout
    health_host = "127.0.0.1" if host == "0.0.0.0" else host
    health_path = f"{base_path.rstrip('/')}/api/v1/health"
    while time.monotonic() < deadline:
        try:
            request = urllib.request.Request(f"http://{health_host}:{port}{health_path}")
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(request, timeout=2) as response:
                if response.status == 200:
                    payload = json.loads(response.read(4096))
                    version = (Path(__file__).resolve().parents[1] / "VERSION").read_text().strip()
                    if payload.get("service") == "hdm-web-api" and payload.get("web_version") == version:
                        return True
        except (OSError, urllib.error.URLError, ValueError):
            pass
        time.sleep(0.5)
    return False


def service_is_active() -> bool:
    result = subprocess.run(
        ["/usr/bin/systemctl", "is-active", "--quiet", SERVICE],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        timeout=10, check=False,
    )
    return result.returncode == 0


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


def stop_service() -> None:
    result = subprocess.run(
        ["/usr/bin/systemctl", "stop", SERVICE],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, timeout=30, check=False,
    )
    if result.returncode != 0:
        raise RuntimeError("无法停止未通过健康检查的 Web 控制台服务。")


def backup_bytes(path: Path) -> bytes:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode):
        raise RuntimeError(f"拒绝读取不安全配置文件：{path}")
    return path.read_bytes()


def restore_file(path: Path, data: bytes, mode: int, uid: int, gid: int) -> None:
    atomic_write(path, data, mode, uid, gid)


def random_username() -> str:
    return f"hdm{secrets.randbelow(900000) + 100000}"


def random_access_path() -> str:
    return "/" + secrets.token_urlsafe(18)


def normalize_access_path(value: str) -> str:
    segment = value.strip().strip("/")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", segment):
        raise ValueError("访问目录必须为 1–64 位字母、数字、下划线或连字符，且只能包含一个目录段。")
    return "/" + segment


def normalize_advertise_host(value: str) -> str:
    host = value.strip()
    if not host or host.lower() in {"auto", "自动检测"}:
        return ""
    if "://" in host or "/" in host or ":" in host or len(host) > 253:
        raise ValueError("访问地址只能填写 IPv4 地址或域名，不要包含协议、端口或路径。")
    try:
        return str(ipaddress.IPv4Address(host))
    except ValueError:
        label = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
        if not re.fullmatch(rf"{label}(?:\.{label})*", host):
            raise ValueError("访问地址必须是有效 IPv4 地址或域名。")
        return host.lower()


def detect_public_ipv4() -> str | None:
    for url in (
        "https://api.ipify.org",
        "https://ipv4.icanhazip.com",
        "https://checkip.amazonaws.com",
    ):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "HDM-Console-Setup/1"})
            with urllib.request.urlopen(request, timeout=3) as response:
                candidate = response.read(128).decode("ascii", "ignore").strip()
            address = ipaddress.ip_address(candidate)
            if isinstance(address, ipaddress.IPv4Address) and address.is_global:
                return str(address)
        except (OSError, ValueError, urllib.error.URLError):
            continue
    try:
        result = subprocess.run(
            ["ip", "-4", "-o", "addr", "show", "scope", "global"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, timeout=3, check=False,
        )
        for line in result.stdout.splitlines():
            fields = line.split()
            if "inet" not in fields:
                continue
            address = ipaddress.IPv4Address(fields[fields.index("inet") + 1].split("/", 1)[0])
            if address.is_global:
                return str(address)
    except (OSError, ValueError, subprocess.SubprocessError, IndexError):
        pass
    return None


def detect_private_ipv4() -> str:
    try:
        route = subprocess.run(
            ["ip", "-4", "route", "get", "1.1.1.1"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, timeout=3, check=False,
        )
        fields = route.stdout.split()
        if "src" in fields:
            source = ipaddress.IPv4Address(fields[fields.index("src") + 1])
            if source.is_private and not source.is_loopback and not source.is_link_local:
                return str(source)
    except (OSError, ValueError, subprocess.SubprocessError, IndexError):
        pass
    try:
        result = subprocess.run(
            ["ip", "-4", "-o", "addr", "show", "scope", "global"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, timeout=3, check=False,
        )
        private = []
        for line in result.stdout.splitlines():
            fields = line.split()
            if "inet" not in fields:
                continue
            address = ipaddress.IPv4Address(fields[fields.index("inet") + 1].split("/", 1)[0])
            if address.is_private and not address.is_loopback and not address.is_link_local:
                private.append(str(address))
        if private:
            return private[0]
    except (OSError, ValueError, subprocess.SubprocessError, IndexError):
        pass
    return "127.0.0.1"


def display_address(values: dict[str, str]) -> tuple[str, bool]:
    advertised = values.get("HDM_WEB_ADVERTISE_HOST", "").strip()
    if advertised:
        return advertised, True
    host = values.get("HDM_WEB_HOST", "127.0.0.1")
    if host == "0.0.0.0":
        public_ip = detect_public_ipv4()
        if public_ip:
            return public_ip, True
        return detect_private_ipv4(), False
    return host, False


def diagnose():
    try:
        subprocess.run(["/usr/bin/systemctl","show",SERVICE,"-p","ActiveState","-p","Result",
                        "-p","ExecMainStatus","-p","NRestarts"],timeout=5,check=False)
        logs=subprocess.run(["/usr/bin/journalctl","-u",SERVICE,"-n","50","--no-pager","-o","cat"],
                            capture_output=True,text=True,timeout=5).stdout
        for pattern,hint in [("address already in use","端口被占用，请检查监听进程。"),
                             ("Cannot assign requested address","监听地址不属于当前主机。"),
                             ("Permission denied","请检查服务账户对安装目录和认证文件的权限。"),
                             ("ModuleNotFoundError","后端依赖缺失，请重新安装控制台服务。"),
                             ("start-limit-hit","服务触发了启动频率限制。"),
                             ("CHDIR","服务工作目录不存在或不可访问。"),
                             ("Failed at step EXEC","启动脚本或虚拟环境不可执行。")]:
            if pattern.lower() in logs.lower():
                print(hint)
                break
    except (OSError,subprocess.SubprocessError):
        pass
    print("详细日志请运行 journalctl -u hdm-web.service -n 40 --no-pager")


def repair_directory():
    # Validate the installed auth record before granting group traversal.
    auth_data()
    directory=AUTH_FILE.parent
    info=directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid or info.st_mode & 0o022:
        raise RuntimeError("控制台配置目录所有者或权限异常，拒绝自动修改。")
    os.chown(directory,0,grp.getgrnam("hdm-web").gr_gid)
    os.chmod(directory,0o710)


def interactive_root():
    return os.geteuid()==0 and sys.stdin.isatty() and sys.stdout.isatty()


def matches(auth, password):
    digest=hashlib.scrypt(password.encode(),salt=bytes.fromhex(auth["salt"]),
                          n=SCRYPT_N,r=SCRYPT_R,p=SCRYPT_P,dklen=32)
    return secrets.compare_digest(digest.hex(),auth["password_hash"])


def credential(action, data):
    args=["/usr/bin/systemd-creds","--name=hdm-console"]
    if action=="encrypt":
        args.append("--with-key=host")
    return subprocess.run([*args,action,"-","-"],input=data,capture_output=True,
                          check=True,timeout=10).stdout


def save_display_password(password):
    ensure_root()
    path=AUTH_FILE.with_name("web-password.cred")
    try:
        encrypted=credential("encrypt",password.encode())
        if not encrypted or credential("decrypt",encrypted)!=password.encode():
            raise ValueError()
        atomic_write(path,encrypted,0o600,0,0)
        return True
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError):
        print("无法保存加密副本，请检查 systemd-creds 和主机密钥。")
        return False


def display_password(auth):
    if not interactive_root():
        return None
    path=AUTH_FILE.with_name("web-password.cred")
    try:
        info=path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid or stat.S_IMODE(info.st_mode)!=0o600 or info.st_size>1048576:
            return None
        password=credential("decrypt",path.read_bytes()).decode()
        if matches(auth,password):
            return password
    except (OSError,ValueError,subprocess.SubprocessError):
        pass
    return None


def overview():
    ensure_root()
    while True:
        values=read_env()
        auth=auth_data()
        address,_=display_address(values)
        port=int(values.get("HDM_WEB_PORT","8765"))
        path=values.get("HDM_WEB_BASE_PATH","").rstrip("/")
        host=values.get("HDM_WEB_HOST","127.0.0.1")
        ok=service_is_active() and service_healthy(host,port,path,1)
        print(f"\nHDM控制台地址：http://{address}:{port}{path}/")
        print("用户名："+auth["username"])
        visible=display_password(auth)
        print("密码："+(visible or ("尚无可用副本，选 4 验证现有密码或选 2 重置" if interactive_root() else "请在 root 交互终端查看")))
        print("服务状态："+("健康" if ok else "未通过健康检查"))
        print("1. 更改配置\n2. 单独重置密码\n3. 修复目录权限并重启服务")
        if not visible and interactive_root():
            print("4. 验证现有密码并启用直接显示（本机加密保存）")
        print("0. 退出")
        action=input("请选择 > ").strip()
        if action in ("0","","q","Q"):
            return 0
        if action=="4" and not visible and interactive_root():
            password=input("现有登录密码：")
            if matches(auth,password):
                save_display_password(password)
            else:
                print("密码不正确，未保存。")
            continue
        if action=="1":
            return configure()
        if action=="2" and input("生成随机密码并注销现有会话？[y/N] ").lower()=="y":
            return configure(reset_only=True)
        if action=="3":
            try:
                repair_directory()
                subprocess.run(["/usr/bin/systemctl","daemon-reload"],check=True,timeout=20)
                subprocess.run(["/usr/bin/systemctl","reset-failed",SERVICE],timeout=10,check=False)
                restart_service()
                if not service_healthy(host,port,path):
                    diagnose()
            except (RuntimeError,OSError,subprocess.SubprocessError) as exc:
                print(exc)
                diagnose()


def configure(first_run: bool = False, reset_only: bool = False) -> int:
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
    current_host = values.get("HDM_WEB_HOST", "127.0.0.1")
    current_path = values.get("HDM_WEB_BASE_PATH") or random_access_path()
    current_auth = auth_data()
    current_username = current_auth["username"]
    setup_complete = values.get("HDM_WEB_SETUP_COMPLETE") == "1"

    if first_run and setup_complete:
        print("HDM Web 控制台首次配置已经完成。")
        return 0

    if reset_only:
        service_active=service_is_active()
        host,port,access_path=current_host,current_port,values.get("HDM_WEB_BASE_PATH","")
        advertise_host=values.get("HDM_WEB_ADVERTISE_HOST","")
        username,password=current_username,secrets.token_urlsafe(20)
    else:
        print("\nHDM Web 控制台首次设置" if first_run else "\nHDM Web 控制台配置")
        print("1. 映射到公网（监听所有 IPv4 网卡）")
        print("2. 只在内网访问（绑定内网 IPv4；没有内网地址时仅本机访问）")
        current_mode = "1" if current_host == "0.0.0.0" else "2"
        mode_default = "2" if first_run else current_mode
        raw_mode = input(f"请选择访问模式 [{mode_default}]: ").strip() or mode_default
        if raw_mode=="0":
            return 0
        if raw_mode not in {"1", "2"}:
            raise ValueError("访问模式只能选择 1 或 2。")
        host = "0.0.0.0" if raw_mode == "1" else detect_private_ipv4()

        service_active = service_is_active()
        while True:
            raw_port = input(f"控制台端口 [{8765 if first_run else current_port}]: ").strip()
            try:
                port = (8765 if first_run else current_port) if not raw_port else int(raw_port)
            except ValueError:
                print("端口必须为数字，请重新输入。")
                continue
            if not PORT_MIN <= port <= PORT_MAX:
                print(f"端口必须在 {PORT_MIN}–{PORT_MAX} 之间，请重新输入。")
                continue
            if port != current_port or not service_active:
                try:
                    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                        probe.bind(("0.0.0.0", port))
                except OSError:
                    print(f"端口 {port} 已被占用或无法绑定，请选择其他端口。")
                    continue
            break

        current_advertise_host = values.get("HDM_WEB_ADVERTISE_HOST", "")
        address_default = current_advertise_host or "自动检测"
        raw_advertise_host = input(f"访问地址（IPv4 或域名，输入 auto 自动检测） [{address_default}]: ").strip()
        advertise_host = normalize_advertise_host(raw_advertise_host) if raw_advertise_host else current_advertise_host

        path_default = current_path
        raw_path = input(f"访问目录（URL 路径，不含前后斜杠） [{path_default.lstrip('/')}]: ").strip()
        access_path = normalize_access_path(raw_path or path_default)

        if first_run:
            # Any incomplete setup is a first-run setup, even when /etc/hdm
            # survived a previous uninstall with legacy/stale FRESH=0 metadata.
            username_default = random_username()
            password_default = secrets.token_urlsafe(18)
        else:
            username_default = current_username
            password_default = ""

        raw_username = input(f"登录用户名 [{username_default}]: ").strip()
        username = raw_username or username_default
        if not USERNAME_RE.fullmatch(username):
            raise ValueError("用户名必须为 3–32 位字母、数字、点、下划线或连字符。")

        if first_run:
            raw_password = input(f"登录密码 [{password_default}]: ")
            password = raw_password or password_default
        else:
            password = input("新登录密码（留空表示保持现有密码）: ")

    if password:
        new_auth = make_auth(username, password)
    else:
        new_auth = dict(current_auth)
        new_auth["username"] = username

    changed = (
        port != current_port
        or host != current_host
        or access_path != values.get("HDM_WEB_BASE_PATH", "")
        or advertise_host != values.get("HDM_WEB_ADVERTISE_HOST", "")
        or username != current_username
        or bool(password)
        or not setup_complete
    )
    if not changed and service_active and service_healthy(host,port,access_path,1):
        print("配置没有变化。")
        return 0

    old_env = backup_bytes(ENV_FILE)
    old_auth = backup_bytes(AUTH_FILE)
    auth_info = AUTH_FILE.stat()
    env_info = ENV_FILE.stat()
    old_host = current_host
    old_path = values.get("HDM_WEB_BASE_PATH", "")
    values["HDM_WEB_HOST"] = host
    values["HDM_WEB_PORT"] = str(port)
    values["HDM_WEB_BASE_PATH"] = access_path
    values["HDM_WEB_ADVERTISE_HOST"] = advertise_host
    values.setdefault("HDM_WEB_COOKIE_SECURE","0")
    # Keep first-run state pending until the final URL and credentials have
    # actually been printed. If the terminal is interrupted, hdm can resume.
    values["HDM_WEB_SETUP_COMPLETE"] = "0" if first_run else "1"
    values["HDM_WEB_SETUP_FRESH"] = "0"

    try:
        write_auth(new_auth)
        if not reset_only:
            write_env(values)
        restart_service()
        if not service_healthy(host, port, access_path):
            raise RuntimeError("Web 控制台重启后健康检查未通过。")
    except BaseException as original_error:
        print(f"配置失败：{original_error}",file=sys.stderr)
        restore_file(AUTH_FILE, old_auth, stat.S_IMODE(auth_info.st_mode), auth_info.st_uid, auth_info.st_gid)
        restore_file(ENV_FILE, old_env, stat.S_IMODE(env_info.st_mode), env_info.st_uid, env_info.st_gid)
        try:
            if service_active:
                restart_service()
                if not service_healthy(old_host, current_port, old_path):
                    raise RuntimeError("旧配置已恢复，但 Web 控制台健康检查仍未通过。")
            else:
                stop_service()
        except Exception as rollback_error:
            raise RuntimeError(
                "新配置未生效，旧配置文件已恢复；但服务恢复检查失败，请检查 systemctl status hdm-web.service。"
            ) from rollback_error
        diagnose()
        raise original_error

    if password and interactive_root():
        save_display_password(password)
    address, public_ip_detected = display_address(values)
    print("\nHDM Web 控制台安装成功。" if first_run else "\nHDM Web 控制台配置已更新并通过健康检查。")
    print(f"HDM控制台地址：http://{address}:{port}{access_path}/")
    print(f"用户名：{username}")
    if password:
        print(f"密码：{password}")
    else:
        print("密码："+(display_password(new_auth) or "保持现有密码（未修改）"))
    if host == "0.0.0.0":
        print(f"监听地址：0.0.0.0:{port}（公网 IPv4）")
        if not public_ip_detected:
            print("未检测到公网 IPv4，当前显示内网地址；服务仍已监听所有 IPv4 网卡。")
        elif advertise_host:
            print("访问地址使用了手动填写的 IPv4 或域名。")
        print(f"请确认云服务器安全组和系统防火墙已放行 TCP {port}。")
    elif address == "127.0.0.1":
        print("未检测到内网 IPv4，当前仅允许本机访问。")
    else:
        print(f"监听地址：{host}:{port}（内网 IPv4）")
    print("HTTP 和 HTTPS 均可使用；若使用公网 HTTP，登录凭据和会话不会受到 TLS 加密保护。")
    if first_run:
        values["HDM_WEB_SETUP_COMPLETE"] = "1"
        values["HDM_WEB_SETUP_FRESH"] = "0"
        write_env(values)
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
    setup_pending = False
    if ENV_FILE.exists():
        setup_pending = read_env().get("HDM_WEB_SETUP_COMPLETE") != "1"
    username = random_username() if setup_pending else "admin"
    password = secrets.token_urlsafe(20)
    write_auth(make_auth(username, password))
    if setup_pending:
        print("HDM Web 临时认证记录已创建；首次设置完成后将替换随机账号和密码。")
    else:
        print("HDM Web 控制台初始登录凭据（请立即保存）：")
        print(f"用户名：{username}")
        print(f"密码：{password}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--first-run", action="store_true")
    parser.add_argument("--initialize-dev", action="store_true")
    parser.add_argument("--auth-file", type=Path, default=AUTH_FILE)
    args = parser.parse_args()
    try:
        if args.initialize_dev:
            return initialize_dev(args.auth_file)
        if args.initialize:
            return initialize()
        ensure_root()
        repair_directory()
        if args.first_run:
            return configure(first_run=True)
        if ENV_FILE.exists() and read_env().get("HDM_WEB_SETUP_COMPLETE") != "1":
            return configure(first_run=True)
        return overview()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        return fail(str(exc))
    except (EOFError, KeyboardInterrupt):
        print("\n已取消。")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
