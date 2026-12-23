from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hdm_web.config import Settings


class DesktopConfigTests(unittest.TestCase):
    def test_auth_file_defaults_to_private_etc_path_and_cookie_secure_is_configurable(self):
        with patch.dict(os.environ, {
            "HDM_WEB_HDM_EXECUTABLE": "/usr/local/bin/hdm",
            "HDM_WEB_TOKEN_FILE": "/tmp/hdm-token",
            "HDM_WEB_AUTH_FILE": "/etc/hdm/web-auth.json",
            "HDM_WEB_COOKIE_SECURE": "1",
        }, clear=False):
            settings = Settings.from_env()
        self.assertEqual(settings.auth_file, Path("/etc/hdm/web-auth.json"))
        self.assertTrue(settings.cookie_secure)

    def test_access_path_and_public_bind_host_are_validated(self):
        with patch.dict(os.environ, {
            "HDM_WEB_HDM_EXECUTABLE": "/usr/local/bin/hdm",
            "HDM_WEB_TOKEN_FILE": "/tmp/hdm-token",
            "HDM_WEB_HOST": "0.0.0.0",
            "HDM_WEB_BASE_PATH": "/Abc_def-12345678",
        }, clear=False):
            settings = Settings.from_env()
        self.assertEqual(settings.web_host, "0.0.0.0")
        self.assertEqual(settings.base_path, "/Abc_def-12345678")

    def test_access_path_rejects_nested_or_unsafe_paths(self):
        with patch.dict(os.environ, {
            "HDM_WEB_HDM_EXECUTABLE": "/usr/local/bin/hdm",
            "HDM_WEB_TOKEN_FILE": "/tmp/hdm-token",
            "HDM_WEB_BASE_PATH": "/one/two",
        }, clear=False):
            with self.assertRaisesRegex(ValueError, "BASE_PATH"):
                Settings.from_env()

    def test_web_host_must_be_an_ipv4_literal(self):
        with patch.dict(os.environ, {
            "HDM_WEB_HDM_EXECUTABLE": "/usr/local/bin/hdm",
            "HDM_WEB_TOKEN_FILE": "/tmp/hdm-token",
            "HDM_WEB_HOST": "example.com",
        }, clear=False):
            with self.assertRaisesRegex(ValueError, "IPv4"):
                Settings.from_env()

    def test_vnc_target_defaults_to_loopback(self):
        with patch.dict(os.environ, {
            "HDM_WEB_HDM_EXECUTABLE": "/usr/local/bin/hdm",
            "HDM_WEB_TOKEN_FILE": "/tmp/hdm-token",
        }, clear=False):
            os.environ.pop("HDM_WEB_VNC_HOST", None)
            settings = Settings.from_env()
        self.assertEqual(settings.desktop_vnc_host, "127.0.0.1")
        self.assertEqual(settings.desktop_vnc_port, 5901)

    def test_display_defaults_to_the_xvnc_display(self):
        with patch.dict(os.environ, {
            "HDM_WEB_HDM_EXECUTABLE": "/usr/local/bin/hdm",
            "HDM_WEB_TOKEN_FILE": "/tmp/hdm-token",
        }, clear=False):
            os.environ.pop("HDM_WEB_DISPLAY", None)
            os.environ.pop("HDM_WEB_XAUTHORITY_FILE", None)
            settings = Settings.from_env()
        self.assertEqual(settings.desktop_display, ":1")
        self.assertEqual(settings.desktop_display_output, "")
        self.assertEqual(settings.desktop_xauthority_file, "")

    def test_display_output_rejects_injected_values(self):
        with patch.dict(os.environ, {
            "HDM_WEB_HDM_EXECUTABLE": "/usr/local/bin/hdm",
            "HDM_WEB_TOKEN_FILE": "/tmp/hdm-token",
            "HDM_WEB_DISPLAY_OUTPUT": "VNC-0;touch /tmp/pwned",
        }, clear=False):
            with self.assertRaisesRegex(ValueError, "invalid characters"):
                Settings.from_env()

    def test_xauthority_path_must_be_absolute(self):
        with patch.dict(os.environ, {
            "HDM_WEB_HDM_EXECUTABLE": "/usr/local/bin/hdm",
            "HDM_WEB_TOKEN_FILE": "/tmp/hdm-token",
            "HDM_WEB_XAUTHORITY_FILE": "relative/.Xauthority",
        }, clear=False):
            with self.assertRaisesRegex(ValueError, "absolute path"):
                Settings.from_env()

    def test_display_rejects_injected_display_values(self):
        with patch.dict(os.environ, {
            "HDM_WEB_HDM_EXECUTABLE": "/usr/local/bin/hdm",
            "HDM_WEB_TOKEN_FILE": "/tmp/hdm-token",
            "HDM_WEB_DISPLAY": ":1;touch /tmp/pwned",
        }, clear=False):
            with self.assertRaisesRegex(ValueError, "X11 display"):
                Settings.from_env()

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
