# HDM Web Console — foundation

This directory starts the browser-based console over the existing HDM engine. It does not replace the terminal CLI and does not yet perform system mutations.

## Current scope

- Vue 3 + TypeScript browser console with a responsive dark management layout.
- FastAPI read-only API over existing HDM status, diagnosis, and desktop-chain JSON interfaces.
- Bearer authentication for all machine information; token remains in page memory.
- API refuses to start as root or without a valid private token file.
- Fixed allowlist of read-only CLI arguments; no shell or arbitrary-command endpoint.
- No permissive CORS; same-origin requests are proxied to a loopback API.

## Local development

Backend, from web/backend:

    python -m venv .venv
    .venv/bin/pip install -r requirements.txt
    umask 077
    openssl rand -hex 32 > /tmp/hdm-web-token
    chmod 600 /tmp/hdm-web-token
    HDM_WEB_HDM_EXECUTABLE=/absolute/path/to/hdm HDM_WEB_TOKEN_FILE=/tmp/hdm-web-token PYTHONPATH=. .venv/bin/uvicorn hdm_web.main:app --host 127.0.0.1 --port 8765

Frontend, from web/frontend:

    npm ci
    npm run dev

Vite serves the frontend on 127.0.0.1:5173 and proxies /api to the local backend on 127.0.0.1:8765.

For local repository development, web/backend/dev/hdm wraps the repository's current hdm.sh. It is not a production install entrypoint.

## Not implemented in this milestone

- Privileged agent or system write operations.
- Install, update, uninstall, or service-control API.
- Task execution and persistence.
- Production installer / systemd service / reverse-proxy configuration.
- Public listener, user management, or browser token persistence.

These are separate security milestones. Do not add arbitrary shell execution as a shortcut.
