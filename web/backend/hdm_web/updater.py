from __future__ import annotations

import json
import re
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit
from typing import Any

RELEASE_API = "https://api.github.com/repos/nljie1103/headless-desktop-manager/releases/latest"
HELPER = "/usr/local/sbin/hdm-web-updater"


class UpdateError(RuntimeError):
    pass


def _version(value: str) -> tuple[int, int, int] | None:
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", value)
    return tuple(map(int, match.groups())) if match else None


def latest_release(current_version_file: Path) -> dict[str, Any]:
    try:
        request = urllib.request.Request(
            RELEASE_API,
            headers={
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "HDM-Web-Updater",
            },
        )
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.loads(response.read(1_048_577))
    except (OSError, TimeoutError, urllib.error.URLError, json.JSONDecodeError) as exc:
        raise UpdateError("无法连接 GitHub 查询正式 Release，请检查网络后重试。") from exc
    if not isinstance(payload, dict) or payload.get("draft") or payload.get("prerelease"):
        raise UpdateError("GitHub 返回的最新版本不是可用的正式 Release。")
    tag = payload.get("tag_name")
    remote_version = _version(tag) if isinstance(tag, str) else None
    if not remote_version or not tag.startswith("v"):
        raise UpdateError("GitHub Release 版本标签无效。")
    assets = payload.get("assets")
    if not isinstance(assets, list):
        raise UpdateError("Release 未提供有效安装包。")
    expected_name = f"hdm-{tag}.tar.gz"
    matches = [
        item for item in assets
        if isinstance(item, dict) and item.get("name") == expected_name
    ]
    if len(matches) != 1:
        raise UpdateError("正式 Release 缺少唯一匹配的 HDM 安装包。")
    asset = matches[0]
    digest = asset.get("digest")
    url = asset.get("browser_download_url")
    size = asset.get("size")
    parsed_url = urlsplit(url) if isinstance(url, str) else None
    expected_path = f"/nljie1103/headless-desktop-manager/releases/download/{tag}/{expected_name}"
    if (
        not isinstance(digest, str)
        or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
        or parsed_url is None
        or parsed_url.scheme != "https"
        or parsed_url.netloc != "github.com"
        or parsed_url.path != expected_path
        or parsed_url.query
        or parsed_url.fragment
        or type(size) is not int
        or size <= 0
        or size > 100 * 1024 * 1024
    ):
        raise UpdateError("Release 安装包缺少可信 SHA256、有效下载地址或合理文件大小。")
    try:
        current = current_version_file.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise UpdateError("无法读取本机 HDM 版本文件。") from exc
    local_version = _version(current)
    if not local_version:
        raise UpdateError("本机 HDM 版本文件格式无效。")
    body = payload.get("body")
    return {
        "current_version": current,
        "latest_version": ".".join(map(str, remote_version)),
        "tag": tag,
        "update_available": remote_version > local_version,
        "release_name": str(payload.get("name") or tag)[:200],
        "release_notes": body[:12000] if isinstance(body, str) else "",
        "published_at": payload.get("published_at"),
        "asset_name": expected_name,
        "asset_size": size,
        "sha256": digest.removeprefix("sha256:"),
        "integrity": "GitHub Release asset SHA256",
        "channel": "stable",
    }


def privileged_status() -> dict[str, Any]:
    return _run_helper("status")


def start_install() -> dict[str, Any]:
    return _run_helper("install-release")


def installed_versions() -> dict[str, Any]:
    return _run_helper("versions")


def start_rollback(target=None) -> dict[str, Any]:
    return _run_helper("rollback-previous", target)


def _run_helper(operation: str, target=None) -> dict[str, Any]:
    if operation not in {"status", "versions", "install-release", "rollback-previous"}:
        raise ValueError("unsupported updater operation")
    try:
        result = subprocess.run(
            ["/usr/bin/sudo", "-n", HELPER, operation],
            input=(target or "") + "\n",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=620 if operation in {"install-release", "rollback-previous"} else 10,
            check=False,
            env={
                "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                "LANG": "C.UTF-8",
                "LC_ALL": "C.UTF-8",
            },
            shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise UpdateError("更新任务超时，旧版本状态请通过任务日志核实。") from exc
    except OSError as exc:
        raise UpdateError(f"无法启动受限更新代理：{exc.__class__.__name__}") from exc
    if result.returncode not in (0, 1, 3):
        raise UpdateError("无法访问受限更新代理。请按部署文档配置 Web 服务账户权限。")
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise UpdateError("更新代理返回了无效状态。") from exc
    if not isinstance(data, dict):
        raise UpdateError("更新代理返回了无效状态。")
    return data
