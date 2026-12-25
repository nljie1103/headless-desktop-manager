from __future__ import annotations

import asyncio
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from hdm_web.config import Settings
from hdm_web.desktop import DesktopTicketStore
from hdm_web.main import app
from hdm_web.traffic import DesktopTrafficController


class DesktopWebSocketRateLimitTests(unittest.TestCase):
    def test_vnc_to_browser_stream_is_actually_throttled(self):
        payload = b"R" * 16384
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port = server.getsockname()[1]

        def serve_vnc():
            connection, _ = server.accept()
            try:
                connection.sendall(payload)
                time.sleep(0.8)
            finally:
                connection.close()
                server.close()

        thread = threading.Thread(target=serve_vnc, daemon=True)
        thread.start()

        with tempfile.TemporaryDirectory() as directory:
            token_path = Path(directory) / "token"
            token_path.write_bytes(b"test-token-that-is-long-enough-for-websocket")
            token_path.chmod(0o600)
            app.state.settings = Settings(
                Path("/not-used-in-this-test"),
                token_path,
                desktop_vnc_host="127.0.0.1",
                desktop_vnc_port=port,
            )
            app.state.desktop_tickets = DesktopTicketStore()
            app.state.desktop_lock = asyncio.Lock()
            app.state.desktop_traffic = DesktopTrafficController()
            ticket, _ = app.state.desktop_tickets.issue()

            client = TestClient(app)
            headers = {"Authorization": "Bearer " + token_path.read_text()}
            configured = client.post(
                "/api/v1/desktop/bandwidth",
                headers=headers,
                json={"max_kbps": 256},
            )
            self.assertEqual(configured.status_code, 200)

            started = time.monotonic()
            received = bytearray()
            with patch("hdm_web.main.profile",return_value={"desktop":"external","protocol":"vnc"}), patch("hdm_web.main.vnc_listener_is_loopback", return_value=True):
                with client.websocket_connect(
                    "/api/v1/desktop/ws",
                    headers={"origin": "http://testserver"},
                    subprotocols=["binary", "hdm-ticket." + ticket],
                ) as websocket:
                    while len(received) < len(payload):
                        received.extend(websocket.receive_bytes())
            elapsed = time.monotonic() - started
            self.assertEqual(bytes(received), payload)
            self.assertGreaterEqual(elapsed, 0.35)

            metrics = client.get("/api/v1/desktop/metrics", headers=headers)
            self.assertEqual(metrics.status_code, 200)
            self.assertFalse(metrics.json()["active"])
            self.assertEqual(metrics.json()["total_tx_bytes"], len(payload))

        thread.join(timeout=2)
        self.assertFalse(thread.is_alive())


if __name__ == "__main__":
    unittest.main()
