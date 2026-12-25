from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastapi.responses import JSONResponse
from fastapi import WebSocket
from starlette.websockets import WebSocketDisconnect
import unittest

from hdm_web.path_prefix import AccessPathMiddleware


class PathPrefixTests(unittest.TestCase):
    def setUp(self):
        inner = FastAPI()

        @inner.get("/api/v1/health")
        async def health():
            return JSONResponse({"status": "ok"})

        @inner.websocket("/api/v1/desktop/ws")
        async def desktop_ws(websocket: WebSocket):
            await websocket.accept()
            await websocket.send_text("connected")

        self.client = TestClient(AccessPathMiddleware(inner, "/Abc_def-12345678"))

    def test_all_routes_are_available_only_below_the_secret_prefix(self):
        self.assertEqual(self.client.get("/Abc_def-12345678/api/v1/health").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/health").status_code, 404)
        self.assertEqual(self.client.get("/wrong/api/v1/health").status_code, 404)

    def test_prefix_without_trailing_slash_redirects(self):
        response = self.client.get("/Abc_def-12345678", follow_redirects=False)
        self.assertEqual(response.status_code, 307)
        self.assertEqual(response.headers["location"], "/Abc_def-12345678/")

    def test_websocket_route_is_also_protected_by_the_random_prefix(self):
        with self.client.websocket_connect("/Abc_def-12345678/api/v1/desktop/ws") as websocket:
            self.assertEqual(websocket.receive_text(), "connected")
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect("/api/v1/desktop/ws"):
                pass

    def test_nested_novnc_module(self):
        import tempfile
        from pathlib import Path
        from fastapi.staticfiles import StaticFiles
        with tempfile.TemporaryDirectory() as root:
            (Path(root)/"core").mkdir()
            (Path(root)/"core"/"rfb.js").write_text("export default true")
            app=FastAPI()
            app.mount("/novnc",StaticFiles(directory=root))
            client=TestClient(AccessPathMiddleware(app,"/demo"))
            self.assertEqual(client.get("/demo/novnc/core/rfb.js").status_code,200)
            self.assertEqual(client.get("/novnc/core/rfb.js").status_code,404)

    def test_invalid_prefix_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "1–64"):
            AccessPathMiddleware(FastAPI(), "/one/two")


if __name__ == "__main__":
    unittest.main()
