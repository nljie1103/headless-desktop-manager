from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hdm_web.updater import UpdateError, latest_release, _run_helper


class UpdaterMetadataTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.version = Path(self.tmp.name) / "VERSION"
        self.version.write_text("5.5.0\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def payload(self, **overrides):
        asset = {
            "name": "hdm-v5.6.0.tar.gz",
            "digest": "sha256:" + "a" * 64,
            "browser_download_url": "https://github.com/nljie1103/headless-desktop-manager/releases/download/v5.6.0/hdm-v5.6.0.tar.gz",
            "size": 123456,
        }
        release = {
            "tag_name": "v5.6.0",
            "name": "v5.6.0 · Web 在线更新",
            "body": "- Web 在线更新\\n- SHA256 校验",
            "draft": False,
            "prerelease": False,
            "published_at": "2026-12-23T00:00:00Z",
            "assets": [asset],
        }
        release.update(overrides)
        return release

    def test_returns_only_stable_release_metadata_and_verified_asset(self):
        raw = json.dumps(self.payload()).encode()
        with patch("hdm_web.updater.urllib.request.urlopen", return_value=io.BytesIO(raw)):
            result = latest_release(self.version)
        self.assertEqual(result["latest_version"], "5.6.0")
        self.assertTrue(result["update_available"])
        self.assertEqual(result["sha256"], "a" * 64)
        self.assertEqual(result["asset_size"], 123456)
        self.assertEqual(result["channel"], "stable")

    def test_rejects_asset_without_sha256(self):
        payload = self.payload()
        payload["assets"][0]["digest"] = ""
        with patch("hdm_web.updater.urllib.request.urlopen", return_value=io.BytesIO(json.dumps(payload).encode())):
            with self.assertRaises(UpdateError):
                latest_release(self.version)

    def test_rejects_download_url_with_query_or_path_suffix(self):
        for suffix in ("?redirect=https://evil.example", "/extra"):
            payload = self.payload()
            payload["assets"][0]["browser_download_url"] += suffix
            with patch("hdm_web.updater.urllib.request.urlopen", return_value=io.BytesIO(json.dumps(payload).encode())):
                with self.assertRaises(UpdateError):
                    latest_release(self.version)

    def test_rejects_download_url_outside_expected_release(self):
        payload = self.payload()
        payload["assets"][0]["browser_download_url"] = "https://evil.example/hdm.tar.gz"
        with patch("hdm_web.updater.urllib.request.urlopen", return_value=io.BytesIO(json.dumps(payload).encode())):
            with self.assertRaises(UpdateError):
                latest_release(self.version)

    def test_does_not_offer_prerelease(self):
        payload = self.payload(prerelease=True)
        with patch("hdm_web.updater.urllib.request.urlopen", return_value=io.BytesIO(json.dumps(payload).encode())):
            with self.assertRaises(UpdateError):
                latest_release(self.version)

    def test_equal_version_is_not_an_update(self):
        self.version.write_text("5.6.0", encoding="utf-8")
        payload = self.payload()
        with patch("hdm_web.updater.urllib.request.urlopen", return_value=io.BytesIO(json.dumps(payload).encode())):
            result = latest_release(self.version)
        self.assertFalse(result["update_available"])

    def test_helper_invocation_uses_fixed_sudo_argv_and_minimal_environment(self):
        completed = type("Result", (), {"returncode": 0, "stdout": '{"status":"idle"}', "stderr": ""})()
        with patch("hdm_web.updater.subprocess.run", return_value=completed) as run:
            result = _run_helper("status")
        self.assertEqual(result["status"], "idle")
        args, kwargs = run.call_args
        self.assertEqual(args[0], ["/usr/bin/sudo", "-n", "/usr/local/sbin/hdm-web-updater", "status"])
        self.assertFalse(kwargs["shell"])
        self.assertEqual(set(kwargs["env"]), {"PATH", "LANG", "LC_ALL"})

    def test_helper_rejects_unlisted_operations(self):
        with self.assertRaises(ValueError):
            _run_helper("arbitrary-command")

    def test_compares_semver_numerically(self):
        self.version.write_text("5.10.0", encoding="utf-8")
        payload = self.payload()
        with patch("hdm_web.updater.urllib.request.urlopen", return_value=io.BytesIO(json.dumps(payload).encode())):
            result = latest_release(self.version)
        self.assertFalse(result["update_available"])


if __name__ == "__main__":
    unittest.main()
