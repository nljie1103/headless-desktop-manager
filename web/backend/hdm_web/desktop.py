from __future__ import annotations

import asyncio
import ipaddress
import secrets
import time
from pathlib import Path


class DesktopTicketStore:
    """In-memory, short-lived, single-use tickets for authenticated WebSocket upgrades."""

    def __init__(self, ttl_seconds: int = 30, max_pending: int = 16):
        self.ttl_seconds = ttl_seconds
        self.max_pending = max_pending
        self._tickets: dict[str, float] = {}

    def _prune(self, now: float) -> None:
        self._tickets = {ticket: expiry for ticket, expiry in self._tickets.items() if expiry > now}

    def issue(self) -> tuple[str, int]:
        now = time.monotonic()
        self._prune(now)
        if len(self._tickets) >= self.max_pending:
            raise RuntimeError("Too many pending desktop sessions")
        ticket = secrets.token_urlsafe(32)
        self._tickets[ticket] = now + self.ttl_seconds
        return ticket, self.ttl_seconds

    def consume(self, ticket: str) -> bool:
        if not ticket or len(ticket) > 128:
            return False
        now = time.monotonic()
        self._prune(now)
        expiry = self._tickets.pop(ticket, None)
        return expiry is not None and expiry > now


def _decode_proc_address(value: str, ipv6: bool) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        raw = bytes.fromhex(value)
        if ipv6:
            if len(raw) != 16:
                return None
            raw = b"".join(raw[index:index + 4][::-1] for index in range(0, 16, 4))
        else:
            if len(raw) != 4:
                return None
            raw = raw[::-1]
        return ipaddress.ip_address(raw)
    except ValueError:
        return None


def vnc_listener_is_loopback(port: int, proc_net: Path = Path("/proc/net")) -> bool:
    """Require every TCP listener on this port to be loopback-bound."""
    port_hex = f"{port:04X}"
    found = False
    for filename, ipv6 in (("tcp", False), ("tcp6", True)):
        try:
            lines = (proc_net / filename).read_text().splitlines()[1:]
        except OSError:
            continue
        for line in lines:
            fields = line.split()
            if len(fields) < 4 or fields[3] != "0A":
                continue
            try:
                address, local_port = fields[1].split(":", 1)
            except ValueError:
                continue
            if local_port.upper() != port_hex:
                continue
            found = True
            parsed = _decode_proc_address(address, ipv6)
            if parsed is None or not parsed.is_loopback:
                return False
    return found


async def can_connect_vnc(host: str, port: int, timeout: float = 2.0) -> bool:
    try:
        _reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
        writer.close()
        await writer.wait_closed()
        return True
    except (OSError, asyncio.TimeoutError):
        return False
