from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hdm_web.config import Settings


class DesktopConfigTests(unittest.TestCase):
    def test_vnc_target_defaults_to_loopback(self):
        with patch.dict(os.environ, {
            "HDM_WEB_HDM_EXECUTABLE": "/usr/local/bin/hdm",
            "HDM_WEB_TOKEN_FILE": "/tmp/hdm-token",
        }, clear=False):
            os.environ.pop("HDM_WEB_VNC_HOST", None)
            settings = Settings.from_env()
        self.assertEqual(settings.desktop_vnc_host, "127.0.0.1")
        self.assertEqual(settings.desktop_vnc_port, 5901)

    def test_vnc_target_rejects_public_ip(self):
        with patch.dict(os.environ, {
            "HDM_WEB_HDM_EXECUTABLE": "/usr/local/bin/hdm",
            "HDM_WEB_TOKEN_FILE": "/tmp/hdm-token",
            "HDM_WEB_VNC_HOST": "8.8.8.8",
        }, clear=False):
            with self.assertRaisesRegex(ValueError, "loopback"):
                Settings.from_env()

    def test_vnc_target_rejects_hostname_even_if_named_localhost(self):
        with patch.dict(os.environ, {
            "HDM_WEB_HDM_EXECUTABLE": "/usr/local/bin/hdm",
            "HDM_WEB_TOKEN_FILE": "/tmp/hdm-token",
            "HDM_WEB_VNC_HOST": "localhost",
        }, clear=False):
            with self.assertRaisesRegex(ValueError, "IP literal"):
                Settings.from_env()

    def test_vnc_port_is_bounded(self):
        with patch.dict(os.environ, {
            "HDM_WEB_HDM_EXECUTABLE": "/usr/local/bin/hdm",
            "HDM_WEB_TOKEN_FILE": "/tmp/hdm-token",
            "HDM_WEB_VNC_PORT": "70000",
        }, clear=False):
            with self.assertRaisesRegex(ValueError, "between 1 and 65535"):
                Settings.from_env()


if __name__ == "__main__":
    unittest.main()
