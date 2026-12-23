from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, StrictBool, StrictInt, StrictStr

from .adapter import HDMCommandError, HDMReadOnlyAdapter
from .auth import load_token, require_bearer
from .config import Settings
from .desktop import DesktopTicketStore, can_connect_vnc, vnc_listener_is_loopback
from .desktop_inventory import DesktopInventoryError, detect_desktop_environment
from .display import DesktopDisplayController, DesktopDisplayError, UnsupportedDesktopResolution
from .traffic import DesktopTrafficController
from .updater import UpdateError, latest_release, privileged_status, start_install, start_rollback


@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.geteuid() == 0:
        raise RuntimeError("HDM Web API must never run as root")
    settings = Settings.from_env()
    try:
        load_token(settings.token_file)
    except (RuntimeError, ValueError) as exc:
        raise RuntimeError("Provision a private HDM Web token before starting the API") from exc
    app.state.settings = settings
    app.state.adapter = HDMReadOnlyAdapter(settings)
    app.state.desktop_tickets = DesktopTicketStore()
    app.state.desktop_lock = asyncio.Lock()
    app.state.desktop_display_lock = asyncio.Lock()
    app.state.desktop_display = DesktopDisplayController(
        settings.desktop_display,
        settings.desktop_display_output,
        settings.desktop_xauthority_file,
    )
    app.state.desktop_traffic = DesktopTrafficController()
    app.state.update_lock = asyncio.Lock()
    app.state.update_task = None
    yield


app = FastAPI(
    title="HDM Web API",
    version="0.1.0",
    description="Authenticated HDM Web API with a constrained desktop-control surface.",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["Authorization", "Content-Type"],
)


class DesktopResolutionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resolution: StrictStr
    expected_current: StrictStr | None = None


class DesktopBandwidthRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_kbps: StrictInt


class UpdateInstallRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: StrictBool


@app.get("/api/v1/health")
async def health():
    return {"service": "hdm-web-api", "api_version": "0.1.0", "status": "ok"}


def adapter() -> HDMReadOnlyAdapter:
    return app.state.adapter


@app.get("/api/v1/update", dependencies=[Depends(require_bearer)])
async def update_release_info():
    settings = app.state.settings
    version_file = settings.hdm_executable.resolve().parent / "VERSION"
    if not version_file.is_file():
        version_file = Path(__file__).resolve().parents[3] / "VERSION"
    try:
        return await asyncio.to_thread(latest_release, version_file)
    except UpdateError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/v1/update/task", dependencies=[Depends(require_bearer)])
async def update_task_status():
    try:
        return await asyncio.to_thread(privileged_status)
    except UpdateError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/api/v1/update/rollback", status_code=202, dependencies=[Depends(require_bearer)])
async def rollback_previous_release(request: UpdateInstallRequest):
    if request.confirm is not True:
        raise HTTPException(status_code=422, detail="Explicit confirmation is required.")
    async with app.state.update_lock:
        active = app.state.update_task
        if active is not None and not active.done():
            raise HTTPException(status_code=409, detail="An HDM update is already running.")
        try:
            state = await asyncio.to_thread(privileged_status)
        except UpdateError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        if state.get("status") == "running":
            raise HTTPException(status_code=409, detail="An HDM update is already running.")
        app.state.update_task = asyncio.create_task(asyncio.to_thread(start_rollback))
    return {"status": "starting", "message": "Rollback to the previous installed release accepted."}


@app.post("/api/v1/update/install", status_code=202, dependencies=[Depends(require_bearer)])
async def install_latest_release(request: UpdateInstallRequest):
    if request.confirm is not True:
        raise HTTPException(status_code=422, detail="Explicit confirmation is required.")
    async with app.state.update_lock:
        active = app.state.update_task
        if active is not None and not active.done():
            raise HTTPException(status_code=409, detail="An HDM update is already running.")
        try:
            state = await asyncio.to_thread(privileged_status)
        except UpdateError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        if state.get("status") == "running":
            raise HTTPException(status_code=409, detail="An HDM update is already running.")
        app.state.update_task = asyncio.create_task(asyncio.to_thread(start_install))
    return {"status": "starting", "message": "Stable release update accepted."}


@app.get("/api/v1/system/overview", dependencies=[Depends(require_bearer)])
async def system_overview():
    try:
        return adapter().overview()
    except HDMCommandError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/v1/system/diagnosis", dependencies=[Depends(require_bearer)])
async def system_diagnosis():
    try:
        return adapter().diagnosis()
    except HDMCommandError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/v1/system/desktop-chain", dependencies=[Depends(require_bearer)])
async def desktop_chain():
    try:
        return adapter().desktop_chain()
    except HDMCommandError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/v1/system/resources", dependencies=[Depends(require_bearer)])
async def system_resources():
    try:
        return adapter().resources()
    except HDMCommandError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/v1/system/software", dependencies=[Depends(require_bearer)])
async def system_software():
    try:
        return adapter().software()
    except HDMCommandError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/v1/system/desktop-environments", dependencies=[Depends(require_bearer)])
async def desktop_environment_inventory():
    try:
        return await asyncio.to_thread(detect_desktop_environment)
    except DesktopInventoryError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/v1/desktop/status", dependencies=[Depends(require_bearer)])
