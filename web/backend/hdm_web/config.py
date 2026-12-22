from __future__ import annotations
import os
from dataclasses import dataclass
from pathlib import Path

@dataclass(frozen=True)
class Settings:
    hdm_executable: Path
    token_file: Path
    command_timeout_seconds: int = 12
    max_report_bytes: int = 1_048_576

    @classmethod
    def from_env(cls) -> "Settings":
        executable = Path(os.environ.get("HDM_WEB_HDM_EXECUTABLE", "/usr/local/bin/hdm"))
        token_file = Path(os.environ.get("HDM_WEB_TOKEN_FILE", "/etc/hdm/web-token"))
        timeout = int(os.environ.get("HDM_WEB_COMMAND_TIMEOUT", "12"))
        if not executable.is_absolute() or not token_file.is_absolute():
            raise ValueError("HDM executable and token file paths must be absolute")
        if not 1 <= timeout <= 30:
            raise ValueError("HDM_WEB_COMMAND_TIMEOUT must be between 1 and 30 seconds")
        return cls(executable, token_file, timeout)
