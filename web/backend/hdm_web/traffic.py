from __future__ import annotations

import asyncio
import time
from collections import deque


class DesktopTrafficController:
    """Per-process controller for the single authenticated desktop stream."""

    ALLOWED_LIMITS_KBPS = frozenset({0, 256, 512, 1024, 2048, 4096, 8192, 16384, 32768})
    CHUNK_BYTES = 8192

    def __init__(self):
        self._lock = asyncio.Lock()
        self._limit_kbps = 0
        self._tokens = 0.0
        self._last_refill = time.monotonic()
        self._active = False
        self._tx_total = 0
        self._rx_total = 0
        self._tx_samples: deque[tuple[float, int]] = deque()
        self._rx_samples: deque[tuple[float, int]] = deque()

    async def start_session(self) -> None:
        async with self._lock:
            self._active = True
            self._tokens = 0.0
            self._last_refill = time.monotonic()
            self._tx_total = 0
            self._rx_total = 0
            self._tx_samples.clear()
            self._rx_samples.clear()

    async def stop_session(self) -> None:
        async with self._lock:
            self._active = False

    async def set_limit(self, limit_kbps: int) -> dict:
        if type(limit_kbps) is not int or limit_kbps not in self.ALLOWED_LIMITS_KBPS:
            raise ValueError("码率上限必须从允许的固定档位中选择")
        async with self._lock:
            self._limit_kbps = limit_kbps
            self._tokens = 0.0
            self._last_refill = time.monotonic()
        return await self.snapshot()

    async def get_limit(self) -> int:
        async with self._lock:
            return self._limit_kbps

    async def wait_for_outgoing(self, amount: int) -> None:
        if amount <= 0:
            return
        while True:
            async with self._lock:
                limit = self._limit_kbps
                if limit == 0:
                    return
                rate_bytes_per_second = limit * 1000 / 8
                capacity = max(float(self.CHUNK_BYTES), rate_bytes_per_second * 0.25)
                now = time.monotonic()
                elapsed = max(0.0, now - self._last_refill)
                self._tokens = min(capacity, self._tokens + elapsed * rate_bytes_per_second)
                self._last_refill = now
                if self._tokens >= amount:
                    self._tokens -= amount
                    return
                delay = (amount - self._tokens) / rate_bytes_per_second
                self._tokens = 0.0
            await asyncio.sleep(delay)

    async def record_outgoing(self, amount: int) -> None:
        await self._record(amount, outgoing=True)

    async def record_incoming(self, amount: int) -> None:
        await self._record(amount, outgoing=False)

    async def _record(self, amount: int, outgoing: bool) -> None:
        if amount <= 0:
            return
        now = time.monotonic()
        async with self._lock:
            samples = self._tx_samples if outgoing else self._rx_samples
            if outgoing:
                self._tx_total += amount
            else:
                self._rx_total += amount
            samples.append((now, amount))
            cutoff = now - 5.0
            while samples and samples[0][0] < cutoff:
                samples.popleft()

    async def snapshot(self) -> dict:
        now = time.monotonic()
        async with self._lock:
            cutoff = now - 1.0
            while self._tx_samples and self._tx_samples[0][0] < now - 5.0:
                self._tx_samples.popleft()
            while self._rx_samples and self._rx_samples[0][0] < now - 5.0:
                self._rx_samples.popleft()
            tx_bytes = sum(size for stamp, size in self._tx_samples if stamp >= cutoff)
            rx_bytes = sum(size for stamp, size in self._rx_samples if stamp >= cutoff)
            return {
                "active": self._active,
                "limit_kbps": self._limit_kbps,
                "tx_bytes_per_second": tx_bytes,
                "rx_bytes_per_second": rx_bytes,
                "tx_kbps": round(tx_bytes * 8 / 1000, 1),
                "rx_kbps": round(rx_bytes * 8 / 1000, 1),
                "total_tx_bytes": self._tx_total,
                "total_rx_bytes": self._rx_total,
            }
