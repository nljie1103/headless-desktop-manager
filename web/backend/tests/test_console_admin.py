from __future__ import annotations

import importlib.util
import io
import json
import os
import socket
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from hdm_web.auth import verify_password


SCRIPT = Path(__file__).resolve().parents[2] / "console-admin.py"
SPEC = importlib.util.spec_from_file_location("hdm_console_admin", SCRIPT)
console_admin = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(console_admin)


class ConsoleAdminTests(unittest.TestCase):
    def test_encrypted_password_display(self):
        auth=console_admin.make_auth("admin","test-only")
        with tempfile.TemporaryDirectory() as tmp, patch.object(console_admin,"AUTH_FILE",Path(tmp)/"auth"), \
                patch.object(console_admin,"ensure_root"),patch.object(console_admin,"interactive_root",return_value=True), \
                patch.object(console_admin,"credential",side_effect=lambda op,data: b"encrypted" if op=="encrypt" else b"test-only"), \
                patch.object(console_admin.os,"fchown"),patch.object(console_admin.os,"chown"):
            self.assertTrue(console_admin.save_display_password("test-only"))
            path=Path(tmp)/"web-password.cred"
            self.assertEqual(path.read_bytes(),b"encrypted")
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
            from types import SimpleNamespace
            with patch.object(Path,"lstat",return_value=SimpleNamespace(st_uid=0,st_mode=0o100600,st_size=9)):
                self.assertEqual(console_admin.display_password(auth),"test-only")
                self.assertIsNone(console_admin.display_password(console_admin.make_auth("admin","changed")))
                with patch.object(console_admin,"interactive_root",return_value=False):
                    self.assertIsNone(console_admin.display_password(auth))

    def test_overview_exit_is_read_only(self):
        out=io.StringIO()
        with patch.object(console_admin,"ensure_root"), patch.object(console_admin,"read_env",return_value={
            "HDM_WEB_BASE_PATH":"/hdm","HDM_WEB_HOST":"127.0.0.1"}), patch.object(
            console_admin,"auth_data",return_value={"username":"admin","password_hash":"private-value"}), patch.object(
            console_admin,"service_is_active",return_value=False), patch("builtins.input",return_value="0"), patch.object(
            console_admin,"configure") as configure, redirect_stdout(out):
            self.assertEqual(console_admin.overview(),0)
            configure.assert_not_called()
        self.assertIn("127.0.0.1:8765/hdm/",out.getvalue())
        self.assertIn("admin",out.getvalue())
        self.assertNotIn("private-value",out.getvalue())

    def test_repair_traversal_only(self):
        from types import SimpleNamespace
        with patch.object(console_admin,"auth_data"), patch.object(console_admin.grp,"getgrnam",
                return_value=SimpleNamespace(gr_gid=123)), patch.object(Path,"lstat",
                return_value=SimpleNamespace(st_uid=0,st_mode=0o40700)), patch.object(
                console_admin.os,"chown") as chown, patch.object(console_admin.os,"chmod") as chmod:
            console_admin.repair_directory()
            chown.assert_called_once_with(Path("/etc/hdm"),0,123)
            chmod.assert_called_once_with(Path("/etc/hdm"),0o710)

    def test_password_record_is_compatible_with_api_verifier(self):
        record = console_admin.make_auth("admin.user", "a-strong-console-password")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "auth.json"
            path.write_text(json.dumps(record))
            path.chmod(0o600)
            self.assertTrue(verify_password("admin.user", "a-strong-console-password", path))
            self.assertFalse(verify_password("admin.user", "not-the-password", path))

    def test_local_development_auth_file_is_private_and_verifiable(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "dev-auth.json"
            with patch("builtins.print"):
                self.assertEqual(console_admin.initialize_dev(path), 0)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            record = json.loads(path.read_text())
            self.assertEqual(record["username"], "admin")
            self.assertEqual(record["kdf"], "scrypt")
            with self.assertRaisesRegex(RuntimeError, "拒绝覆盖"):
                console_admin.initialize_dev(path)

    def test_public_address_falls_back_to_private_ipv4_when_public_ip_is_unavailable(self):
        values = {"HDM_WEB_HOST": "0.0.0.0", "HDM_WEB_ADVERTISE_HOST": ""}
        with (
            patch.object(console_admin, "detect_public_ipv4", return_value=None),
            patch.object(console_admin, "detect_private_ipv4", return_value="10.0.0.8"),
        ):
            self.assertEqual(console_admin.display_address(values), ("10.0.0.8", False))

    def test_manual_advertised_domain_overrides_detected_ip(self):
        values = {"HDM_WEB_HOST": "0.0.0.0", "HDM_WEB_ADVERTISE_HOST": "hdm.example.com"}
        with patch.object(console_admin, "detect_public_ipv4") as detect:
            self.assertEqual(console_admin.display_address(values), ("hdm.example.com", True))
            detect.assert_not_called()

    def test_manual_access_path_accepts_the_short_example_path(self):
        self.assertEqual(console_admin.normalize_access_path("/test123/"), "/test123")

    def test_manual_advertise_address_accepts_ip_and_domain_but_not_urls(self):
        self.assertEqual(console_admin.normalize_advertise_host("203.0.113.8"), "203.0.113.8")
        self.assertEqual(console_admin.normalize_advertise_host("hdm.example.com"), "hdm.example.com")
        self.assertEqual(console_admin.normalize_advertise_host("auto"), "")
        with self.assertRaisesRegex(ValueError, "IPv4 地址或域名"):
            console_admin.normalize_advertise_host("https://hdm.example.com/path")

    def test_password_has_no_minimum_length_and_username_is_still_validated(self):
        with self.assertRaisesRegex(ValueError, "用户名"):
            console_admin.make_auth("bad username", "123456")
        with self.assertRaisesRegex(ValueError, "密码不能为空"):
            console_admin.make_auth("admin", "")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "auth.json"
            for password in ("1", "123456", "short"):
                record = console_admin.make_auth("admin", password)
                self.assertEqual(record["username"], "admin")
                path.write_text(json.dumps(record), encoding="utf-8")
                path.chmod(0o600)
                self.assertTrue(verify_password("admin", password, path))

    def test_env_reader_accepts_only_simple_trusted_assignments(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "web-console.env"
            path.write_text("HDM_WEB_PORT=8765\nHDM_WEB_HOST=127.0.0.1\n")
            path.chmod(0o640)
            self.assertEqual(console_admin.read_env(path, owner_uid=os.getuid()), {
                "HDM_WEB_PORT": "8765", "HDM_WEB_HOST": "127.0.0.1",
            })
            path.write_text("HDM_WEB_PORT=$(touch /tmp/pwned)\n")
            path.chmod(0o640)
            with self.assertRaisesRegex(ValueError, "不允许"):
                console_admin.read_env(path, owner_uid=os.getuid())

    def test_configure_updates_port_and_restarts_service_after_health_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_file = root / "web-console.env"
            auth_file = root / "web-auth.json"
            service_unit = root / "hdm-web.service"
            env_file.write_text("HDM_WEB_PORT=8765\n")
            env_file.chmod(0o640)
            auth_file.write_text('{"schema":1}')
            auth_file.chmod(0o600)
            service_unit.write_text("[Service]\n")
            service_unit.chmod(0o644)
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                port = probe.getsockname()[1]

            def save_auth(data):
                auth_file.write_text(json.dumps(data))
                auth_file.chmod(0o600)

            def save_env(values):
                env_file.write_text("".join(f"{k}={v}\n" for k, v in values.items()))
                env_file.chmod(0o640)

            with (
                patch.object(console_admin, "ENV_FILE", env_file),
                patch.object(console_admin, "AUTH_FILE", auth_file),
                patch.object(console_admin, "SERVICE_UNIT", service_unit),
                patch.object(console_admin, "ensure_root"),
                patch.object(console_admin, "service_is_active", return_value=True),
                patch.object(console_admin, "read_env", return_value={
                    "HDM_WEB_PORT": "8765", "HDM_WEB_HOST": "127.0.0.1",
                    "HDM_WEB_BASE_PATH": "/oldpath123", "HDM_WEB_SETUP_COMPLETE": "1",
                    "HDM_WEB_SETUP_FRESH": "0",
                }),
                patch.object(console_admin, "auth_data", return_value={
                    "username": "admin", "schema": 1, "kdf": "scrypt",
                    "n": 1 << 14, "r": 8, "p": 1,
                    "salt": "00" * 16, "password_hash": "11" * 32,
                }),
                patch.object(console_admin, "write_auth", side_effect=save_auth),
                patch.object(console_admin, "write_env", side_effect=save_env),
                patch.object(console_admin, "restart_service") as restart,
                patch.object(console_admin, "service_healthy", return_value=True),
                patch("builtins.input", side_effect=["1", str(port), "", "testpath123", "", ""]),
                patch.object(console_admin, "display_address", return_value=("198.51.100.10", True)),
            ):
                self.assertEqual(console_admin.configure(), 0)
            self.assertIn(f"HDM_WEB_PORT={port}", env_file.read_text())
            restart.assert_called_once()

    def test_configure_rolls_back_when_new_port_health_check_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_file = root / "web-console.env"
            auth_file = root / "web-auth.json"
            service_unit = root / "hdm-web.service"
            old_env = b"HDM_WEB_PORT=8765\n"
            old_auth = b'{"schema":1}'
            env_file.write_bytes(old_env)
            env_file.chmod(0o600)
            auth_file.write_bytes(old_auth)
            auth_file.chmod(0o600)
            service_unit.write_text("[Service]\n")
            service_unit.chmod(0o644)

            def save_auth(data):
                auth_file.write_text(json.dumps(data))
                auth_file.chmod(0o600)

            def save_env(values):
                env_file.write_text("".join(f"{k}={v}\n" for k, v in values.items()))
                env_file.chmod(0o600)

            with (
                patch.object(console_admin, "ENV_FILE", env_file),
                patch.object(console_admin, "AUTH_FILE", auth_file),
                patch.object(console_admin, "SERVICE_UNIT", service_unit),
                patch.object(console_admin, "ensure_root"),
                patch.object(console_admin, "service_is_active", return_value=True),
                patch.object(console_admin, "read_env", return_value={
                    "HDM_WEB_PORT": "8765", "HDM_WEB_HOST": "127.0.0.1",
                    "HDM_WEB_BASE_PATH": "/oldpath123", "HDM_WEB_SETUP_COMPLETE": "1",
                    "HDM_WEB_SETUP_FRESH": "0",
                }),
                patch.object(console_admin, "auth_data", return_value={
                    "username": "admin", "schema": 1, "kdf": "scrypt",
                    "n": 1 << 14, "r": 8, "p": 1,
                    "salt": "00" * 16, "password_hash": "11" * 32,
                }),
                patch.object(console_admin, "write_auth", side_effect=save_auth),
                patch.object(console_admin, "write_env", side_effect=save_env),
                patch.object(console_admin, "restart_service") as restart,
                patch.object(console_admin, "service_healthy", side_effect=[False, True]),
                patch("builtins.input", side_effect=["1", "8766", "", "testpath123", "", ""]),
                patch.object(console_admin, "display_address", return_value=("198.51.100.10", True)),
            ):
                with self.assertRaisesRegex(RuntimeError, "健康检查"):
                    console_admin.configure()
            self.assertEqual(env_file.read_bytes(), old_env)
            self.assertEqual(auth_file.read_bytes(), old_auth)
            self.assertEqual(restart.call_count, 2)

    def test_configure_changes_username_and_scrypt_password(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_file = root / "web-console.env"
            auth_file = root / "web-auth.json"
            service_unit = root / "hdm-web.service"
            env_file.write_text("HDM_WEB_PORT=8765\n")
            env_file.chmod(0o600)
            auth_file.write_text('{"schema":1}')
            auth_file.chmod(0o600)
            service_unit.write_text("[Service]\n")
            service_unit.chmod(0o644)
            with (
                patch.object(console_admin, "ENV_FILE", env_file),
                patch.object(console_admin, "AUTH_FILE", auth_file),
                patch.object(console_admin, "SERVICE_UNIT", service_unit),
                patch.object(console_admin, "ensure_root"),
                patch.object(console_admin, "service_is_active", return_value=True),
                patch.object(console_admin, "read_env", return_value={
                    "HDM_WEB_PORT": "8765", "HDM_WEB_HOST": "127.0.0.1",
                    "HDM_WEB_BASE_PATH": "/oldpath123", "HDM_WEB_SETUP_COMPLETE": "1",
                    "HDM_WEB_SETUP_FRESH": "0",
                }),
                patch.object(console_admin, "auth_data", return_value={
                    "username": "admin", "schema": 1, "kdf": "scrypt",
                    "n": 1 << 14, "r": 8, "p": 1,
                    "salt": "00" * 16, "password_hash": "11" * 32,
                }),
                patch.object(console_admin, "write_auth") as save_auth,
                patch.object(console_admin, "write_env"),
                patch.object(console_admin, "restart_service"),
                patch.object(console_admin, "service_healthy", return_value=True),
                patch("builtins.input", side_effect=["1", "", "", "testpath123", "new-admin", "123456"]),
                patch.object(console_admin, "display_address", return_value=("198.51.100.10", True)),
            ):
                self.assertEqual(console_admin.configure(), 0)
            record = save_auth.call_args.args[0]
            self.assertEqual(record["username"], "new-admin")
            self.assertEqual(record["kdf"], "scrypt")
            self.assertNotEqual(record["password_hash"], "11" * 32)

    def test_first_run_generates_visible_random_credentials_and_public_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_file = root / "web-console.env"
            auth_file = root / "web-auth.json"
            service_unit = root / "hdm-web.service"
            env_file.write_text(
                "HDM_WEB_PORT=8765\nHDM_WEB_HOST=127.0.0.1\n"
                "HDM_WEB_BASE_PATH=/firstpath123\nHDM_WEB_SETUP_COMPLETE=0\n"
                "HDM_WEB_SETUP_FRESH=0\n"
            )
            env_file.chmod(0o600)
            auth_file.write_text('{"schema":1}')
            auth_file.chmod(0o600)
            service_unit.write_text("[Service]\n")
            service_unit.chmod(0o644)

            def save_auth(data):
                auth_file.write_text(json.dumps(data))
                auth_file.chmod(0o600)

            def save_env(values):
                env_file.write_text("".join(f"{k}={v}\n" for k, v in values.items()))
                env_file.chmod(0o600)

            output = io.StringIO()
            with (
                patch.object(console_admin, "ENV_FILE", env_file),
                patch.object(console_admin, "AUTH_FILE", auth_file),
                patch.object(console_admin, "SERVICE_UNIT", service_unit),
                patch.object(console_admin, "ensure_root"),
                patch.object(console_admin, "service_is_active", return_value=True),
                patch.object(console_admin, "read_env", return_value={
                    "HDM_WEB_PORT": "8765", "HDM_WEB_HOST": "127.0.0.1",
                    "HDM_WEB_BASE_PATH": "/firstpath123", "HDM_WEB_SETUP_COMPLETE": "0",
                    "HDM_WEB_SETUP_FRESH": "0",
                }),
                patch.object(console_admin, "auth_data", return_value={
                    "username": "admin", "schema": 1, "kdf": "scrypt",
                    "n": 1 << 14, "r": 8, "p": 1,
                    "salt": "00" * 16, "password_hash": "11" * 32,
                }),
                patch.object(console_admin, "random_username", return_value="hdm123456"),
                patch.object(console_admin.secrets, "token_urlsafe", return_value="GeneratedPass_123456"),
                patch.object(console_admin, "write_auth", side_effect=save_auth),
                patch.object(console_admin, "write_env", side_effect=save_env),
                patch.object(console_admin, "restart_service"),
                patch.object(console_admin, "service_healthy", return_value=True),
                patch.object(console_admin, "display_address", return_value=("198.51.100.10", True)),
                patch("builtins.input", side_effect=["1", "", "", "", "", ""]),
                redirect_stdout(output),
            ):
                self.assertEqual(console_admin.configure(first_run=True), 0)

            self.assertIn("HDM控制台地址：http://198.51.100.10:8765/firstpath123/", output.getvalue())
            self.assertIn("用户名：hdm123456", output.getvalue())
            self.assertIn("密码：GeneratedPass_123456", output.getvalue())
            self.assertIn("HDM_WEB_HOST=0.0.0.0", env_file.read_text())
            self.assertIn("HDM_WEB_SETUP_COMPLETE=1", env_file.read_text())
            self.assertEqual(json.loads(auth_file.read_text())["username"], "hdm123456")

    def test_configure_rolls_back_both_files_if_service_restart_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_file = root / "web-console.env"
            auth_file = root / "web-auth.json"
            service_unit = root / "hdm-web.service"
            old_env = b"HDM_WEB_PORT=8765\n"
            old_auth = b'{"schema":1}'
            env_file.write_bytes(old_env)
            env_file.chmod(0o640)
            auth_file.write_bytes(old_auth)
            auth_file.chmod(0o600)
            service_unit.write_text("[Service]\n")
            service_unit.chmod(0o644)

            def save_auth(data):
                auth_file.write_text(json.dumps(data))
                auth_file.chmod(0o600)

            def save_env(values):
                env_file.write_text("".join(f"{k}={v}\n" for k, v in values.items()))
                env_file.chmod(0o640)

            with (
                patch.object(console_admin, "ENV_FILE", env_file),
                patch.object(console_admin, "AUTH_FILE", auth_file),
                patch.object(console_admin, "SERVICE_UNIT", service_unit),
                patch.object(console_admin, "ensure_root"),
                patch.object(console_admin, "service_is_active", return_value=True),
                patch.object(console_admin, "read_env", return_value={
                    "HDM_WEB_PORT": "8765", "HDM_WEB_HOST": "127.0.0.1",
                    "HDM_WEB_BASE_PATH": "/oldpath123", "HDM_WEB_SETUP_COMPLETE": "1",
                    "HDM_WEB_SETUP_FRESH": "0",
                }),
                patch.object(console_admin, "auth_data", return_value={
                    "username": "admin", "schema": 1, "kdf": "scrypt",
                    "n": 1 << 14, "r": 8, "p": 1,
                    "salt": "00" * 16, "password_hash": "11" * 32,
                }),
                patch.object(console_admin, "write_auth", side_effect=save_auth),
                patch.object(console_admin, "write_env", side_effect=save_env),
                patch.object(console_admin, "restart_service", side_effect=[RuntimeError("restart failed"), None]),
                patch.object(console_admin, "service_healthy", return_value=True),
                patch("builtins.input", side_effect=["1", "8766", "", "testpath123", "", ""]),
                patch.object(console_admin, "display_address", return_value=("198.51.100.10", True)),
            ):
                with self.assertRaisesRegex(RuntimeError, "restart failed"):
                    console_admin.configure()
            self.assertEqual(env_file.read_bytes(), old_env)
            self.assertEqual(auth_file.read_bytes(), old_auth)

    def test_atomic_write_refuses_symlink_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target"
            target.write_text("keep")
            path = Path(tmp) / "env"
            path.symlink_to(target)
            with self.assertRaisesRegex(RuntimeError, "拒绝覆盖"):
                console_admin.atomic_write(path, b"overwrite", 0o600, 0, 0)
            self.assertEqual(target.read_text(), "keep")


if __name__ == "__main__":
    unittest.main()
