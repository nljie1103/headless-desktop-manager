from __future__ import annotations

import asyncio
import hashlib
import json
import tempfile
import unittest
from collections import defaultdict, deque
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from hdm_web.config import Settings
from hdm_web.auth import SessionStore
from hdm_web.path_prefix import AccessPathMiddleware
from hdm_web.desktop import DesktopTicketStore
from hdm_web.main import app
from hdm_web.traffic import DesktopTrafficController


class FakeAdapter:
    def overview(self):
        return {"schema": 1, "hdm_version": "5.5.0", "system": {"id": "ubuntu"}}

    def diagnosis(self):
        return {"findings": []}

    def desktop_chain(self):
        return [{"name": "显示输出", "state": "unknown"}]

    def resources(self):
        return {"schema": 1, "cpu": {"usage_percent": 12.5}}

    def software(self):
        return {
            "schema": 1, "package_count": 2, "application_count": 1,
            "packages": [], "applications": [{"name": "Firefox"}],
        }


class FakeDisplayController:
    def status(self):
        return {
            "available": True, "display": ":1", "output": "VNC-0",
            "current": "1280x720",
            "available_modes": ["1280x720", "1920x1080"],
        }

    def set_resolution(self, resolution, expected_current=None):
        current = self.status()["current"]
        if expected_current is not None and current != expected_current:
            return {**self.status(), "changed": False, "reason": "current_resolution_changed"}
        if current == resolution:
            return {**self.status(), "changed": False, "reason": "already_at_target"}
        return {
            "available": True, "display": ":1", "output": "VNC-0",
            "current": resolution,
            "available_modes": ["1280x720", "1920x1080"],
            **({"changed": True} if expected_current is not None else {}),
        }


