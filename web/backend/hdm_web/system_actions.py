from __future__ import annotations

import json
import re
import subprocess
from typing import Any

HELPER = "/usr/local/sbin/hdm-web-system"
SUDO = "/usr/bin/sudo"
PACKAGE_RE = re.compile(r"[a-z0-9][a-z0-9+.-]{0,127}\Z")


class SystemActionError(RuntimeError):
    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.status_code = status_code


def _call(arguments: list[str], timeout: int = 30, data=None) -> dict[str, Any]:
    try:
        result = subprocess.run(
            [SUDO, "-n", HELPER, *arguments],
            **({"stdin":subprocess.DEVNULL} if data is None else {"input":json.dumps(data,ensure_ascii=False)}),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            env={
                "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                "HOME": "/var/lib/hdm-web",
                "LANG": "C.UTF-8",
                "LC_ALL": "C.UTF-8",
            },
            shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise SystemActionError("系统操作代理响应超时。") from exc
    except OSError as exc:
        raise SystemActionError(f"无法启动受限系统操作代理：{exc.__class__.__name__}") from exc
    if result.returncode != 0:
        try:
            detail = json.loads(result.stderr)
            message = detail.get("error") if isinstance(detail, dict) else None
            code = detail.get("code") if isinstance(detail, dict) else None
        except (json.JSONDecodeError, TypeError):
            message, code = None, None
        if not message and ("sudo:" in result.stderr or "Unsupported operation" in result.stderr):
            message="无法调用对应的系统代理，请在主机执行 sudo hdm --sync-web 后刷新页面。"
        raise SystemActionError(
            message if isinstance(message, str) else "受限系统操作失败。",
            code if isinstance(code, int) and 400 <= code <= 599 else 503,
        )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise SystemActionError("系统操作代理返回了无效数据。") from exc
    if not isinstance(payload, dict):
        raise SystemActionError("系统操作代理返回了非预期的数据结构。")
    return payload


def _validate(action: str, package: str) -> tuple[str, str]:
    if action not in {"install", "remove"}:
        raise SystemActionError("不支持的软件包操作。", 422)
    if not isinstance(package, str) or not PACKAGE_RE.fullmatch(package):
        raise SystemActionError("软件包名称无效，只接受 Debian 软件包名称。", 422)
    return action, package


def plan(action: str, package: str) -> dict[str, Any]:
    action, package = _validate(action, package)
    return _call([f"plan-{action}", package], timeout=140)


def start(action: str, package: str, plan_hash: str) -> dict[str, Any]:
    action, package = _validate(action, package)
    if not isinstance(plan_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", plan_hash):
        raise SystemActionError("操作预览标识无效，请重新生成预览。", 422)
    return _call([f"start-{action}", package, plan_hash], timeout=150)


def status() -> dict[str, Any]:
    return _call(["status"], timeout=12)


def history():
    return _call(["history"])


def rustdesk(action):
    if action not in {"status", "start", "stop", "restart"}:
        raise SystemActionError("不支持的操作。", 422)
    return _call(["rustdesk", action], timeout=40)


def launch(identifier):
    if not re.fullmatch(r"usr/(?:local/)?share/applications/[a-zA-Z0-9_.+-]+\.desktop", identifier):
        raise SystemActionError("无效的桌面应用入口。", 422)
    return _call(["launch", identifier])
