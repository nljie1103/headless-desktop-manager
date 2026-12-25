from __future__ import annotations

import asyncio
import json
import os
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr

from .monitor import Monitor
from .adapter import HDMCommandError, HDMReadOnlyAdapter
from .auth import (
    SESSION_COOKIE,
    SESSION_TTL_SECONDS,
    SessionStore,
    load_auth_config,
    load_token,
    require_bearer,
    require_same_origin,
    verify_password,
)
from .config import Settings
from .desktop import DesktopTicketStore, can_connect_vnc, vnc_listener_is_loopback
from .desktop_inventory import DesktopInventoryError, detect_desktop_environment
from .display import DesktopDisplayController, DesktopDisplayError, UnsupportedDesktopResolution
from .traffic import DesktopTrafficController
from .path_prefix import AccessPathMiddleware
from .updater import UpdateError, latest_release, privileged_status, start_install, start_rollback
from . import system_actions, catalog, hdm_desktop_policy as policy
import subprocess

# Resolve once. /opt/hdm/current can change while this process is still alive.
RELEASE = Path(__file__).resolve().parents[3]
WEB_VERSION = (RELEASE / "VERSION").read_text().strip()


@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.geteuid() == 0:
        raise RuntimeError("HDM Web API must never run as root")
    settings = Settings.from_env()
    try:
        if settings.auth_file.exists() or settings.auth_file.is_symlink():
            load_auth_config(settings.auth_file)
        else:
            load_token(settings.token_file)
    except (RuntimeError, ValueError) as exc:
        raise RuntimeError("Provision a valid private HDM Web authentication file before starting the API") from exc
    app.state.settings = settings
    app.state.sessions = SessionStore()
    app.state.login_attempts = defaultdict(deque)
    app.state.login_lock = asyncio.Lock()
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
    app.state.monitor = Monitor(lambda: adapter().resources())
    try:
        yield
    finally:
        await app.state.monitor.close()
        app.state.monitor = None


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


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: StrictStr = Field(min_length=3, max_length=32)
    password: StrictStr = Field(min_length=1)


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


class SoftwarePackageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["install", "remove"]
    package: StrictStr = Field(min_length=1, max_length=128)


class SoftwareActionRequest(SoftwarePackageRequest):
    confirm: StrictBool
    plan_hash: StrictStr = Field(min_length=64, max_length=64, pattern=r"^[a-f0-9]{64}$")




@app.post("/api/v1/auth/login")
async def login(request: LoginRequest, http_request: Request):
    require_same_origin(http_request)
    client_ip = http_request.client.host if http_request.client else "unknown"
    async with app.state.login_lock:
        if client_ip not in app.state.login_attempts and len(app.state.login_attempts) >= 1024:
            oldest = next(iter(app.state.login_attempts))
            app.state.login_attempts.pop(oldest, None)
        attempts = app.state.login_attempts[client_ip]
        now = time.monotonic()
        while attempts and attempts[0] <= now - 300:
            attempts.popleft()
        if len(attempts) >= 5:
            raise HTTPException(status_code=429, detail="登录尝试过于频繁，请 5 分钟后重试。")
        attempts.append(now)
        settings = app.state.settings
        valid = await asyncio.to_thread(
            verify_password, request.username, request.password, settings.auth_file
        )
        if not valid:
            raise HTTPException(status_code=401, detail="用户名或密码错误。")
        attempts.clear()
        session = app.state.sessions.issue(request.username)
    response = Response(
        content='{"authenticated":true}',
        media_type="application/json",
        headers={"Cache-Control": "no-store"},
    )
    response.set_cookie(
        key=SESSION_COOKIE,
        value=session,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        secure=http_request.url.scheme == "https",
        samesite="strict",
        path=(settings.base_path.rstrip("/") + "/") if settings.base_path else "/",
    )
    return response


