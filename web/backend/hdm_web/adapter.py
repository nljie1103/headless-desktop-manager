from __future__ import annotations
import json
import os
import subprocess
from typing import Any
from .config import Settings

class HDMCommandError(RuntimeError):
    pass

class HDMReadOnlyAdapter:
    """Narrow adapter to HDM's existing read-only CLI; never accepts user commands."""
    ALLOWED = {"--status-json", "--doctor-json", "--chain-json", "--resources-json", "--software-json"}

    def __init__(self, settings: Settings):
        self.settings = settings

    def _read_json(self, fixed_argument: str) -> dict[str, Any] | list[Any]:
        if fixed_argument not in self.ALLOWED:
            raise ValueError("unsupported read-only HDM operation")
        executable = self.settings.hdm_executable
        if not executable.is_file():
            raise HDMCommandError("HDM executable is unavailable")
        env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
               "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
               "HOME": os.environ.get("HOME", "/")}
        try:
            result = subprocess.run(
                [str(executable), fixed_argument], stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                encoding="utf-8", errors="replace",
                timeout=self.settings.command_timeout_seconds,
                check=False, env=env, shell=False)
        except subprocess.TimeoutExpired as exc:
            raise HDMCommandError("HDM status check timed out") from exc
        except OSError as exc:
            raise HDMCommandError(f"HDM status check could not start: {exc.__class__.__name__}") from exc
        if len(result.stdout.encode("utf-8")) > self.settings.max_report_bytes:
            raise HDMCommandError("HDM status report exceeded the size limit")
        if result.returncode != 0:
            raise HDMCommandError(f"HDM status check failed (exit {result.returncode})")
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise HDMCommandError("HDM returned invalid JSON") from exc
        if fixed_argument == "--chain-json":
            if not isinstance(payload, list):
                raise HDMCommandError("HDM returned an unexpected desktop-chain shape")
        elif not isinstance(payload, dict):
            raise HDMCommandError("HDM returned an unexpected report shape")
        return payload

    def overview(self) -> dict[str, Any]:
        return self._read_json("--status-json")

    def diagnosis(self) -> dict[str, Any]:
        return self._read_json("--doctor-json")

    def desktop_chain(self) -> list[Any]:
        return self._read_json("--chain-json")

    def software(self) -> dict[str, Any]:
        payload = self._read_json("--software-json")
        if not isinstance(payload, dict) or payload.get("schema") != 1 or not isinstance(payload.get("packages"), list) or not isinstance(payload.get("applications"), list):
            raise HDMCommandError("HDM returned an unexpected software inventory shape")
        return payload

    def resources(self) -> dict[str, Any]:
        payload = self._read_json("--resources-json")
        if not isinstance(payload, dict) or payload.get("schema") != 1:
            raise HDMCommandError("HDM returned an unexpected resource snapshot shape")
        return payload
