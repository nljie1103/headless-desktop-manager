from __future__ import annotations
import os
import tempfile
import unittest
from pathlib import Path
from hdm_web.auth import load_token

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

    def test_rejects_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "token"
            target = Path(tmp) / "real-token"
            target.write_bytes(b"x" * 48)
            target.chmod(0o600)
            path.symlink_to(target)
            with self.assertRaises(RuntimeError):
                load_token(path)

if __name__ == "__main__":
    unittest.main()