@app.get("/api/v1/auth/session", dependencies=[Depends(require_bearer)])
async def auth_session(http_request: Request):
    token = http_request.cookies.get(SESSION_COOKIE)
    username = app.state.sessions.username(token) if token else "token-authenticated"
    return Response(
        content=json.dumps({"authenticated": True, "username": username}),
        media_type="application/json",
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/v1/auth/logout", dependencies=[Depends(require_bearer)])
async def logout(http_request: Request):
    app.state.sessions.revoke(http_request.cookies.get(SESSION_COOKIE))
    response = Response(
        content='{"authenticated":false}',
        media_type="application/json",
        headers={"Cache-Control": "no-store"},
    )
    response.delete_cookie(
        key=SESSION_COOKIE,
        path=(app.state.settings.base_path.rstrip("/") + "/") if app.state.settings.base_path else "/",
        httponly=True,
        secure=http_request.url.scheme == "https",
        samesite="strict",
    )
    return response


@app.get("/api/v1/health")
async def health():
    return {"service": "hdm-web-api", "web_version": WEB_VERSION, "api_version": "0.1.0", "status": "ok"}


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
        state = await asyncio.to_thread(privileged_status)
        state.pop("history", None)
        active = app.state.update_task
        if active and not active.done() and state.get("status") != "running":
            return {**state, "status": "running", "message": "正在同步更新状态…"}
        if active and active.done() and not active.cancelled() and active.exception():
            app.state.update_task = None
            raise UpdateError("更新代理异常退出，请检查日志与当前版本。")
        return state
    except UpdateError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


class RollbackRequest(UpdateInstallRequest):
    target: StrictStr | None = Field(default=None, pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$")


@app.post("/api/v1/update/rollback", status_code=202, dependencies=[Depends(require_bearer)])
async def rollback_previous_release(request: RollbackRequest):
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
        if request.target and state.get("rollback_target") != request.target:
            raise HTTPException(status_code=409, detail="回滚目标已变化，请刷新并重新确认。")
        app.state.update_task = asyncio.create_task(asyncio.to_thread(start_rollback, request.target))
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
        monitor = getattr(app.state, "monitor", None)
        if monitor:
            return await monitor.read()
        return await asyncio.to_thread(adapter().resources)
    except HDMCommandError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/v1/system/software", dependencies=[Depends(require_bearer)])
async def system_software():
    try:
        return await asyncio.to_thread(adapter().software)
    except HDMCommandError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/v1/software/icon", dependencies=[Depends(require_bearer)])
def software_icon(name: str):
    import re
    if not re.fullmatch(r"[A-Za-z0-9_+.-]{1,160}",name):
        raise HTTPException(404)
    stem=name.removesuffix(".png").removesuffix(".svg")
    paths=[Path("/usr/share/icons")/theme/size/"apps"/(stem+suffix)
           for theme in ("hicolor","Yaru","Adwaita","breeze","Papirus","elementary-xfce","gnome","mate")
           for size,suffix in (("64x64",".png"),("48x48",".png"),("128x128",".png"),("scalable",".svg"),("32x32",".png"),("256x256",".png"),("96x96",".png"),("48",".svg"),("24x24",".png"),("16x16",".png"))]
    paths.extend(Path("/usr/share/icons/hicolor")/size/category/(stem+suffix)
                 for category in ("actions","categories","devices","mimetypes","places","status")
                 for size,suffix in (("48x48",".png"),("64x64",".png"),("scalable",".svg")))
    paths.extend(Path("/usr/share/pixmaps")/(stem+suffix) for suffix in (".png",".svg"))
    paths.extend(Path("/usr/share/icons/hicolor")/size/"apps"/(stem+"-symbolic.svg")
                 for size in ("scalable","symbolic"))
    for path in paths:
        try:
            if not path.is_file():
                continue
            real=path.resolve(strict=True)
            if not real.is_relative_to("/usr/share/icons") and not real.is_relative_to("/usr/share/pixmaps"):
                continue
            if real.is_file() and real.stat().st_size<=524288 and real.stat().st_uid==0:
                return Response(real.read_bytes(),media_type="image/png" if path.suffix==".png" else "image/svg+xml",
                    headers={"Content-Security-Policy":"default-src 'none'; sandbox","Cache-Control":"private,max-age=3600"})
        except (OSError,RuntimeError):
            continue
    raise HTTPException(404)


@app.post("/api/v1/software/plan", dependencies=[Depends(require_bearer)])
async def software_package_plan(request: SoftwarePackageRequest):
    try:
        return await asyncio.to_thread(system_actions.plan, request.action, request.package)
    except system_actions.SystemActionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@app.post("/api/v1/software/action", status_code=202, dependencies=[Depends(require_bearer)])
async def software_package_action(request: SoftwareActionRequest):
    if request.confirm is not True:
        raise HTTPException(status_code=422, detail="Explicit confirmation is required.")
    try:
        return await asyncio.to_thread(system_actions.start, request.action, request.package, request.plan_hash)
    except system_actions.SystemActionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@app.get("/api/v1/software/task", dependencies=[Depends(require_bearer)])
async def software_package_task():
    try:
        return await asyncio.to_thread(system_actions.status)
    except system_actions.SystemActionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


class LaunchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    identifier: StrictStr = Field(max_length=256)
    confirm: StrictBool


class ServiceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["start", "stop", "restart"]
    confirm: StrictBool


async def system_call(operation, *args):
    try:
        return await asyncio.to_thread(operation, *args)
    except system_actions.SystemActionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@app.get("/api/v1/software/search", dependencies=[Depends(require_bearer)])
async def search_packages(q: str, page: int = 1):
    if not 2 <= len(q.strip()) <= 100 or not 1 <= page <= 10000:
        raise HTTPException(status_code=422, detail="请输入 2 至 100 个字符及有效页码。")
    try:
        return await asyncio.to_thread(catalog.search, q, page)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise HTTPException(status_code=503, detail="无法读取 APT 本地索引，请检查软件源。") from exc


@app.get("/api/v1/tasks", dependencies=[Depends(require_bearer)])
async def history():
    records = await system_call(system_actions.history)
    try:
        records["items"].extend((await asyncio.to_thread(privileged_status)).get("history", []))
    except UpdateError:
        records["warning"] = "更新任务记录暂不可用。"
    records["items"].sort(key=lambda t: t.get("updated_at", 0), reverse=True)
    records["items"] = records["items"][:50]
    return records


class ConsoleOperation(BaseModel):
    model_config=ConfigDict(extra="forbid")
    action: Literal["info","install","permission","password","servers","mirror"]
    confirm: StrictBool=False
    mirror: Literal["status","official","tuna","aliyun","ustc","restore"]="status"
    server: StrictStr=Field(default="",max_length=255)
    relay: StrictStr=Field(default="",max_length=255)
    key: StrictStr=Field(default="",max_length=256)
    password: StrictStr=Field(default="",max_length=512,repr=False)
    flag: StrictStr=Field(default="",max_length=64)
    value: Literal["Y","N"]="N"


@app.post("/api/v1/system/operations", dependencies=[Depends(require_bearer)])
async def console_operations(request: ConsoleOperation):
    if request.action!="info" and not (request.action=="mirror" and request.mirror=="status") and not request.confirm:
        raise HTTPException(422,"请确认系统变更。")
    data=request.model_dump(exclude_unset=True)
    if request.action=="mirror":
        data["mirror"]=request.mirror
    else:
        data.pop("mirror",None)
    result=await system_call(system_actions._call,["console-ops"],950,data)
    if result.get("error"):
        raise HTTPException(409,result["error"])
    return result


@app.get("/api/v1/rustdesk", dependencies=[Depends(require_bearer)])
async def rustdesk_status():
    return await system_call(system_actions.rustdesk, "status")


@app.post("/api/v1/rustdesk", dependencies=[Depends(require_bearer)])
async def rustdesk_service(request: ServiceRequest):
    if not request.confirm:
        raise HTTPException(status_code=422, detail="请明确确认服务操作。")
    return await system_call(system_actions.rustdesk, request.action)


@app.post("/api/v1/software/launch", dependencies=[Depends(require_bearer)])
async def launch(request: LaunchRequest):
    if not request.confirm:
        raise HTTPException(status_code=422, detail="请确认启动应用。")
    return await system_call(system_actions.launch, request.identifier)


@app.get("/api/v1/system/desktop-environments", dependencies=[Depends(require_bearer)])
async def desktop_environment_inventory():
    try:
        return await asyncio.to_thread(detect_desktop_environment)
    except DesktopInventoryError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


DESKTOP_RUNTIME = Path("/run/hdm-desktop")


CONTROL = Path("/var/lib/hdm-desktop-control")


def profile():
    try:
        value = policy.upgrade(json.loads((CONTROL / "profile.json").read_text()))
        return value if not policy.issues(value) else {}
    except (OSError, ValueError):
        return {}


def desktop_controller():
    choice = profile()
    if choice.get("mode")=="system" or choice.get("access")=="rdp":
        raise HTTPException(409,"共享会话仅允许在原桌面调整分辨率。")
    if choice.get("protocol") in {"wayland", "xorg"}:
        try:
            display = (CONTROL / "display").read_text().strip()
        except OSError as exc:
            raise HTTPException(409, "请先开启网页桌面。") from exc
        return DesktopDisplayController(display, "", str(DESKTOP_RUNTIME / "Xauthority"))
    if choice.get("protocol") != "vnc":
        raise HTTPException(409, "请先选择桌面环境与屏幕技术。")
    return app.state.desktop_display


class DesktopProfileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["virtual","system"]
    manager: Literal["gdm3","lightdm","lightdm-auto","gdm3-auto","sddm-auto","sddm","none","keep"]
    output: Literal["physical","dummy","vkms","xvfb","tigervnc","keep"]
    access: Literal["web","web-rustdesk","rustdesk","vnc","rdp"]
    desktop: Literal["gnome", "xfce", "mate", "kde", "external"]
    protocol: Literal["xorg", "wayland", "vnc"]
    confirm: StrictBool = False


SHARED = Path("/run/hdm-system-share")


def desktop_socket(choice):
    return SHARED/"user/rfb.sock" if choice.get("mode")=="system" else DESKTOP_RUNTIME/"rfb.sock"


def rdp_active(unit="xrdp.service"):
    try:
        return subprocess.run(["/usr/bin/systemctl","is-active","--quiet",unit],
                              timeout=4, check=False).returncode==0
    except (OSError,subprocess.TimeoutExpired):
        return False


@app.post("/api/v1/desktop/compatibility", dependencies=[Depends(require_bearer)])
async def check_desktop(request: DesktopProfileRequest):
    problems = policy.issues(request.model_dump())
    return {"compatible":not problems,"issues":problems}


@app.get("/api/v1/desktop/profile", dependencies=[Depends(require_bearer)])
async def desktop_profile():
    choice = profile()
    try:
        result = json.loads((CONTROL / "result.json").read_text())
    except (OSError, ValueError):
        result = {}
    if result.get("state") == "starting" and time.time() - result.get("time",0) > 15:
        actual = await system_call(system_actions._call, ["desktop","status"])
        if not actual.get("busy"):
            result = {"state":"ready"} if managed_ready() else {"state":"failed","stage":"service"}
    ready = bool(choice) and choice.get("protocol") != "vnc" and managed_ready(choice)
    if choice.get("access")=="rdp":
        ready = await asyncio.to_thread(rdp_active)
    if choice.get("access")=="rustdesk":
        ready = await asyncio.to_thread(rdp_active,"rustdesk.service")
    if result.get("state")=="starting" and ready and choice.get("access")!="rustdesk":
        result={"state":"ready"}
    identity={}
    if ready and choice.get("mode")=="system" and choice["access"] in ("web","web-rustdesk"):
        try:
            identity=json.loads((SHARED/"ready").read_text())
        except (OSError,ValueError):
            ready=False
    return {**choice, "backup":(CONTROL/"boot-backup.json").is_file(), "ready":ready, "setup":result, "identity":identity}


@app.post("/api/v1/desktop/profile/{operation}", dependencies=[Depends(require_bearer)])
async def desktop_operation(operation: Literal["select","start","stop","prepare","restore","deploy"], request: DesktopProfileRequest):
    if operation != "select" and not request.confirm:
        raise HTTPException(422, "请先确认桌面操作。")
    args = ["desktop", operation]
    if operation != "stop":
        values = request.model_dump()
        problems = policy.issues(values)
        if problems:
            raise HTTPException(422, " ".join(problems))
        args.extend(values[k] for k in policy.KEYS)
    return await system_call(system_actions._call, args, 35)


def managed_ready(choice=None):
    # Opening test connections without an RFB handshake can blacklist the proxy.
    choice = choice or profile()
    if choice.get("access") in ("rdp","rustdesk"):
        return False
    runtime = SHARED if choice.get("mode")=="system" else DESKTOP_RUNTIME
    socket = desktop_socket(choice)
    try:
        return ((runtime / "ready").is_file() and socket.is_socket()
                and not socket.is_symlink() and not socket.stat().st_mode & 0o007
                and os.access(socket, os.W_OK))
    except OSError:
        return False


@app.get("/api/v1/desktop/status", dependencies=[Depends(require_bearer)])
async def desktop_status():
    settings = app.state.settings
    assets_ready = (settings.novnc_dir / "core" / "rfb.js").is_file()
    choice = profile()
    managed = choice.get("protocol") in {"xorg","wayland"}
    if choice.get("access")=="rustdesk":
        return {"available":False,"configured":True,"reason":"请使用 RustDesk 客户端。"}
    if choice.get("access")=="rdp":
        return {"available":False,"configured":True,"reason":"请使用原生 RDP 客户端。"}
    if choice.get("protocol") not in {"vnc","xorg","wayland"}:
        return {"available":False, "configured":False, "reason":"请先选择桌面环境与屏幕技术。"}
    if managed:
        vnc_ready = managed_ready(choice)
    else:
        listener_is_private = vnc_listener_is_loopback(settings.desktop_vnc_port)
        vnc_ready = listener_is_private and await can_connect_vnc(
            settings.desktop_vnc_host, settings.desktop_vnc_port
        )
    return {
        "available": assets_ready and vnc_ready,
        "novnc_available": assets_ready,
        "vnc_available": vnc_ready,
        "managed": managed, "configured": True,
        "screen": choice["desktop"].upper() if managed else "localhost",
        "reason": None if assets_ready and vnc_ready else
            "noVNC assets are missing" if not assets_ready else "正在等待 HDM 桌面服务就绪" if managed else "VNC must be listening on loopback only",
    }


@app.get("/api/v1/desktop/display", dependencies=[Depends(require_bearer)])
async def desktop_display_status():
    async with app.state.desktop_display_lock:
        return await asyncio.to_thread(desktop_controller().status)


@app.post("/api/v1/desktop/display", dependencies=[Depends(require_bearer)])
async def set_desktop_resolution(request: DesktopResolutionRequest):
    async with app.state.desktop_display_lock:
        try:
            return await asyncio.to_thread(
                desktop_controller().set_resolution,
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
    choice = profile()
    if choice.get("protocol") not in {"vnc","xorg","wayland"}:
        await websocket.close(code=4403)
        return
    managed = choice.get("protocol") in {"xorg","wayland"}
    if managed:
        if not managed_ready(choice):
            await websocket.close(code=1013)
            return
    elif not vnc_listener_is_loopback(settings.desktop_vnc_port):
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
            asyncio.open_unix_connection(desktop_socket(choice))
            if managed else
            asyncio.open_connection(settings.desktop_vnc_host, settings.desktop_vnc_port),
            timeout=3,
        )
        if managed and choice.get("mode")=="system":
            import socket as sockets
            import struct
            peer=writer.get_extra_info("socket")
            pid,uid,_=struct.unpack("3i",peer.getsockopt(sockets.SOL_SOCKET,sockets.SO_PEERCRED,12))
            identity=json.loads((SHARED/"ready").read_text())
            if uid!=identity.get("uid") or not managed_ready(choice):
                await websocket.close(code=4403)
                return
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
        if managed and choice.get("mode")=="system":
            async def guard():
                while managed_ready(choice) and profile()==choice:
                    if json.loads((SHARED/"ready").read_text())!=identity:
                        return
                    await asyncio.sleep(1)
            tasks.append(asyncio.create_task(guard()))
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


@app.api_route("/api/{unknown_api_path:path}", methods=["GET", "HEAD"])
async def reject_unknown_api_read(unknown_api_path: str):
    raise HTTPException(status_code=404, detail="Not found")


@app.api_route("/{unknown_path:path}", methods=["POST", "PUT", "PATCH", "DELETE"])
async def reject_unknown_mutation(unknown_path: str):
    raise HTTPException(status_code=404, detail="Not found")


_novnc_dir = Path(os.environ.get("HDM_WEB_NOVNC_DIR", "/usr/share/novnc"))
if (_novnc_dir / "core" / "rfb.js").is_file():
    app.mount("/novnc", StaticFiles(directory=str(_novnc_dir), html=False), name="novnc")

_frontend_dir = RELEASE / "web" / "frontend" / "dist"
if (_frontend_dir / "index.html").is_file():
    app.mount("/", StaticFiles(directory=str(_frontend_dir), html=True), name="frontend")

# Production deployments use an unguessable path segment in front of every
# API, static asset and WebSocket route. An empty prefix remains available for
# local development and unit tests.
app.add_middleware(AccessPathMiddleware, prefix=os.environ.get("HDM_WEB_BASE_PATH", ""))