class ApiContractTests(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        chosen = patch("hdm_web.main.profile",return_value={"desktop":"external","protocol":"vnc"})
        chosen.start()
        self.addCleanup(chosen.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.token_path = Path(self.tmp.name) / "web-token"
        self.auth_path = Path(self.tmp.name) / "web-auth.json"
        self.auth_username = "admin"
        self.auth_password = "123456"
        salt = b"t" * 16
        password_hash = hashlib.scrypt(
            self.auth_password.encode(), salt=salt, n=1 << 14, r=8, p=1, dklen=32
        )
        self.auth_path.write_text(json.dumps({
            "schema": 1, "username": self.auth_username, "kdf": "scrypt",
            "n": 1 << 14, "r": 8, "p": 1,
            "salt": salt.hex(), "password_hash": password_hash.hex(),
        }))
        self.auth_path.chmod(0o600)
        self.token = b"test-token-that-is-long-enough-for-contract-tests"
        self.token_path.write_bytes(self.token)
        self.token_path.chmod(0o600)
        app.state.adapter = FakeAdapter()
        app.state.desktop_tickets = DesktopTicketStore()
        app.state.sessions = SessionStore()
        app.state.login_attempts = defaultdict(deque)
        app.state.login_lock = asyncio.Lock()
        app.state.desktop_lock = asyncio.Lock()
        app.state.desktop_display_lock = asyncio.Lock()
        app.state.desktop_display = Mock(wraps=FakeDisplayController())
        app.state.desktop_traffic = DesktopTrafficController()
        app.state.update_lock = asyncio.Lock()
        app.state.update_task = None
        novnc = Path(self.tmp.name) / "novnc"
        (novnc / "core").mkdir(parents=True)
        (novnc / "core" / "rfb.js").write_text("// test asset")
        app.state.settings = Settings(
            Path("/not-used-in-contract-tests"), self.token_path, 12,
            novnc_dir=novnc,
            auth_file=self.auth_path,
        )
        self.client = TestClient(app, base_url="http://127.0.0.1")
        self.headers = {"Authorization": f"Bearer {self.token.decode()}"}

    def tearDown(self):
        self.tmp.cleanup()

    def test_release_frontend_is_served_from_same_origin_when_built(self):
        from hdm_web import main as main_module
        frontend = Path(main_module.__file__).resolve().parents[2] / "frontend" / "dist" / "index.html"
        if not frontend.is_file():
            self.skipTest("frontend build output is not present in this test job")
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("<html", response.text.lower())
        self.assertIn("HDM", response.text)

    def test_built_frontend_and_assets_load_under_the_random_path(self):
        from hdm_web import main as main_module
        frontend = Path(main_module.__file__).resolve().parents[2] / "frontend" / "dist" / "index.html"
        if not frontend.is_file():
            self.skipTest("frontend build output is not present in this test job")
        prefix = "/Abc_def-12345678"
        client = TestClient(AccessPathMiddleware(app, prefix))
        response = client.get(prefix + "/")
        self.assertEqual(response.status_code, 200)
        self.assertIn('src="./assets/', response.text)
        asset_name = response.text.split('src="./assets/', 1)[1].split('"', 1)[0]
        asset = client.get(prefix + "/assets/" + asset_name)
        self.assertEqual(asset.status_code, 200)
        self.assertGreater(len(asset.content), 100)

    def test_secret_path_prefix_protects_routes_and_scopes_session_cookie(self):
        from dataclasses import replace
        prefix = "/Abc_def-12345678"
        app.state.settings = replace(app.state.settings, base_path=prefix)
        client = TestClient(AccessPathMiddleware(app, prefix), base_url="http://console.example.test")
        self.assertEqual(client.get(prefix + "/api/v1/health").status_code, 200)
        self.assertEqual(client.get("/api/v1/health").status_code, 404)
        response = client.post(prefix + "/api/v1/auth/login", json={
            "username": self.auth_username, "password": self.auth_password,
        }, headers={"Origin": "http://console.example.test"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("path=" + prefix.lower() + "/", response.headers["set-cookie"].lower())

    def test_health_is_minimal_and_public(self):
        response = self.client.get("/api/v1/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")
        self.assertNotIn("system", response.json())
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.json()["web_version"], (Path(__file__).resolve().parents[3] / "VERSION").read_text().strip())

    def test_plain_http_cookie_is_not_marked_secure_even_if_legacy_setting_is_true(self):
        from dataclasses import replace
        app.state.settings = replace(app.state.settings, cookie_secure=True)
        response = self.client.post("/api/v1/auth/login", json={
            "username": self.auth_username, "password": self.auth_password,
        }, headers={"Origin": "http://127.0.0.1"})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("secure", response.headers["set-cookie"].lower())

    def test_username_password_login_sets_httponly_session_cookie(self):
        response = self.client.post("/api/v1/auth/login", json={
            "username": self.auth_username, "password": self.auth_password,
        }, headers={"Origin": "http://127.0.0.1"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["authenticated"])
        cookie = response.headers["set-cookie"].lower()
        self.assertIn("httponly", cookie)
        self.assertIn("samesite=strict", cookie)
        self.assertNotIn(self.auth_password, response.text)
        protected = self.client.get("/api/v1/system/overview")
        self.assertEqual(protected.status_code, 200)

    def test_login_rejects_wrong_password_and_rate_limits(self):
        for _ in range(5):
            response = self.client.post("/api/v1/auth/login", json={
                "username": self.auth_username, "password": "incorrect-password",
            }, headers={"Origin": "http://127.0.0.1"})
            self.assertEqual(response.status_code, 401)
        limited = self.client.post("/api/v1/auth/login", json={
            "username": self.auth_username, "password": self.auth_password,
        }, headers={"Origin": "http://127.0.0.1"})
        self.assertEqual(limited.status_code, 429)

    def test_cookie_authenticated_mutations_require_same_origin(self):
        login = self.client.post("/api/v1/auth/login", json={
            "username": self.auth_username, "password": self.auth_password,
        }, headers={"Origin": "http://127.0.0.1"})
        self.assertEqual(login.status_code, 200)
        payload = {"resolution": "1920x1080"}
        blocked = self.client.post("/api/v1/desktop/display", json=payload)
        self.assertEqual(blocked.status_code, 403)
        allowed = self.client.post(
            "/api/v1/desktop/display", json=payload,
            headers={"Origin": "http://127.0.0.1"},
        )
        self.assertEqual(allowed.status_code, 200)

    def test_remote_http_login_is_allowed_and_receives_non_secure_cookie(self):
        remote = TestClient(app, base_url="http://console.example.test")
        response = remote.post("/api/v1/auth/login", json={
            "username": self.auth_username, "password": self.auth_password,
        }, headers={"Origin": "http://console.example.test"})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("secure", response.headers["set-cookie"].lower())
        protected = remote.post(
            "/api/v1/desktop/display",
            json={"resolution": "1920x1080"},
            headers={"Origin": "http://console.example.test"},
        )
        self.assertEqual(protected.status_code, 200)

    def test_remote_https_login_is_allowed(self):
        remote = TestClient(app, base_url="https://console.example.test")
        response = remote.post("/api/v1/auth/login", json={
            "username": self.auth_username, "password": self.auth_password,
        }, headers={"Origin": "https://console.example.test"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("secure", response.headers["set-cookie"].lower())

    def test_auth_session_endpoint_restores_browser_login(self):
        login = self.client.post("/api/v1/auth/login", json={
            "username": self.auth_username, "password": self.auth_password,
        }, headers={"Origin": "http://127.0.0.1"})
        self.assertEqual(login.status_code, 200)
        response = self.client.get("/api/v1/auth/session")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["authenticated"])
        self.assertEqual(response.json()["username"], self.auth_username)
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_logout_revokes_session_and_clears_cookie(self):
        login = self.client.post("/api/v1/auth/login", json={
            "username": self.auth_username, "password": self.auth_password,
        }, headers={"Origin": "http://127.0.0.1"})
        self.assertEqual(login.status_code, 200)
        response = self.client.post(
            "/api/v1/auth/logout", headers={"Origin": "http://127.0.0.1"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["authenticated"])
        self.assertEqual(self.client.get("/api/v1/system/overview").status_code, 401)

    def test_system_data_requires_bearer(self):
        self.assertEqual(self.client.get("/api/v1/system/overview").status_code, 401)

    def test_valid_token_reads_existing_hdm_status(self):
        response = self.client.get("/api/v1/system/overview", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["hdm_version"], "5.5.0")

    def test_chain_endpoint_preserves_array_shape(self):
        response = self.client.get("/api/v1/system/desktop-chain", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["name"], "显示输出")

    def test_live_resource_endpoint_requires_bearer_and_returns_snapshot(self):
        self.assertEqual(self.client.get("/api/v1/system/resources").status_code, 401)
        response = self.client.get("/api/v1/system/resources", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["cpu"]["usage_percent"], 12.5)

    def test_console_admin_boundary(self):
        path="/api/v1/system/operations"
        self.assertEqual(self.client.post(path,json={"action":"info"}).status_code,401)
        with patch("hdm_web.main.system_actions._call",return_value={"id":"123"}) as call:
            for body in ({"action":"install"},{"action":"mirror","mirror":"tuna"},
                         {"action":"password","password":"fixture"},{"action":"exec","confirm":True}):
                self.assertEqual(self.client.post(path,headers=self.headers,json=body).status_code,422)
            call.assert_not_called()
            response=self.client.post(path,headers=self.headers,json={"action":"info"})
            self.assertEqual(response.json()["id"],"123")
            self.assertEqual(call.call_args.args[0],["console-ops"])

    def test_software_inventory_requires_bearer_and_returns_catalog(self):
        self.assertEqual(self.client.get("/api/v1/system/software").status_code, 401)
        response = self.client.get("/api/v1/system/software", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["applications"][0]["name"], "Firefox")

    def test_desktop_environment_inventory_requires_bearer_and_returns_detected_sessions(self):
        from unittest.mock import patch
        payload = {
            "schema": 1,
            "environments": [{"name": "GNOME", "installed": True, "evidence_packages": ["gnome-shell"], "status": "installed"}],
            "sessions": {"Xorg": [{"id": "gnome-xorg", "name": "gnome xorg"}], "Wayland": []},
            "active_graphical_sessions": {"available": True, "items": [], "truncated": False, "reason": None},
            "display_manager": {"service": "gdm", "state": "active", "substate": "running"},
            "capabilities": {"install": False, "switch": False, "uninstall": False, "reason": "read-only milestone"},
        }
        self.assertEqual(self.client.get("/api/v1/system/desktop-environments").status_code, 401)
        with patch("hdm_web.main.detect_desktop_environment", return_value=payload):
            response = self.client.get("/api/v1/system/desktop-environments", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["environments"][0]["installed"])
        self.assertEqual(response.json()["sessions"]["Xorg"][0]["id"], "gnome-xorg")
        self.assertFalse(response.json()["capabilities"]["switch"])

    def test_unconfigured_desktop_blocks_ticket_and_start(self):
        with patch("hdm_web.main.profile",return_value={}):
            self.assertFalse(self.client.get("/api/v1/desktop/status",headers=self.headers).json()["configured"])
            self.assertEqual(self.client.post("/api/v1/desktop/session",headers=self.headers).status_code,503)
        path="/api/v1/desktop/profile/start"
        self.assertEqual(self.client.post(path,headers=self.headers,json={"desktop":"xfce","protocol":"xorg"}).status_code,422)
        self.assertEqual(self.client.post(path,headers=self.headers,json={"desktop":"xfce","protocol":"unknown","confirm":True}).status_code,422)

    def test_desktop_status_requires_bearer_and_checks_loopback_vnc(self):
        self.assertEqual(self.client.get("/api/v1/desktop/status").status_code, 401)
        with patch("hdm_web.main.vnc_listener_is_loopback", return_value=True), patch(
            "hdm_web.main.can_connect_vnc", new=AsyncMock(return_value=True)
        ):
            response = self.client.get("/api/v1/desktop/status", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["available"])
        with patch("hdm_web.main.vnc_listener_is_loopback", return_value=False):
            response = self.client.get("/api/v1/desktop/status", headers=self.headers)
        self.assertFalse(response.json()["vnc_available"])

    def test_display_controls_require_bearer_and_use_fixed_resolution_controller(self):
        self.assertEqual(self.client.get("/api/v1/desktop/display").status_code, 401)
        self.assertEqual(self.client.post("/api/v1/desktop/display",
            json={"resolution": "1920x1080"}).status_code, 401)
        response = self.client.get("/api/v1/desktop/display", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["current"], "1280x720")
        response = self.client.post("/api/v1/desktop/display", headers=self.headers,
                                    json={"resolution": "1920x1080"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["current"], "1920x1080")
        app.state.desktop_display.set_resolution.assert_called_once_with("1920x1080", None)

    def test_conditional_display_restore_does_not_overwrite_a_changed_mode(self):
        response = self.client.post(
            "/api/v1/desktop/display",
            headers=self.headers,
            json={"resolution": "1280x720", "expected_current": "1920x1080"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["changed"])
        self.assertEqual(response.json()["reason"], "current_resolution_changed")
        app.state.desktop_display.set_resolution.assert_called_once_with(
            "1280x720", "1920x1080"
        )

    def test_display_control_rejects_extra_payload_fields(self):
        response = self.client.post("/api/v1/desktop/display", headers=self.headers,
                                    json={"resolution": "1920x1080", "command": "id"})
        self.assertEqual(response.status_code, 422)

    def test_display_control_rejects_non_string_resolution(self):
        response = self.client.post(
            "/api/v1/desktop/display",
            headers=self.headers,
            json={"resolution": 1920},
        )
        self.assertEqual(response.status_code, 422)

    def test_bandwidth_limit_is_authenticated_and_allowlisted(self):
        self.assertEqual(self.client.post("/api/v1/desktop/bandwidth",
            json={"max_kbps": 4096}).status_code, 401)
        response = self.client.post("/api/v1/desktop/bandwidth", headers=self.headers,
                                    json={"max_kbps": 4096})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["limit_kbps"], 4096)
        response = self.client.post("/api/v1/desktop/bandwidth", headers=self.headers,
                                    json={"max_kbps": 1234})
        self.assertEqual(response.status_code, 422)

    def test_stream_metrics_are_authenticated(self):
        self.assertEqual(self.client.get("/api/v1/desktop/metrics").status_code, 401)
        response = self.client.get("/api/v1/desktop/metrics", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["active"])
        self.assertEqual(response.json()["limit_kbps"], 0)

    def test_desktop_session_requires_bearer_and_issues_short_lived_ticket(self):
        self.assertEqual(self.client.post("/api/v1/desktop/session").status_code, 401)
        with patch("hdm_web.main.desktop_status", new=AsyncMock(return_value={
            "available": True, "novnc_available": True, "vnc_available": True,
            "screen": "localhost", "reason": None,
        })):
            response = self.client.post("/api/v1/desktop/session", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["expires_in"], 30)
        self.assertTrue(app.state.desktop_tickets.consume(response.json()["ticket"]))

    def test_desktop_session_refuses_unavailable_vnc(self):
        with patch("hdm_web.main.desktop_status", new=AsyncMock(return_value={
            "available": False, "novnc_available": True, "vnc_available": False,
            "screen": "localhost", "reason": "Local VNC server is not listening",
        })):
            response = self.client.post("/api/v1/desktop/session", headers=self.headers)
        self.assertEqual(response.status_code, 503)


    def test_management_actions_require_auth_and_confirmation(self):
        for path in ("tasks", "rustdesk", "software/search?q=htop"):
            self.assertEqual(self.client.get("/api/v1/" + path).status_code, 401)
        for path, payload in (("rustdesk", {"action":"restart"}),
                              ("software/launch", {"identifier":"usr/share/applications/test.desktop"})):
            response = self.client.post("/api/v1/" + path, headers=self.headers, json={**payload,"confirm":False})
            self.assertEqual(response.status_code, 422)

    def test_changed_rollback_target(self):
        from unittest.mock import patch
        with patch("hdm_web.main.privileged_status", return_value={"rollback_target":"5.6.5"}):
            response = self.client.post("/api/v1/update/rollback", headers=self.headers,
                                        json={"confirm":True,"target":"5.6.6"})
            self.assertEqual(response.status_code, 409)

    def test_software_package_plan_requires_auth_and_uses_typed_operation(self):
        from unittest.mock import patch
        self.assertEqual(self.client.post("/api/v1/software/plan", json={"action": "install", "package": "firefox"}).status_code, 401)
        payload = {"action": "install", "package": "firefox", "already_installed": False, "plan_hash": "f" * 64, "changes": {"install": ["firefox"], "remove": []}}
        with patch("hdm_web.main.system_actions.plan", return_value=payload) as plan:
            response = self.client.post("/api/v1/software/plan", headers=self.headers, json={"action": "install", "package": "firefox"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), payload)
        plan.assert_called_once_with("install", "firefox")

    def test_software_package_plan_rejects_extra_fields_and_invalid_names(self):
        self.assertEqual(self.client.post("/api/v1/software/plan", headers=self.headers, json={"action": "install", "package": "firefox", "command": "id"}).status_code, 422)
        from hdm_web.system_actions import SystemActionError
        from unittest.mock import patch
        with patch("hdm_web.main.system_actions.plan", side_effect=SystemActionError("invalid package", 422)):
            response = self.client.post("/api/v1/software/plan", headers=self.headers, json={"action": "install", "package": "bad"})
        self.assertEqual(response.status_code, 422)

    def test_software_action_requires_explicit_confirmation_and_authentication(self):
        self.assertEqual(self.client.post("/api/v1/software/action", json={"action": "install", "package": "firefox", "confirm": True, "plan_hash": "f" * 64}).status_code, 401)
        self.assertEqual(self.client.post("/api/v1/software/action", headers=self.headers, json={"action": "install", "package": "firefox", "confirm": False, "plan_hash": "f" * 64}).status_code, 422)
        self.assertEqual(self.client.post("/api/v1/software/action", headers=self.headers, json={"action": "install", "package": "firefox", "confirm": True}).status_code, 422)
        self.assertEqual(self.client.post("/api/v1/software/action", headers=self.headers, json={"action": "install", "package": "firefox", "confirm": True, "plan_hash": "f" * 64, "command": "id"}).status_code, 422)

    def test_software_action_starts_only_the_confirmed_fixed_operation(self):
        from unittest.mock import patch
        payload = {"task_id": "a" * 32, "status": "running", "action": "install", "package": "firefox"}
        with patch("hdm_web.main.system_actions.start", return_value=payload) as start:
            response = self.client.post("/api/v1/software/action", headers=self.headers, json={"action": "install", "package": "firefox", "confirm": True, "plan_hash": "f" * 64})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json(), payload)
        start.assert_called_once_with("install", "firefox", "f" * 64)

    def test_software_task_status_requires_auth_and_returns_task(self):
        from unittest.mock import patch
        self.assertEqual(self.client.get("/api/v1/software/task").status_code, 401)
        payload = {"status": "success", "package": "firefox", "log_tail": "done"}
        with patch("hdm_web.main.system_actions.status", return_value=payload):
            response = self.client.get("/api/v1/software/task", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), payload)

    def test_update_metadata_requires_bearer_and_returns_stable_release(self):
        from unittest.mock import patch
        self.assertEqual(self.client.get("/api/v1/update").status_code, 401)
        payload = {
            "current_version": "5.5.0", "latest_version": "5.6.0",
            "tag": "v5.6.0", "update_available": True,
            "release_name": "HDM Web updater", "release_notes": "- online update",
            "published_at": "2026-12-23T00:00:00Z", "asset_name": "hdm-v5.6.0.tar.gz",
            "asset_size": 1234, "sha256": "a" * 64,
            "integrity": "GitHub Release asset SHA256", "channel": "stable",
        }
        with patch("hdm_web.main.latest_release", return_value=payload):
            response = self.client.get("/api/v1/update", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["update_available"])
        self.assertEqual(response.json()["channel"], "stable")

    def test_update_task_status_requires_bearer(self):
        from unittest.mock import patch
        self.assertEqual(self.client.get("/api/v1/update/task").status_code, 401)
        with patch("hdm_web.main.privileged_status", return_value={"status": "idle", "log_tail": ""}):
            response = self.client.get("/api/v1/update/task", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "idle")

    def test_update_install_requires_explicit_confirmation_and_is_authenticated(self):
        self.assertEqual(self.client.post("/api/v1/update/install", json={"confirm": True}).status_code, 401)
        self.assertEqual(self.client.post("/api/v1/update/install", headers=self.headers, json={"confirm": False}).status_code, 422)
        self.assertEqual(self.client.post("/api/v1/update/install", headers=self.headers, json={"confirm": True, "command": "id"}).status_code, 422)

    def test_update_rollback_requires_explicit_confirmation_and_uses_fixed_operation(self):
        from unittest.mock import patch
        self.assertEqual(self.client.post("/api/v1/update/rollback", json={"confirm": True}).status_code, 401)
        with patch("hdm_web.main.privileged_status", return_value={"status": "idle"}), patch(
            "hdm_web.main.start_rollback", return_value={"status": "success"}
        ):
            response = self.client.post("/api/v1/update/rollback", headers=self.headers, json={"confirm": True})
        self.assertEqual(response.status_code, 202)

    def test_update_install_uses_only_the_fixed_privileged_operation(self):
        from unittest.mock import patch
        with patch("hdm_web.main.privileged_status", return_value={"status": "idle"}), patch(
            "hdm_web.main.start_install", return_value={"status": "success"}
        ):
            response = self.client.post("/api/v1/update/install", headers=self.headers, json={"confirm": True})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["status"], "starting")

    def test_desktop_websocket_rejects_missing_or_invalid_ticket(self):
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect(
                "/api/v1/desktop/ws",
                headers={"origin": "http://testserver"},
                subprotocols=["binary", "hdm-ticket.not-issued"],
            ):
                pass

    def test_desktop_websocket_rejects_cross_origin_upgrade(self):
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect(
                "/api/v1/desktop/ws",
                headers={"origin": "https://attacker.example"},
                subprotocols=["binary", "hdm-ticket.not-issued"],
            ):
                pass

    def test_unknown_api_get_does_not_fall_through_to_frontend_spa(self):
        response = self.client.get("/api/v1/not-a-real-route")
        self.assertEqual(response.status_code, 404)

    def test_arbitrary_shell_and_write_routes_do_not_exist(self):
        self.assertEqual(self.client.post("/api/v1/execute", json={"command": "id"}).status_code, 404)
        self.assertEqual(self.client.post("/api/v1/system/install", json={}).status_code, 404)


if __name__ == "__main__":
    unittest.main()
