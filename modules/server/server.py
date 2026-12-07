#!/usr/bin/env python3
"""Manage only HDM-owned RustDesk OSS containers on the local Docker daemon."""
import argparse
import base64
import fcntl
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time

BASE = Path("/var/lib/hdm/rustdesk-server")
IMAGE = "docker.io/rustdesk/rustdesk-server:latest"
LABEL = "org.jiuliu.hdm.rustdesk-server"
NAMES = {"hbbs": "hdm-rustdesk-hbbs", "hbbr": "hdm-rustdesk-hbbr"}
DOCKER = ["docker", "--host", "unix:///var/run/docker.sock"]

def docker(*args, capture=False, check=True):
    return subprocess.run([*DOCKER, *args], check=check, text=True,
                          stdout=subprocess.PIPE if capture else None,
                          stderr=subprocess.PIPE if capture else None)

def valid_host(value):
    try:
        addr = ipaddress.ip_address(value.strip("[]"))
        if addr.version != 4 or addr.is_unspecified or addr.is_multicast or addr.is_loopback:
            raise ValueError("需要可供客户端访问的 IP 或域名")
        return str(addr)
    except ValueError:
        if not re.fullmatch(r"(?=.{1,253}$)(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", value):
            raise ValueError("请输入客户端可访问的域名或 IP（不带协议、端口）")
        return value.lower()

def public_ipv4(value):
    try:
        addr = ipaddress.IPv4Address(value.strip())
        return str(addr) if addr.is_global and not addr.is_multicast and not addr.is_reserved else ""
    except ValueError:
        return ""

def detect_host():
    # Local route lookup sends no packet. Only query a fixed HTTPS IP service
    # if the preferred source is not globally routable (e.g. cloud NAT).
    try:
        result = subprocess.run(["ip", "-4", "route", "get", "1.1.1.1"],
                                capture_output=True, text=True, timeout=2, check=True)
        match = re.search(r"\bsrc\s+(\S+)", result.stdout)
        if match:
            address = public_ipv4(match.group(1))
            if address:
                return address
    except (OSError, subprocess.SubprocessError):
        pass
    conn = http.client.HTTPSConnection("api.ipify.org", timeout=4)
    try:
        conn.request("GET", "/", headers={"Accept": "text/plain"})
        response = conn.getresponse()
        if response.status == 200:
            return public_ipv4(response.read(64).decode("ascii"))
    except (OSError, ValueError, http.client.HTTPException):
        pass
    finally:
        conn.close()
    return ""


def valid_port(value):
    p = int(value)
    if not 1025 <= p <= 65532:
        raise ValueError("ID 端口必须在 1025–65532")
    return p

def valid_relay_port(value):
    p = int(value)
    # hbbr also binds an internal WebSocket listener at p+2, never published.
    if not 1025 <= p <= 65533:
        raise ValueError("中继端口必须在 1025–65533")
    return p

def relay_port(c):
    # Existing v5.2–5.4 deployments used ID+1. Never rewrite them implicitly.
    return c.get("relay_port", c["port"]+1)

def validate_ports(c):
    p = valid_port(c["port"])
    r = valid_relay_port(relay_port(c))
    if r in (p-1, p):
        raise RuntimeError("中继 TCP 端口不得与 NAT 检测或 ID TCP 端口重复")


def safe_dir(path, create=False):
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077:
        raise RuntimeError(f"不安全的目录（必须 root 专有 700）：{path}")

def config():
    path = BASE / "config.json"
    if not path.exists():
        return None
    safe_dir(BASE)
    if path.is_symlink() or path.stat().st_uid != 0 or path.stat().st_mode & 0o077:
        raise RuntimeError("拒绝不安全的服务端配置")
    c = json.loads(path.read_text())
    if (c["host"] != valid_host(c["host"]) or c["port"] != valid_port(c["port"])
            or c["bind"] not in ("0.0.0.0", "127.0.0.1")
            or not re.fullmatch(r"sha256:[a-f0-9]{64}", c["image"])):
        raise RuntimeError("服务端配置校验失败")
    if "relay_port" in c and type(c["relay_port"]) is not int:
        raise RuntimeError("中继端口配置必须为整数")
    validate_ports(c)
    return c

