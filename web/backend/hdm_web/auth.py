from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import stat
import time
from pathlib import Path
from urllib.parse import urlsplit
from typing import Any

from fastapi import Header, HTTPException, Request, status


SESSION_COOKIE = "hdm_session"
SESSION_TTL_SECONDS = 12 * 60 * 60
SCRYPT_N = 1 << 14
SCRYPT_R = 8
SCRYPT_P = 1


def _read_private_json(path: Path) -> dict[str, Any]:
    flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_CLOEXEC", 0)
        | getattr(os, "O_NONBLOCK", 0)
    )
    try:
        fd = os.open(path, flags)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("authentication file must be a regular file")
            mode = stat.S_IMODE(info.st_mode)
            if info.st_uid == 0:
                allowed_groups = set(os.getgroups()) | {os.getgid()}
                if info.st_gid not in allowed_groups or mode != 0o640:
                    raise ValueError("root-owned authentication file must have mode 0640 and be readable by its service group")
            elif info.st_uid == os.getuid():
                if mode != 0o600:
                    raise ValueError("development authentication file must be private to the current user")
            else:
                raise ValueError("authentication file must be root-owned or owned by the service account")
            raw = stream.read(16_385)
    except OSError as exc:
        raise RuntimeError(f"cannot read HDM Web authentication file: {exc.__class__.__name__}") from exc
    if len(raw) > 16_384:
        raise ValueError("authentication file is too large")
    try:
        data = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("authentication file is invalid JSON") from exc
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise ValueError("unsupported authentication file schema")
    username = data.get("username")
    salt = data.get("salt")
    password_hash = data.get("password_hash")
    if not isinstance(username, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", username):
        raise ValueError("authentication username is invalid")
    if not isinstance(salt, str) or not isinstance(password_hash, str):
        raise ValueError("authentication password data is invalid")
    if len(salt) != 32 or len(password_hash) != 64:
        raise ValueError("authentication password data has an invalid length")
    try:
        bytes.fromhex(salt)
        bytes.fromhex(password_hash)
    except ValueError as exc:
        raise ValueError("authentication password data is not hexadecimal") from exc
    if (
        data.get("kdf") != "scrypt"
        or data.get("n") != SCRYPT_N
        or data.get("r") != SCRYPT_R
        or data.get("p") != SCRYPT_P
    ):
        raise ValueError("unsupported authentication password parameters")
    return data


def load_auth_config(path: Path) -> dict[str, Any]:
    return _read_private_json(path)


def verify_password(username: str, password: str, path: Path) -> bool:
    try:
        data = load_auth_config(path)
    except (RuntimeError, ValueError):
        return False
    username_matches = hmac.compare_digest(
        username.encode("utf-8"), data["username"].encode("utf-8")
    )
    try:
        supplied = hashlib.scrypt(
            password.encode("utf-8"),
            salt=bytes.fromhex(data["salt"]),
            n=SCRYPT_N,
            r=SCRYPT_R,
            p=SCRYPT_P,
            dklen=32,
        )
    except (ValueError, MemoryError):
        return False
    password_matches = hmac.compare_digest(supplied, bytes.fromhex(data["password_hash"]))
    return username_matches and password_matches


class SessionStore:
    def __init__(self, ttl_seconds: int = SESSION_TTL_SECONDS):
        self.ttl_seconds = ttl_seconds
        self._sessions: dict[str, tuple[str, float]] = {}

    def issue(self, username: str) -> str:
        self.prune()
        token = secrets.token_urlsafe(32)
        self._sessions[token] = (username, time.monotonic() + self.ttl_seconds)
        while len(self._sessions) > 512:
            self._sessions.pop(next(iter(self._sessions)))
        return token

    def username(self, token: str | None) -> str | None:
        if not token:
            return None
        record = self._sessions.get(token)
        if record is None:
            return None
        username, expires_at = record
        if expires_at <= time.monotonic():
            self._sessions.pop(token, None)
            return None
        return username

    def revoke(self, token: str | None) -> None:
        if token:
            self._sessions.pop(token, None)

    def prune(self) -> None:
        now = time.monotonic()
        for token, (_, expires_at) in list(self._sessions.items()):
            if expires_at <= now:
                self._sessions.pop(token, None)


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


def require_same_origin(request: Request) -> None:
    origin = request.headers.get("origin", "")
    host = request.headers.get("host", "")
    parsed = urlsplit(origin)
    if (
        not origin
        or not host
        or parsed.netloc.lower() != host.lower()
        or parsed.scheme not in {"http", "https"}
        or parsed.scheme != request.url.scheme
    ):
        raise HTTPException(status_code=403, detail="Same-origin request required.")
    if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise HTTPException(status_code=403, detail="HTTPS is required for remote console access.")


def require_bearer(
    request: Request,
    authorization: str | None = Header(default=None),
) -> None:
    cookie_token = request.cookies.get(SESSION_COOKIE)
    sessions = getattr(request.app.state, "sessions", None)
    if cookie_token and sessions and sessions.username(cookie_token):
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            require_same_origin(request)
        return

    supplied = authorization[7:] if authorization and authorization.startswith("Bearer ") else None
    try:
        expected = load_token(request.app.state.settings.token_file)
    except (RuntimeError, ValueError, AttributeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not supplied or not hmac.compare_digest(supplied.encode(), expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
