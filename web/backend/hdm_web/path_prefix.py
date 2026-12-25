from __future__ import annotations

import re
from typing import Any

from starlette.responses import PlainTextResponse, RedirectResponse


class AccessPathMiddleware:
    """Expose the entire console only below one unguessable URL path segment."""

    def __init__(self, app: Any, prefix: str = "") -> None:
        prefix = prefix.rstrip("/")
        if prefix and not re.fullmatch(r"/[A-Za-z0-9_-]{1,64}", prefix):
            raise ValueError("HDM Web base path must be one URL-safe segment of 1–64 characters")
        self.app = app
        self.prefix = prefix

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope.get("type") == "http":
            original_send = send

            async def send_uncached(message):
                if message["type"] == "http.response.start":
                    from starlette.datastructures import MutableHeaders
                    headers = MutableHeaders(scope=message)
                    if "cache-control" not in headers:
                        headers["cache-control"] = "no-store"
                await original_send(message)

            send = send_uncached
        if not self.prefix or scope.get("type") not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "/")
        if path == self.prefix:
            if scope["type"] == "http":
                query = scope.get("query_string", b"").decode("latin-1")
                target = self.prefix + "/" + (f"?{query}" if query else "")
                await RedirectResponse(target, status_code=307)(scope, receive, send)
            else:
                await send({"type": "websocket.close", "code": 1008})
            return

        if not path.startswith(self.prefix + "/"):
            if scope["type"] == "http":
                await PlainTextResponse("Not found", status_code=404)(scope, receive, send)
            else:
                await send({"type": "websocket.close", "code": 1008})
            return

        inner_scope = dict(scope)
        # The prefix is already stripped. Nested StaticFiles mounts must see only their own root.
        inner_scope["root_path"] = ""
        inner_scope["path"] = path[len(self.prefix):] or "/"
        raw_path = scope.get("raw_path")
        if raw_path is not None:
            prefix_bytes = self.prefix.encode("ascii")
            if raw_path.startswith(prefix_bytes):
                inner_scope["raw_path"] = raw_path[len(prefix_bytes):] or b"/"
        await self.app(inner_scope, receive, send)