def save(c):
    with tempfile.NamedTemporaryFile(mode="w", dir=BASE, delete=False) as f:
        json.dump(c, f, ensure_ascii=False)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
        tmp = f.name
    os.replace(tmp, BASE / "config.json")

def inspect(role):
    name = NAMES[role]
    # List first: errors talking to Docker must not be interpreted as "absent".
    names = docker("ps", "-a", "--filter", f"name=^/{name}$", "--format", "{{.Names}}", capture=True).stdout.splitlines()
    if name not in names:
        return None
    data = json.loads(docker("container", "inspect", name, capture=True).stdout)[0]
    if (data["Config"].get("Labels") or {}).get(LABEL) != role:
        raise RuntimeError(f"同名容器 {name} 不属于 HDM；拒绝修改")
    mounts = data.get("Mounts", [])
    if not any(m["Type"] == "bind" and m["Source"] == str(BASE / "data") and m["Destination"] == "/root" for m in mounts):
        raise RuntimeError(f"{name} 数据目录不匹配，拒绝操作")
    return data

def pair():
    return {role: inspect(role) for role in NAMES}

def ports(c, role):
    p = c["port"]
    return [(p-1, "tcp"), (p, "tcp"), (p, "udp")] if role == "hbbs" else [(relay_port(c), "tcp")]

def check_ports(c):
    validate_ports(c)
    # Check available host ports before creating any containers.
    with_sockets = []
    try:
        for role in NAMES:
            for port, proto in ports(c, role):
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM if proto == "tcp" else socket.SOCK_DGRAM)
                with_sockets.append(s)
                try:
                    s.bind((c["bind"], port))
                except OSError as exc:
                    raise RuntimeError(f"端口 {port}/{proto} 已占用或无法绑定：{exc}") from exc
    finally:
        for s in with_sockets:
            s.close()

def pull():
    docker("pull", IMAGE)
    obj = json.loads(docker("image", "inspect", IMAGE, capture=True).stdout)[0]
    if obj["Os"] != "linux" or not any(re.fullmatch(r"(?:docker.io/)?rustdesk/rustdesk-server@sha256:[a-f0-9]{64}", d) for d in obj.get("RepoDigests", [])):
        raise RuntimeError("未取得官方镜像摘要，拒绝启动")
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", obj["Id"]):
        raise RuntimeError("镜像 ID 格式无效")
    return obj["Id"]

def remove(role):
    if inspect(role):
        docker("rm", "-f", NAMES[role])

def stop():
    existing = pair()
    for role in ("hbbr", "hbbs"):
        obj = existing[role]
        if obj and obj["State"]["Running"]:
            docker("stop", "--time", "15", NAMES[role])

def create(c, role):
    args = ["run", "-d", "--name", NAMES[role], "--label", f"{LABEL}={role}",
            "--restart", "unless-stopped", "--pull", "never", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges", "--log-opt", "max-size=10m",
            "--log-opt", "max-file=3", "--mount", f"type=bind,src={BASE / 'data'},dst=/root",
            "--workdir", "/root"]
    for port, proto in ports(c, role):
        args += ["-p", f"{c['bind']}:{port}:{port}/{proto}"]
    args += [c["image"], role, "-p", str(c["port"] if role == "hbbs" else relay_port(c)), "-k", "_"]
    if role == "hbbs":
        args += ["-r", f"{c['host']}:{relay_port(c)}"]
    docker(*args)

def key(protect=False):
    data = BASE / "data"
    safe_dir(data)
    private, public = data / "id_ed25519", data / "id_ed25519.pub"
    for file in (private, public):
        info = file.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0:
            raise RuntimeError("拒绝非普通或非 root 所有的密钥")
    if protect:
        private.chmod(0o600)
    elif private.stat().st_mode & 0o077:
        raise RuntimeError("私钥权限过宽，请重新启动服务端进行修复")
    value = public.read_text().strip()
    if len(base64.b64decode(value, validate=True)) != 32:
        raise RuntimeError("公钥格式无效")
    return value

