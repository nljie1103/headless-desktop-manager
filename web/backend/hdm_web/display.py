from __future__ import annotations

import os
import re
import shutil
import subprocess
from typing import Any


class DesktopDisplayError(RuntimeError):
    pass


class UnsupportedDesktopResolution(DesktopDisplayError):
    pass


class DesktopDisplayController:
    """Narrow XRandR controller for one local, unprivileged virtual desktop."""

    ALLOWED_RESOLUTIONS = frozenset({
        (800, 600), (1024, 768), (1280, 720), (1280, 800),
        (1280, 960), (1280, 1024), (1360, 768), (1366, 768),
        (1400, 1050), (1600, 900), (1600, 1200), (1680, 1050),
        (1920, 1080), (1920, 1200), (2560, 1440),
    })
    _DISPLAY_RE = re.compile(r"^:[0-9]+(?:\.[0-9]+)?$")
    _OUTPUT_RE = re.compile(
        r"^([A-Za-z0-9_.:-]+)\s+connected(?:\s+(primary))?(?:\s+([0-9]+)x([0-9]+)\+[0-9]+\+[0-9]+)?"
    )
    _MODE_RE = re.compile(r"^\s+([0-9]+)x([0-9]+)\s+(.+)$")
    _RESOLUTION_RE = re.compile(r"^([0-9]{3,4})x([0-9]{3,4})$")

    def __init__(
        self,
        display: str,
        preferred_output: str = "",
        xauthority_file: str = "",
        xrandr_path: str | None = None,
    ):
        self.display = str(display or "")
        self.preferred_output = str(preferred_output or "")
        self.xauthority_file = str(xauthority_file or "")
        self.xrandr_path = xrandr_path or shutil.which("xrandr", path="/usr/sbin:/usr/bin:/sbin:/bin")

    def _environment(self) -> dict[str, str]:
        if not self._DISPLAY_RE.fullmatch(self.display):
            raise DesktopDisplayError("本机 X11 DISPLAY 未配置或格式不受支持")
        if not self.xrandr_path:
            raise DesktopDisplayError("系统未安装 xrandr")
        env = {
            "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
            "LANG": "C",
            "LC_ALL": "C",
            "HOME": os.environ.get("HOME", "/"),
            "DISPLAY": self.display,
        }
        if self.xauthority_file:
            if not os.path.isabs(self.xauthority_file):
                raise DesktopDisplayError("XAUTHORITY 必须使用绝对路径")
            env["XAUTHORITY"] = self.xauthority_file
        return env

    def _run(self, arguments: list[str]) -> str:
        try:
            result = subprocess.run(
                [str(self.xrandr_path), *arguments],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
                check=False,
                env=self._environment(),
                shell=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise DesktopDisplayError("显示服务响应超时") from exc
        except OSError as exc:
            raise DesktopDisplayError("无法调用显示管理工具") from exc
        if result.returncode != 0:
            raise DesktopDisplayError("显示服务拒绝了分辨率操作")
        return result.stdout

    def _query(self) -> dict[str, Any]:
        output_text = self._run(["--query"])
        outputs: list[dict[str, Any]] = []
        current_output: dict[str, Any] | None = None

        for line in output_text.splitlines():
            match = self._OUTPUT_RE.match(line)
            if match:
                current_output = {
                    "name": match.group(1),
                    "primary": bool(match.group(2)),
                    "current": None,
                    "modes": set(),
                }
                if match.group(3) and match.group(4):
                    current_output["current"] = (int(match.group(3)), int(match.group(4)))
                outputs.append(current_output)
                continue
            if re.match(r"^[A-Za-z0-9_.:-]+\s+(?:disconnected|unknown)", line):
                current_output = None
                continue
            if current_output is None:
                continue
            mode_match = self._MODE_RE.match(line)
            if not mode_match:
                continue
            width, height = int(mode_match.group(1)), int(mode_match.group(2))
            current_output["modes"].add((width, height))
            if "*" in mode_match.group(3):
                current_output["current"] = (width, height)

        if self.preferred_output:
            selected = next(
                (item for item in outputs if item["name"] == self.preferred_output),
                None,
            )
            if selected is None:
                raise DesktopDisplayError("配置的虚拟显示输出当前不可用")
        elif outputs:
            primary_outputs = [item for item in outputs if item["primary"]]
            if len(primary_outputs) == 1:
                selected = primary_outputs[0]
            elif len(outputs) == 1:
                selected = outputs[0]
            else:
                raise DesktopDisplayError("检测到多个显示输出，请通过 HDM_WEB_DISPLAY_OUTPUT 明确指定")
        else:
            raise DesktopDisplayError("没有检测到已连接的虚拟显示输出")

        if not selected["modes"]:
            raise DesktopDisplayError("虚拟显示输出没有可用分辨率模式")
        current = selected["current"]
        modes = sorted(
            selected["modes"].intersection(self.ALLOWED_RESOLUTIONS),
            key=lambda item: (item[0] * item[1], item[0]),
        )
        return {
            "available": True,
            "display": self.display,
            "output": selected["name"],
            "current": f"{current[0]}x{current[1]}" if current else None,
            "available_modes": [f"{width}x{height}" for width, height in modes],
            "_output": selected["name"],
        }

    def status(self) -> dict[str, Any]:
        try:
            result = self._query()
            result.pop("_output", None)
            return result
        except DesktopDisplayError as exc:
            return {
                "available": False,
                "display": self.display or None,
                "output": None,
                "current": None,
                "available_modes": [],
                "reason": str(exc),
            }

    def set_resolution(
        self,
        resolution: str,
        expected_current: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(resolution, str):
            raise UnsupportedDesktopResolution("分辨率必须使用宽度x高度格式")
        match = self._RESOLUTION_RE.fullmatch(resolution)
        if not match:
            raise UnsupportedDesktopResolution("分辨率格式无效")
        width, height = int(match.group(1)), int(match.group(2))
        if expected_current is not None and (
            not isinstance(expected_current, str)
            or not self._RESOLUTION_RE.fullmatch(expected_current)
        ):
            raise UnsupportedDesktopResolution("预期当前分辨率格式无效")
        before = self._query()
        if (width, height) not in self.ALLOWED_RESOLUTIONS:
            raise UnsupportedDesktopResolution("该分辨率不在允许列表中")
        if resolution not in before["available_modes"]:
            raise UnsupportedDesktopResolution("当前虚拟显示服务不支持该分辨率")
        if expected_current is not None and before["current"] != expected_current:
            before.pop("_output", None)
            before["changed"] = False
            before["reason"] = "current_resolution_changed"
            return before
        if before["current"] == resolution:
            before.pop("_output", None)
            before["changed"] = False
            before["reason"] = "already_at_target"
            return before
        output_name = before.get("_output")
        if not isinstance(output_name, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,64}", output_name):
            raise DesktopDisplayError("无法安全识别虚拟显示输出")

        self._run(["--output", output_name, "--mode", resolution])
        after = self._query()
        if after["current"] != resolution:
            raise DesktopDisplayError("显示服务未确认切换到请求的分辨率")
        after.pop("_output", None)
        if expected_current is not None:
            after["changed"] = True
        return after