async def desktop_status():
    settings = app.state.settings
    assets_ready = (settings.novnc_dir / "core" / "rfb.js").is_file()
    listener_is_private = vnc_listener_is_loopback(settings.desktop_vnc_port)
    vnc_ready = listener_is_private and await can_connect_vnc(
        settings.desktop_vnc_host, settings.desktop_vnc_port
    )
    return {
        "available": assets_ready and vnc_ready,
        "novnc_available": assets_ready,
        "vnc_available": vnc_ready,
        "screen": "localhost",
        "reason": None if assets_ready and vnc_ready else
            "noVNC assets are missing" if not assets_ready else "VNC must be listening on loopback only",
    }


@app.get("/api/v1/desktop/display", dependencies=[Depends(require_bearer)])
async def desktop_display_status():
    async with app.state.desktop_display_lock:
        return await asyncio.to_thread(app.state.desktop_display.status)


@app.post("/api/v1/desktop/display", dependencies=[Depends(require_bearer)])
async def set_desktop_resolution(request: DesktopResolutionRequest):
    async with app.state.desktop_display_lock:
        try:
            return await asyncio.to_thread(
                app.state.desktop_display.set_resolution,
                request.resolution,
                request.expected_current,
            )
        except UnsupportedDesktopResolution as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except DesktopDisplayError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/v1/desktop/metrics", dependencies=[Depends(require_bearer)])
async def desktop_metrics():
    return await app.state.desktop_traffic.snapshot()


@app.post("/api/v1/desktop/bandwidth", dependencies=[Depends(require_bearer)])
async def set_desktop_bandwidth(request: DesktopBandwidthRequest):
    try:
        return await app.state.desktop_traffic.set_limit(request.max_kbps)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/v1/desktop/session", dependencies=[Depends(require_bearer)])
async def create_desktop_session():
    status = await desktop_status()
    if not status["available"]:
        raise HTTPException(
            status_code=503,
            detail=status["reason"] or "Desktop streaming is unavailable",
        )
    try:
        ticket, ttl = app.state.desktop_tickets.issue()
    except RuntimeError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    return {"ticket": ticket, "expires_in": ttl, "websocket": "/api/v1/desktop/ws"}


@app.websocket("/api/v1/desktop/ws")
async def desktop_websocket(websocket: WebSocket):
    origin = websocket.headers.get("origin", "")
    host = websocket.headers.get("host", "")
    parsed_origin = urlsplit(origin)
    if (
        not origin
        or parsed_origin.scheme not in {"http", "https"}
        or parsed_origin.netloc.lower() != host.lower()
    ):
        await websocket.close(code=4403)
        return

    offered = [
        item.strip()
        for item in websocket.headers.get("sec-websocket-protocol", "").split(",")
    ]
    ticket = next(
        (
            item.removeprefix("hdm-ticket.")
            for item in offered
            if item.startswith("hdm-ticket.")
        ),
        "",
    )
    if "binary" not in offered or not app.state.desktop_tickets.consume(ticket):
        await websocket.close(code=4401)
        return

    settings = app.state.settings
    if not vnc_listener_is_loopback(settings.desktop_vnc_port):
        await websocket.close(code=4403)
        return

    lock = app.state.desktop_lock
    if lock.locked():
        await websocket.close(code=4409)
        return
    await lock.acquire()
    writer = None
    traffic_started = False
    try:
        await websocket.accept(subprotocol="binary")
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(settings.desktop_vnc_host, settings.desktop_vnc_port),
            timeout=3,
        )
        traffic = app.state.desktop_traffic
        await traffic.start_session()
        traffic_started = True

        async def browser_to_vnc():
            while True:
                message = await websocket.receive()
                if message["type"] == "websocket.disconnect":
                    return
                payload = message.get("bytes")
                if payload is None:
                    raise ValueError("Only binary VNC frames are accepted")
                writer.write(payload)
                await writer.drain()
                await traffic.record_incoming(len(payload))

        async def vnc_to_browser():
            while True:
                payload = await reader.read(traffic.CHUNK_BYTES)
                if not payload:
                    return
                await traffic.wait_for_outgoing(len(payload))
                await websocket.send_bytes(payload)
                await traffic.record_outgoing(len(payload))

        tasks = [
            asyncio.create_task(browser_to_vnc()),
            asyncio.create_task(vnc_to_browser()),
        ]
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        for task in done:
            try:
                task.result()
            except (WebSocketDisconnect, asyncio.CancelledError):
                pass
            except Exception:
                if websocket.application_state.name == "CONNECTED":
                    try:
                        await websocket.close(code=1011)
                    except (RuntimeError, OSError, WebSocketDisconnect):
                        pass
    except (OSError, asyncio.TimeoutError, ValueError, WebSocketDisconnect):
        if websocket.application_state.name == "CONNECTED":
            try:
                await websocket.close(code=1011)
            except (RuntimeError, OSError, WebSocketDisconnect):
                pass
    finally:
        if traffic_started:
            await app.state.desktop_traffic.stop_session()
        if writer is not None:
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass
        if websocket.application_state.name == "CONNECTED":
            try:
                await websocket.close(code=1000)
            except (RuntimeError, OSError, WebSocketDisconnect):
                pass
        lock.release()


_novnc_dir = Path(os.environ.get("HDM_WEB_NOVNC_DIR", "/usr/share/novnc"))
if (_novnc_dir / "core" / "rfb.js").is_file():
    app.mount("/novnc", StaticFiles(directory=str(_novnc_dir), html=False), name="novnc")
