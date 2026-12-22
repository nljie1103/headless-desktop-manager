from __future__ import annotations
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from hdm_web.config import Settings
from hdm_web.main import app

class FakeAdapter:
    def overview(self): return {"schema": 1, "hdm_version": "5.5.0", "system": {"id": "ubuntu"}}
    def diagnosis(self): return {"findings": []}
    def desktop_chain(self): return [{"name": "显示输出", "state": "unknown"}]
    def resources(self): return {"schema": 1, "cpu": {"usage_percent": 12.5}}
    def software(self): return {"schema": 1, "package_count": 2, "application_count": 1, "packages": [], "applications": [{"name": "Firefox"}]}

class ApiContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.token_path = Path(self.tmp.name) / "web-token"
        self.token = b"test-token-that-is-long-enough-for-contract-tests"
        self.token_path.write_bytes(self.token)
        self.token_path.chmod(0o600)
        app.state.settings = Settings(Path("/not-used-in-contract-tests"), self.token_path, 12)
        app.state.adapter = FakeAdapter()
        self.client = TestClient(app)

    def tearDown(self):
        self.tmp.cleanup()

    def test_health_is_minimal_and_public(self):
        response = self.client.get("/api/v1/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")
        self.assertNotIn("system", response.json())

    def test_system_data_requires_bearer(self):
        self.assertEqual(self.client.get("/api/v1/system/overview").status_code, 401)

    def test_valid_token_reads_existing_hdm_status(self):
        response = self.client.get("/api/v1/system/overview",
            headers={"Authorization": f"Bearer {self.token.decode()}"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["hdm_version"], "5.5.0")

    def test_chain_endpoint_preserves_array_shape(self):
        response = self.client.get("/api/v1/system/desktop-chain",
            headers={"Authorization": f"Bearer {self.token.decode()}"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["name"], "显示输出")

    def test_live_resource_endpoint_requires_bearer_and_returns_snapshot(self):
        self.assertEqual(self.client.get("/api/v1/system/resources").status_code, 401)
        response = self.client.get("/api/v1/system/resources",
            headers={"Authorization": f"Bearer {self.token.decode()}"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["cpu"]["usage_percent"], 12.5)

    def test_software_inventory_requires_bearer_and_returns_catalog(self):
        self.assertEqual(self.client.get("/api/v1/system/software").status_code, 401)
        response = self.client.get("/api/v1/system/software",
            headers={"Authorization": f"Bearer {self.token.decode()}"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["applications"][0]["name"], "Firefox")

    def test_arbitrary_shell_and_write_routes_do_not_exist(self):
        self.assertEqual(self.client.post("/api/v1/execute", json={"command": "id"}).status_code, 404)
        self.assertEqual(self.client.post("/api/v1/system/install", json={}).status_code, 404)

if __name__ == "__main__":
    unittest.main()
