import asyncio
import unittest
from unittest.mock import Mock
from hdm_web.monitor import rates, Monitor


class MonitorTests(unittest.IsolatedAsyncioTestCase):
    async def test_shared_read(self):
        reader = Mock(return_value={"cpu": {"usage_percent": 0}})
        monitor = Monitor(reader)
        try:
            results = await asyncio.gather(*[monitor.read() for _ in range(8)])
            self.assertEqual(results[0]["cpu_history"], [0])
            reader.assert_called_once()
        finally:
            await monitor.close()

    def test_deltas_and_reset(self):
        previous = {"monotonic": 1, "ticks": [20, 10], "network": {"rx_bytes": 1, "tx_bytes": 8}}
        current = {"monotonic": 3, "ticks": [120, 85], "cpu": {"usage_percent": 0},
                   "network": {"rx_bytes": 4097, "tx_bytes": 1}}
        rates(current, previous)
        self.assertEqual(current["cpu"]["usage_percent"], 25)
        self.assertEqual(current["network"]["rx_bytes_per_second"], 2048)
        self.assertIsNone(current["network"]["tx_bytes_per_second"])
        current["network"]["names"] = ["eth1"]
        rates(current, previous)
        self.assertIsNone(current["network"]["rx_bytes_per_second"])
