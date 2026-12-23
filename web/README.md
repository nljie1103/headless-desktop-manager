# HDM Web Console — foundation

This directory starts the browser-based console over the existing HDM engine. It does not replace the terminal CLI and does not expose privileged or general system mutations. The desktop page provides a narrowly scoped unprivileged display-mode switch, live VNC stream bandwidth controls, and optional browser-to-display resolution synchronization with high-DPI selection and safe original-resolution restoration.

## Current scope

- Vue 3 + TypeScript browser console with a responsive dark management layout.
- FastAPI read-only API over existing HDM status, diagnosis, and desktop-chain JSON interfaces.
- Bearer authentication for all machine information; token remains in page memory.
- API refuses to start as root or without a valid private token file.
- Fixed allowlist of read-only CLI arguments; no shell or arbitrary-command endpoint.
- Browser remote desktop with full-screen, fit/native scaling, manual resolution controls, opt-in automatic browser-viewport synchronization (550 ms debounce and supported-mode selection), image quality/compression, manual text-only clipboard transfer (1 MB safety limit, no automatic sync) and PNG screenshots.
- Authenticated XRandR resolution changes limited to a fixed allowlist and modes advertised by the selected local display.
- Server-side VNC stream downlink shaping with fixed Kbps presets and live transmit/receive counters.
- No permissive CORS; same-origin requests are proxied to a loopback API.

## Local development

Backend, from web/backend:

    python -m venv .venv
    .venv/bin/pip install -r requirements.txt
    umask 077
    openssl rand -hex 32 > /tmp/hdm-web-token
    chmod 600 /tmp/hdm-web-token
    HDM_WEB_HDM_EXECUTABLE=/absolute/path/to/hdm HDM_WEB_TOKEN_FILE=/tmp/hdm-web-token HDM_WEB_DISPLAY=:1 PYTHONPATH=. .venv/bin/uvicorn hdm_web.main:app --host 127.0.0.1 --port 8765

Frontend, from web/frontend:

    npm ci
    npm run test:sizing
    npm run build
    npm run dev

Vite serves the frontend on 127.0.0.1:5173 and proxies /api to the local backend on 127.0.0.1:8765.

For local repository development, web/backend/dev/hdm wraps the repository's current hdm.sh. It is not a production install entrypoint.

## Online updates

The maintenance sidebar includes a stable-release updater. It reads the latest non-draft, non-prerelease GitHub Release, requires the exact HDM asset name and a GitHub SHA256 digest, and delegates installation to the existing archive verifier and atomic release switch. The page displays release notes, asset size, digest, task log, installed versions and a rollback-to-previous-version action. It does not install development-branch previews and does not automatically restart the Web API.

The API must remain unprivileged. To enable updates, run the following once from the repository root as root, replacing WEB_SERVICE_ACCOUNT with the actual account running Uvicorn:

    sudo bash web/install-updater-agent.sh WEB_SERVICE_ACCOUNT

This installs a root-owned fixed-operation helper and a sudoers rule limited to status, versions, install-release, and rollback-previous. The helper accepts no arbitrary shell command, path, tag, URL, or environment input. Do not grant the Web API account general sudo access. If the helper is not provisioned, update metadata can still be inspected but installation and rollback are unavailable.

After updating HDM, restart the Web API process through its normal service supervisor to load the newly installed code and frontend bundle. The updater deliberately does not guess or restart a service name.


## Desktop environment inventory

The separate Desktop Environments page is a read-only inventory, distinct from the browser Remote Desktop page. It detects installed package evidence for GNOME, KDE Plasma, XFCE and MATE, and lists Xorg/Wayland session entry files. It does not infer an active login from installed files. Installation, switching and removal are intentionally unavailable until the privileged task/rollback workflow is implemented.
