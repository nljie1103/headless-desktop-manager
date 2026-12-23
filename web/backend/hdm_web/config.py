from __future__ import annotations
import ipaddress
import os
import re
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
    desktop_display: str = ":1"
    desktop_display_output: str = ""
    desktop_xauthority_file: str = ""
    auth_file: Path = Path("/etc/hdm/web-auth.json")
    cookie_secure: bool = False
    base_path: str = ""
    web_host: str = "127.0.0.1"

    @classmethod
    def from_env(cls) -> "Settings":
        executable = Path(os.environ.get("HDM_WEB_HDM_EXECUTABLE", "/usr/local/bin/hdm"))
        token_file = Path(os.environ.get("HDM_WEB_TOKEN_FILE", "/etc/hdm/web-token"))
        auth_file = Path(os.environ.get("HDM_WEB_AUTH_FILE", "/etc/hdm/web-auth.json"))
        timeout = int(os.environ.get("HDM_WEB_COMMAND_TIMEOUT", "12"))
        if not executable.is_absolute() or not token_file.is_absolute() or not auth_file.is_absolute():
            raise ValueError("HDM executable and authentication file paths must be absolute")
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
        desktop_display = os.environ.get("HDM_WEB_DISPLAY", ":1")
        if not re.fullmatch(r":[0-9]+(?:\.[0-9]+)?", desktop_display):
            raise ValueError("HDM_WEB_DISPLAY must be an X11 display number such as :1")
        desktop_display_output = os.environ.get("HDM_WEB_DISPLAY_OUTPUT", "")
        if desktop_display_output and not re.fullmatch(r"[A-Za-z0-9_.:-]{1,64}", desktop_display_output):
            raise ValueError("HDM_WEB_DISPLAY_OUTPUT contains invalid characters")
        xauthority_file = os.environ.get("HDM_WEB_XAUTHORITY_FILE", "")
        if xauthority_file and not Path(xauthority_file).is_absolute():
            raise ValueError("HDM_WEB_XAUTHORITY_FILE must be an absolute path")
        base_path = os.environ.get("HDM_WEB_BASE_PATH", "")
        if base_path and not re.fullmatch(r"/[A-Za-z0-9_-]{1,64}", base_path):
            raise ValueError("HDM_WEB_BASE_PATH must be one URL-safe segment of 1–64 characters")
        web_host = os.environ.get("HDM_WEB_HOST", "127.0.0.1")
        try:
            ipaddress.IPv4Address(web_host)
        except ValueError as exc:
            raise ValueError("HDM_WEB_HOST must be an IPv4 address, 0.0.0.0 or 127.0.0.1") from exc
        return cls(
            executable, token_file, timeout, 1_048_576, vnc_host, vnc_port,
            novnc_dir, desktop_display, desktop_display_output, xauthority_file,
            auth_file, os.environ.get("HDM_WEB_COOKIE_SECURE", "0") in {"1", "true", "yes"},
            base_path, web_host,
        )
