"""One sampler per web worker, shared by authenticated viewers."""
import asyncio
from collections import deque
from contextlib import suppress
import time

from .adapter import HDMCommandError


def rates(current, previous):
    if not previous:
        return
    dt = current.get("monotonic", 0) - previous.get("monotonic", 0)
    if not 0 < dt < 15:
        return
    now, old = current.get("ticks"), previous.get("ticks")
    if now and old and current.get("cpu"):
        total, idle = now[0] - old[0], now[1] - old[1]
        if 0 <= idle <= total and total:
            current["cpu"]["usage_percent"] = round(100 * (total - idle) / total, 2)
    net, last = current.get("network"), previous.get("network")
    if not net or not last:
        return
    for key in ("rx_bytes", "tx_bytes"):
        if key in net and key in last:
            delta = net[key] - last[key]
            net[key + "_per_second"] = (delta / dt if delta >= 0 and
                net.get("names") == last.get("names") else None)


class Monitor:
    def __init__(self, reader):
        self.reader = reader
        self.samples = deque(maxlen=90)
        self.latest = self.task = None
        self.lock = asyncio.Lock()
        self.last_view = self.last_good = 0

    async def collect(self):
        sample = await asyncio.to_thread(self.reader)
        if time.monotonic() - self.last_good > 15:
            self.latest = None
            self.samples.clear()
        rates(sample, self.latest)
        cpu = (sample.get("cpu") or {}).get("usage_percent")
        if cpu is not None:
            self.samples.append(cpu)
        self.latest = sample
        self.last_good = time.monotonic()

    async def run(self):
        while time.monotonic() - self.last_view < 60:
            await asyncio.sleep(2)
            try:
                await self.collect()
            except HDMCommandError:
                continue

    async def read(self):
        self.last_view = time.monotonic()
        async with self.lock:
            if not self.task or self.task.done():
                await self.collect()
                self.task = asyncio.create_task(self.run())
            if time.monotonic() - self.last_good > 8:
                raise HDMCommandError("资源采集超时，等待下一次采样")
            return {**self.latest, "cpu_history": list(self.samples)}

    async def close(self):
        if self.task:
            self.task.cancel()
            with suppress(asyncio.CancelledError):
                await self.task