def wait_ready(c, role, require_key=False):
    deadline = time.monotonic() + 25
    last = ""
    while time.monotonic() < deadline:
        obj = inspect(role)
        if obj and obj["State"]["Running"] and not obj["State"]["Restarting"]:
            try:
                if obj["Image"] != c["image"]:
                    raise RuntimeError("镜像与配置不符")
                for port, proto in ports(c, role):
                    bindings = obj["NetworkSettings"]["Ports"].get(f"{port}/{proto}", [])
                    if not any(b["HostIp"] == c["bind"] and b["HostPort"] == str(port) for b in bindings or []):
                        raise RuntimeError("端口映射不匹配")
                    if proto == "tcp":
                        with socket.create_connection(("127.0.0.1", port), timeout=1):
                            pass
                if require_key:
                    key(protect=True)
                time.sleep(1)
                obj = inspect(role)
                if obj and obj["State"]["Running"] and not obj["State"]["Restarting"]:
                    return
            except (OSError, RuntimeError, ValueError) as exc:
                last = str(exc)
        time.sleep(.5)
    raise RuntimeError(f"{role} 未通过本地启动检查：{last}；请查看服务日志")

def provision(c):
    safe_dir(BASE / "data", create=True)
    check_ports(c)
    # hbbs generates keys before hbbr is allowed to load the shared pair.
    create(c, "hbbs")
    wait_ready(c, "hbbs", True)
    create(c, "hbbr")
    wait_ready(c, "hbbr", True)

def start(c):
    existing = pair()
    if not all(existing.values()):
        if any(existing.values()):
            raise RuntimeError("容器不完整；使用一键部署/更新修复，保留数据")
        provision(c)
        return
    for role in ("hbbs", "hbbr"):
        obj = existing[role]
        if obj["Image"] != c["image"]:
            raise RuntimeError("现有镜像与保存配置不一致")
        if not obj["State"]["Running"]:
            docker("start", NAMES[role])
        wait_ready(c, role, True)

def backup():
    # Only when both services have stopped: SQLite and key pair stay consistent.
    safe_dir(BASE / "data")
    backups = BASE / "backups"
    safe_dir(backups, create=True)
    dest = Path(tempfile.mkdtemp(prefix="server-", dir=backups))
    shutil.copytree(BASE / "data", dest / "data", symlinks=True)
    if (BASE / "config.json").exists():
        shutil.copy2(BASE / "config.json", dest / "config.json")
    return dest

def replace(c, old):
    existing = pair()  # reject foreign objects before any mutation
    if old is None and any(existing.values()):
        raise RuntimeError("没有 HDM 配置但存在同名容器，拒绝接管")
    if old is None:
        check_ports(c)
    was_running = {role: bool(obj and obj["State"]["Running"]) for role, obj in existing.items()}
    stop()
    try:
        snapshot = backup() if old and (BASE / "data").exists() else None
    except Exception:
        for role in NAMES:
            if was_running[role]:
                docker("start", NAMES[role])
        raise
    try:
        for role in ("hbbr", "hbbs"):
            remove(role)
        provision(c)
        save(c)
    except Exception:
        # Don't erase any data if a rollback step fails; snapshot remains available.
        for role in ("hbbr", "hbbs"):
            remove(role)
        if old and snapshot:
            failed = Path(tempfile.mkdtemp(prefix="failed-", dir=BASE / "backups"))
            (BASE / "data").rename(failed / "data")
            shutil.copytree(snapshot / "data", BASE / "data", symlinks=True)
            save(old)
            if any(was_running.values()):
                provision(old)
                for role in NAMES:
                    if not was_running[role]:
                        docker("stop", NAMES[role])
            print(f"已恢复旧版本及数据；备份：{snapshot}", file=sys.stderr)
        raise

def status(c):
    if not c:
        print("尚未部署 HDM RustDesk Server OSS")
        return
    print(f"ID 服务器：{c['host']}:{c['port']}\n中继服务器：{c['host']}:{relay_port(c)}\n监听地址：{c['bind']}\n镜像：{c['image']}")
    for role, obj in pair().items():
        state = obj["State"]["Status"] if obj else "missing"
        print(f"{role}: {state}")
    print("本地容器状态不等于公网可达或客户端连接已验证。")

