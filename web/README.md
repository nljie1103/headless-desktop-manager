# HDM Web Console

HDM Web Console is the primary browser-based Linux desktop management interface. The terminal remains intentionally small and is used for install, update, console configuration and uninstall, plus explicit SSH recovery commands.

## Production deployment

The main HDM installer automatically runs web/install-console-service.sh after placing the selected HDM release. HDM uninstall stops and removes the managed service unit and its updater sudoers entry while preserving the console auth/config files and user data. To provision or repair the Web service manually from the installed release source:

    sudo bash /opt/hdm/current/web/install-console-service.sh

The installer:

- Creates the dedicated, non-login hdm-web system account.
- Installs the Python virtual environment and builds the frontend when the release bundle does not already contain web/frontend/dist.
- Installs noVNC assets and the restricted updater helper/sudoers entry.
- Creates /etc/systemd/system/hdm-web.service and enables it at boot.
- Binds Uvicorn to 127.0.0.1 only (default port 8765).
- Creates a private login record if one does not exist and creates the initial admin account (username admin) and prints its random password once.
- Runs a local health check before reporting success.

The browser UI is served by the same FastAPI origin. No separate Vite development server or public frontend listener is needed in production.

## Console configuration

Run sudo hdm and choose 3. 控制台配置. The configuration flow supports:

- Port: 1024–65535, default 8765.
- Username: 3–32 letters, digits, dot, underscore or hyphen.
- Password: 12–1024 characters. Leave it blank to keep the existing password; if entered, it must be confirmed twice.

The listener remains fixed to 127.0.0.1. Configuration files are atomically replaced with restrictive ownership and permissions. HDM restarts hdm-web.service, checks /api/v1/health, and restores both previous files if the restart or health check fails.

The password is never stored in plaintext. /etc/hdm/web-auth.json contains a salted scrypt password hash and is root-owned, group-readable by hdm-web with mode 0640. /etc/hdm/web-console.env is root-owned and mode 0600.

## Browser authentication and transport

- Production login uses username/password and a 12-hour in-memory server session.
- The browser receives an HttpOnly, SameSite=Strict, Secure session cookie; the password and session identifier are not written to localStorage or sessionStorage.
- Login is rate-limited to five failed attempts per source address per five-minute window.
- Cookie-authenticated state-changing requests require a matching same-origin Origin.
- Logout revokes the in-memory session. Restarting the Web service also invalidates existing sessions.
- Production defaults HDM_WEB_COOKIE_SECURE=1. Access the console through HTTPS/WSS. Do not expose the loopback service through a plain HTTP public endpoint. Configure your HTTPS reverse proxy or HTTPS-capable ingress to forward to 127.0.0.1:<configured-port>, preserve the original Host, set X-Forwarded-Proto to https, and preserve WebSocket Upgrade headers.
- The API retains the private Bearer-token mechanism as a development/legacy compatibility path; the production installer provisions username/password authentication.

### Example Nginx reverse-proxy location

Terminate TLS at Nginx (or an equivalent HTTPS ingress), then proxy to the HDM loopback listener. Replace the certificate paths and server name with your own:

    server {
        listen 443 ssl;
        server_name hdm.example.com;
        ssl_certificate /etc/letsencrypt/live/hdm.example.com/fullchain.pem;
        ssl_certificate_key /etc/letsencrypt/live/hdm.example.com/privkey.pem;

        location / {
            proxy_pass http://127.0.0.1:8765;
            proxy_http_version 1.1;
            proxy_set_header Host $host;
            proxy_set_header X-Forwarded-Proto $scheme;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
            proxy_set_header Upgrade $http_upgrade;
            proxy_set_header Connection "upgrade";
            proxy_read_timeout 3600s;
        }
    }

The reverse proxy must preserve the same public origin for the UI, API and WebSocket endpoint. Do not publish port 8765 or the VNC port directly.

## Current scope

- Vue 3 + TypeScript browser console with a responsive management layout.
- FastAPI system information API over existing HDM status, diagnosis, desktop-chain, software and resource interfaces.
- Separate desktop-environment inventory for GNOME, KDE Plasma, XFCE, MATE, Xorg and Wayland session evidence.
- Browser remote desktop through same-origin noVNC assets and a loopback-only VNC TCP target.
- Short-lived, one-use WebSocket tickets, Origin checks and a single interactive connection lock.
- Full-screen, fit/native scaling, resolution selection, optional browser-viewport synchronization, image quality/compression, text-only clipboard transfer and PNG screenshots.
- Fixed Kbps stream-shaping presets and live transmit/receive counters.
- Stable-release online updater using the existing SHA256/archive verification and atomic release switch; it schedules a delayed hdm-web.service restart after update or rollback.
- No arbitrary shell/command endpoint. General desktop installation, switching, package mutation and service control remain unavailable until each operation has a dedicated privileged contract, preflight, task log and rollback design.

## Local development

Backend, from web/backend:

    python -m venv .venv
    .venv/bin/pip install -r requirements.txt
    python ../console-admin.py --initialize-dev --auth-file /tmp/hdm-web-auth.json
    HDM_WEB_HDM_EXECUTABLE=/absolute/path/to/hdm HDM_WEB_AUTH_FILE=/tmp/hdm-web-auth.json HDM_WEB_COOKIE_SECURE=0 PYTHONPATH=. .venv/bin/uvicorn hdm_web.main:app --host 127.0.0.1 --port 8765

Frontend, from web/frontend:

    npm ci
    npm run test:sizing
    npm run build
    npm run dev

Vite serves development UI on 127.0.0.1:5173 and proxies /api and /novnc to the local API on 127.0.0.1:8765.

For local repository development, web/backend/dev/hdm wraps the repository's current hdm.sh. It is not a production install entrypoint.

## Desktop display configuration

- Install noVNC assets with the operating-system package manager (Debian/Ubuntu: apt install novnc x11-xserver-utils).
- Keep an existing TigerVNC/X11 VNC listener bound only to 127.0.0.1 or ::1.
- HDM_WEB_VNC_HOST defaults to 127.0.0.1 and accepts only literal loopback IP addresses.
- HDM_WEB_VNC_PORT defaults to 5901.
- HDM_WEB_NOVNC_DIR defaults to /usr/share/novnc.
- HDM_WEB_DISPLAY defaults to :1.
- HDM_WEB_DISPLAY_OUTPUT is optional; set it to the exact connected RandR output when multiple outputs are ambiguous.
- HDM_WEB_XAUTHORITY_FILE is optional and must be absolute. The API account must already have permission to control that desktop; do not grant root or unrestricted sudo.

## Restricted online updater

The production installer provisions the root-owned fixed-operation helper for hdm-web. Its sudoers entry allows only status, versions, install-release and rollback-previous. Never grant the Web API account general sudo access or arbitrary command execution.
