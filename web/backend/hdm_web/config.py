from __future__ import annotations
import ipaddress
import os
from dataclasses import dataclass
from pathlib import Path

@dataclass(frozen=True)
class Settings:
    hdm_executable: Path
    token_file: Path
    command_timeout_seconds: int = 12
    max_report_bytes: int = 1_048_576
    desktop_vnc_host: str = "127.0.0.1"
    desktop_vnc_port: int = 5901
    novnc_dir: Path = Path("/usr/share/novnc")

    @classmethod
    def from_env(cls) -> "Settings":
        executable = Path(os.environ.get("HDM_WEB_HDM_EXECUTABLE", "/usr/local/bin/hdm"))
        token_file = Path(os.environ.get("HDM_WEB_TOKEN_FILE", "/etc/hdm/web-token"))
        timeout = int(os.environ.get("HDM_WEB_COMMAND_TIMEOUT", "12"))
        if not executable.is_absolute() or not token_file.is_absolute():
            raise ValueError("HDM executable and token file paths must be absolute")
        if not 1 <= timeout <= 30:
            raise ValueError("HDM_WEB_COMMAND_TIMEOUT must be between 1 and 30 seconds")
        vnc_host = os.environ.get("HDM_WEB_VNC_HOST", "127.0.0.1")
        try:
            if not ipaddress.ip_address(vnc_host).is_loopback:
                raise ValueError("HDM Web VNC target must be a loopback address")
        except ValueError as exc:
            raise ValueError("HDM Web VNC target must be a loopback IP literal") from exc
        vnc_port = int(os.environ.get("HDM_WEB_VNC_PORT", "5901"))
        if not 1 <= vnc_port <= 65535:
            raise ValueError("HDM_WEB_VNC_PORT must be between 1 and 65535")
        novnc_dir = Path(os.environ.get("HDM_WEB_NOVNC_DIR", "/usr/share/novnc"))
        if not novnc_dir.is_absolute():
            raise ValueError("HDM_WEB_NOVNC_DIR must be an absolute path")
        return cls(executable, token_file, timeout, 1_048_576, vnc_host, vnc_port, novnc_dir)