def client_config(c):
    print("\n========== RustDesk 客户端连接配置 ==========")
    print(f"ID 服务器：{c['host']}:{c['port']}")
    print(f"中继服务器：{c['host']}:{relay_port(c)}")
    print(f"Key：{key()}")
    print("API 服务器：留空")
    print("============================================")
    print("以上 Key 是公钥，不是私钥或远控密码。")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["deploy", "status", "start", "stop", "restart", "update", "uninstall", "client", "logs", "backup", "detect-host", "validate-host", "preflight"])
    parser.add_argument("--host")
    parser.add_argument("--port", type=valid_port, default=21116)
    parser.add_argument("--relay-port", type=valid_relay_port, default=21117)
    parser.add_argument("--bind", choices=["0.0.0.0", "127.0.0.1"], default="0.0.0.0")
    a = parser.parse_args()
    os.umask(0o077)
    if os.geteuid() != 0:
        raise RuntimeError("需要 root 权限")
    # Read-only input checks happen before Docker or package installation.
    if a.action == "detect-host":
        address = detect_host()
        if address:
            print(address)
            return 0
        return 2
    if a.action == "validate-host":
        print(valid_host(a.host or ""))
        return 0
    if a.action == "preflight":
        if BASE.exists() and config():
            raise RuntimeError("已有保存配置；请使用启动或更新，避免覆盖现有服务器")
        candidate = dict(host=valid_host(a.host or ""), port=a.port, relay_port=a.relay_port, bind=a.bind)
        try:
            check_ports(candidate)
        except RuntimeError as exc:
            print(f"RustDesk Server：{exc}", file=sys.stderr)
            return 3
        return 0
    if not BASE.exists() and a.action in ("status", "client"):
        print("尚未部署 HDM RustDesk Server OSS")
        return 0 if a.action == "status" else 2
    if not shutil.which("docker"):
        raise RuntimeError("未安装 Docker")
    docker("info", "--format", "{{.ServerVersion}}", capture=True)
    safe_dir(BASE, create=a.action == "deploy")
    if a.action == "status":
        status(config())
        return 0
    if a.action == "client":
        c = config()
        if not c:
            raise RuntimeError("尚未部署")
        client_config(c)
        return 0
    with (BASE / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        c = config()
        if a.action == "deploy":
            if c:
                raise RuntimeError("已有保存配置；请使用启动或更新，避免覆盖现有服务器")
            if not a.host:
                raise RuntimeError("必须指定客户端可达的地址")
            new = dict(host=valid_host(a.host), port=a.port, relay_port=a.relay_port, bind=a.bind)
            check_ports(new)
            new["image"] = pull()
            replace(new, None)
            status(new)
            client_config(new)
            print("本地启动验证通过；请手动确认防火墙/云安全组及外部客户端连通性。")
        elif not c:
            raise RuntimeError("尚未部署，请先一键部署")
        elif a.action == "start":
            start(c)
        elif a.action == "stop":
            stop()
        elif a.action == "restart":
            stop()
            start(c)
        elif a.action == "update":
            new = dict(c, image=pull())
            if new["image"] == c["image"] and all(pair().values()):
                print("已是当前官方镜像；不重启现有服务。")
            else:
                replace(new, c)
        elif a.action == "uninstall":
            pair()
            stop()
            for role in ("hbbr", "hbbs"):
                remove(role)
            print(f"已移除 HDM 容器；配置、密钥及数据库保留于 {BASE}。可使用启动恢复。")
        elif a.action == "logs":
            for role in NAMES:
                if inspect(role):
                    print(f"=== {role} ===", flush=True)
                    docker("logs", "--tail", "80", NAMES[role])
        elif a.action == "backup":
            running = {r: bool(o and o["State"]["Running"]) for r, o in pair().items()}
            stop()
            try:
                print(f"离线备份：{backup()}")
            finally:
                for role in NAMES:
                    if running[role]:
                        docker("start", NAMES[role])
                        wait_ready(c, role, True)
    return 0

if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"RustDesk Server：{exc}", file=sys.stderr)
        sys.exit(1)
