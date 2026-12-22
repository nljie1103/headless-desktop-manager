from __future__ import annotations
import hmac
import os
import stat
from pathlib import Path
from fastapi import Header, HTTPException, Request, status

def load_token(path: Path) -> bytes:
    """Open without following symlinks and validate ownership and permissions."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("token path must be a regular file")
            if info.st_mode & 0o077:
                raise ValueError("token file must not be accessible by group or others")
            if info.st_uid != os.getuid():
                raise ValueError("token file must be owned by the service account")
            token = stream.read(257).strip()
    except OSError as exc:
        raise RuntimeError(f"cannot read HDM Web token file: {exc.__class__.__name__}") from exc
    if not 32 <= len(token) <= 256:
        raise ValueError("token must contain 32 to 256 bytes")
    return token

def require_bearer(request: Request,
                   authorization: str | None = Header(default=None)) -> None:
    supplied = authorization[7:] if authorization and authorization.startswith("Bearer ") else None
    try:
        expected = load_token(request.app.state.settings.token_file)
    except (RuntimeError, ValueError, AttributeError):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="Web authentication is not configured")
    if not supplied or not hmac.compare_digest(supplied.encode(), expected):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="Authentication required",
                            headers={"WWW-Authenticate": "Bearer"})
