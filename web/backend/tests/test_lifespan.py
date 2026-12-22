from __future__ import annotations
import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from hdm_web.main import app, lifespan

class LifespanTests(unittest.TestCase):
    def run_lifespan(self):
        async def run():
            async with lifespan(app):
                self.assertIsNotNone(app.state.adapter)
        asyncio.run(run())

    def test_api_refuses_root(self):
        with patch("hdm_web.main.os.geteuid", return_value=0):
            with self.assertRaisesRegex(RuntimeError, "must never run as root"):
                self.run_lifespan()

    def test_api_refuses_missing_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            previous = os.environ.get("HDM_WEB_TOKEN_FILE")
            os.environ["HDM_WEB_TOKEN_FILE"] = str(Path(tmp) / "missing-token")
            try:
                with patch("hdm_web.main.os.geteuid", return_value=1000):
                    with self.assertRaisesRegex(RuntimeError, "Provision a private HDM Web token"):
                        self.run_lifespan()
            finally:
                if previous is None: os.environ.pop("HDM_WEB_TOKEN_FILE", None)
                else: os.environ["HDM_WEB_TOKEN_FILE"] = previous

    def test_api_starts_with_private_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            token = Path(tmp) / "token"
            token.write_bytes(b"test-token-that-is-long-enough-for-startup")
            token.chmod(0o600)
            previous_token = os.environ.get("HDM_WEB_TOKEN_FILE")
            previous_hdm = os.environ.get("HDM_WEB_HDM_EXECUTABLE")
            os.environ["HDM_WEB_TOKEN_FILE"] = str(token)
            os.environ["HDM_WEB_HDM_EXECUTABLE"] = "/usr/local/bin/hdm"
            try:
                with patch("hdm_web.main.os.geteuid", return_value=1000):
                    self.run_lifespan()
            finally:
                if previous_token is None: os.environ.pop("HDM_WEB_TOKEN_FILE", None)
                else: os.environ["HDM_WEB_TOKEN_FILE"] = previous_token
                if previous_hdm is None: os.environ.pop("HDM_WEB_HDM_EXECUTABLE", None)
                else: os.environ["HDM_WEB_HDM_EXECUTABLE"] = previous_hdm

if __name__ == "__main__":
    unittest.main()
