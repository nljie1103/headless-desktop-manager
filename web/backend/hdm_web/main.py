from __future__ import annotations
import os
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from .adapter import HDMCommandError, HDMReadOnlyAdapter
from .auth import load_token, require_bearer
from .config import Settings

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
    yield

app = FastAPI(title="HDM Web API", version="0.1.0",
              description="Read-only Web API foundation for HDM.",
              docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[], allow_credentials=False,
                   allow_methods=["GET"],
                   allow_headers=["Authorization", "Content-Type"])

@app.get("/api/v1/health")
async def health():
    return {"service": "hdm-web-api", "api_version": "0.1.0", "status": "ok"}

def adapter() -> HDMReadOnlyAdapter:
    return app.state.adapter

@app.get("/api/v1/system/overview", dependencies=[Depends(require_bearer)])
async def system_overview():
    try: return adapter().overview()
    except HDMCommandError as exc: raise HTTPException(status_code=503, detail=str(exc)) from exc

@app.get("/api/v1/system/diagnosis", dependencies=[Depends(require_bearer)])
async def system_diagnosis():
    try: return adapter().diagnosis()
    except HDMCommandError as exc: raise HTTPException(status_code=503, detail=str(exc)) from exc

@app.get("/api/v1/system/desktop-chain", dependencies=[Depends(require_bearer)])
async def desktop_chain():
    try: return adapter().desktop_chain()
    except HDMCommandError as exc: raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/v1/system/resources", dependencies=[Depends(require_bearer)])
async def system_resources():
    try: return adapter().resources()
    except HDMCommandError as exc: raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/v1/system/software", dependencies=[Depends(require_bearer)])
async def system_software():
    try: return adapter().software()
    except HDMCommandError as exc: raise HTTPException(status_code=503, detail=str(exc)) from exc
