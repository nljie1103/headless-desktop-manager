from __future__ import annotations

import asyncio
import unittest
from unittest.mock import patch

from hdm_web.traffic import DesktopTrafficController


class DesktopTrafficControllerTests(unittest.IsolatedAsyncioTestCase):
    async def test_set_limit_and_live_byte_counters(self):
        controller = DesktopTrafficController()
        await controller.start_session()
        await controller.set_limit(2048)
        await controller.record_outgoing(4096)
        await controller.record_incoming(512)
        snapshot = await controller.snapshot()
        self.assertTrue(snapshot["active"])
        self.assertEqual(snapshot["limit_kbps"], 2048)
        self.assertEqual(snapshot["total_tx_bytes"], 4096)
        self.assertEqual(snapshot["total_rx_bytes"], 512)
        self.assertEqual(snapshot["tx_kbps"], 32.8)
        await controller.stop_session()
        self.assertFalse((await controller.snapshot())["active"])

    async def test_rejects_non_fixed_rate_limits(self):
        controller = DesktopTrafficController()
        for value in (1, 1234, -1, True):
            with self.assertRaises(ValueError):
                await controller.set_limit(value)

    async def test_outgoing_wait_obeys_selected_limit(self):
        controller = DesktopTrafficController()
        await controller.set_limit(256)
        start = asyncio.get_running_loop().time()
        await controller.wait_for_outgoing(controller.CHUNK_BYTES)
        elapsed = asyncio.get_running_loop().time() - start
        self.assertGreaterEqual(elapsed, 0.18)

    async def test_unlimited_mode_does_not_wait(self):
        controller = DesktopTrafficController()
        await controller.set_limit(0)
        start = asyncio.get_running_loop().time()
        await controller.wait_for_outgoing(65536)
        elapsed = asyncio.get_running_loop().time() - start
        self.assertLess(elapsed, 0.05)


if __name__ == "__main__":
    unittest.main()
