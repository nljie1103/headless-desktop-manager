from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hdm_web.desktop import DesktopTicketStore, vnc_listener_is_loopback


class DesktopTicketTests(unittest.TestCase):
    def test_ticket_is_single_use(self):
        store = DesktopTicketStore()
        ticket, ttl = store.issue()
        self.assertEqual(ttl, 30)
        self.assertTrue(store.consume(ticket))
        self.assertFalse(store.consume(ticket))

    def test_ticket_rejects_unknown_or_empty_values(self):
        store = DesktopTicketStore()
        self.assertFalse(store.consume(""))
        self.assertFalse(store.consume("not-issued"))

    def test_pending_ticket_limit(self):
        store = DesktopTicketStore(max_pending=1)
        store.issue()
        with self.assertRaisesRegex(RuntimeError, "Too many pending"):
            store.issue()

    def test_vnc_listener_requires_loopback_only_bindings(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = Path(tmp)
            header = "sl local_address rem_address st tx_queue rx_queue tr tm->when retrnsmt uid timeout inode\n"
            (proc / "tcp").write_text(
                header + "0: 0100007F:170D 00000000:0000 0A 00000000:00000000 00:00000000 00000000 1000 0 1\n"
            )
            self.assertTrue(vnc_listener_is_loopback(5901, proc))
            (proc / "tcp").write_text(
                header + "0: 00000000:170D 00000000:0000 0A 00000000:00000000 00:00000000 00000000 1000 0 1\n"
            )
            self.assertFalse(vnc_listener_is_loopback(5901, proc))

    def test_expired_ticket_is_rejected(self):
        store = DesktopTicketStore(ttl_seconds=1)
        ticket, _ = store.issue()
        with patch("hdm_web.desktop.time.monotonic", return_value=10**12):
            self.assertFalse(store.consume(ticket))


if __name__ == "__main__":
    unittest.main()
