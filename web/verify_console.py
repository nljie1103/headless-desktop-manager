"""Check the process serving the console, including the HTML actually delivered."""
import ipaddress
import json
from pathlib import Path
import re
import subprocess
import time
import urllib.request


def check(root, endpoint, version, legacy=False):
    pid = subprocess.check_output(["/usr/bin/systemctl", "show", "-p", "MainPID", "--value",
                                   "hdm-web.service"], timeout=3, text=True).strip()
    if not pid.isdecimal() or pid == "0":
        raise ValueError("网页服务尚未启动")
    if Path(f"/proc/{pid}/cwd").resolve(strict=True) != root / "web/backend":
        raise ValueError("网页进程仍在其他版本目录")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(endpoint + "/api/v1/health", timeout=2) as response:
        data = json.loads(response.read(4096))
    if data.get("service") != "hdm-web-api" or data.get("status") != "ok":
        raise ValueError("健康检查响应异常")
    if not legacy and data.get("web_version") != version:
        raise ValueError("后端版本不符")
    with opener.open(endpoint + "/", timeout=2) as response:
        html = response.read(65536).decode()
    if not legacy and f'name="hdm-version" content="{version}"' not in html:
        raise ValueError("网页版本不符")


def verify():
    root = Path("/opt/hdm/current").resolve(strict=True)
    version = (root / "VERSION").read_text().strip()
    legacy = tuple(map(int, version.split("."))) < (5, 6, 16)
    cfg = dict(line.split("=", 1) for line in Path("/etc/hdm/web-console.env").read_text().splitlines()
               if line.startswith("HDM_WEB_") and "=" in line)
    host = str(ipaddress.IPv4Address(cfg.get("HDM_WEB_HOST") or "127.0.0.1"))
    if host == "0.0.0.0":
        host = "127.0.0.1"
    port = int(cfg.get("HDM_WEB_PORT", "8765"))
    prefix = cfg.get("HDM_WEB_BASE_PATH", "")
    if prefix and not re.fullmatch(r"/[a-zA-Z0-9_-]{1,64}", prefix):
        raise ValueError("访问路径无效")
    end = time.monotonic() + 25
    while True:
        try:
            check(root, f"http://{host}:{port}{prefix}", version, legacy)
            if root != Path("/opt/hdm/current").resolve(strict=True):
                raise ValueError("版本再次变更")
            return version
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            if time.monotonic() >= end:
                cause = str(exc) if isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError) else "服务未响应"
                raise SystemExit(f"控制台 v{version} 校验失败，{cause}。请检查 hdm-web.service。") from None
            time.sleep(0.5)


if __name__ == "__main__":
    print("HDM Web v" + verify() + " 进程与页面检查通过")
