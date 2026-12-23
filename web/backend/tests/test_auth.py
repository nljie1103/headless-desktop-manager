from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from hdm_web.auth import SessionStore, load_auth_config, load_token, verify_password


class AuthTests(unittest.TestCase):
    def test_private_owned_token_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "token"
            path.write_bytes(b"x" * 48)
            path.chmod(0o600)
            self.assertEqual(load_token(path), b"x" * 48)

    def test_rejects_permissive_token_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "token"
            path.write_bytes(b"x" * 48)
            path.chmod(0o644)
            with self.assertRaises(ValueError):
                load_token(path)

    def test_rejects_symlink_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "token"
            target = Path(tmp) / "real-token"
            target.write_bytes(b"x" * 48)
            target.chmod(0o600)
            path.symlink_to(target)
            with self.assertRaises(RuntimeError):
                load_token(path)

    def _auth_file(self, path: Path, username="admin", password="a-long-test-password"):
        salt = b"s" * 16
        digest = hashlib.scrypt(password.encode(), salt=salt, n=1 << 14, r=8, p=1, dklen=32)
        path.write_text(json.dumps({
            "schema": 1, "username": username, "kdf": "scrypt",
            "n": 1 << 14, "r": 8, "p": 1,
            "salt": salt.hex(), "password_hash": digest.hex(),
        }))
        path.chmod(0o600)

    def test_private_scrypt_auth_file_and_password_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "auth.json"
            self._auth_file(path)
            self.assertEqual(load_auth_config(path)["username"], "admin")
            self.assertTrue(verify_password("admin", "a-long-test-password", path))
            self.assertFalse(verify_password("admin", "wrong-password", path))
            self.assertFalse(verify_password("other", "a-long-test-password", path))

    def test_rejects_permissive_auth_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "auth.json"
            self._auth_file(path)
            path.chmod(0o644)
            with self.assertRaises(ValueError):
                load_auth_config(path)

    def test_rejects_auth_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "real.json"
            path = Path(tmp) / "auth.json"
            self._auth_file(target)
            path.symlink_to(target)
            with self.assertRaises(RuntimeError):
                load_auth_config(path)

    def test_sessions_expire_and_can_be_revoked(self):
        store = SessionStore(ttl_seconds=0.05)
        token = store.issue("admin")
        self.assertEqual(store.username(token), "admin")
        store.revoke(token)
        self.assertIsNone(store.username(token))
        token = store.issue("admin")
        time.sleep(0.06)
        self.assertIsNone(store.username(token))


if __name__ == "__main__":
    unittest.main()
