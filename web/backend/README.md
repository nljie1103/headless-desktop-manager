# HDM Web Console — foundation

This directory starts the browser-based console over the existing HDM engine. It does not replace the terminal CLI. Its only system-side write is a narrowly constrained, unprivileged XRandR resolution change; general system mutations are not exposed.

## Current scope

- Read-only FastAPI system-information API over existing HDM status, diagnosis, and desktop-chain JSON interfaces.
- Bearer authentication for all machine information.
- API refuses to start as root and refuses to start without a valid private token file.
- Fixed allowlist of read-only CLI arguments; no shell or arbitrary-command endpoint.
- Dedicated fast live-resource endpoint for CPU utilization, memory, root/data disk, network rates, uptime and process count.
- Authenticated read-only software inventory for installed Debian packages and visible desktop application launchers; raw Exec commands are never exposed.
- Browser desktop bridge: same-origin noVNC assets, loopback-only VNC TCP target, short-lived one-use WebSocket tickets, origin checks and a single interactive connection. Clipboard text is transferred only after an explicit user click; there is no automatic background clipboard sync.
- Narrow remote display controls through the local XRandR interface. The API only selects a mode already advertised by the connected virtual display and included in the fixed allowlist; no arbitrary command execution is exposed.
- Server-side desktop stream shaping with fixed Kbps presets, live transmit/receive counters and one-second rate samples. The cap applies to VNC stream payloads sent from the server to the browser; it does not claim to cap TCP/TLS/IP overhead.

### Browser desktop configuration

- Install noVNC assets with the operating-system package manager (Debian/Ubuntu: apt install novnc x11-xserver-utils).
- Keep an existing TigerVNC/X11 VNC listener bound only to 127.0.0.1 or ::1. HDM checks /proc/net/tcp and tcp6 and refuses a port that also listens on a wildcard or non-loopback address.
- HDM_WEB_VNC_HOST defaults to 127.0.0.1 and only accepts literal loopback IP addresses (no DNS names).
- HDM_WEB_VNC_PORT defaults to 5901.
- HDM_WEB_NOVNC_DIR defaults to /usr/share/novnc.
- HDM_WEB_DISPLAY defaults to :1. Override it only with a local X11 display such as :2; remote X display strings are rejected.
- HDM_WEB_DISPLAY_OUTPUT is optional. Set it to the exact connected RandR output (for example VNC-0) when the display exposes multiple outputs without a unique primary. Otherwise the unique primary output, or the sole connected output, is selected; ambiguous multi-output layouts fail closed.
- HDM_WEB_XAUTHORITY_FILE is optional and, when set, must be an absolute path. The API account must already have permission to control that desktop; do not grant root or unrestricted sudo.
- Resolution changes are limited to a fixed allowlist and modes advertised by the selected display. The controller verifies the active mode after every change.
- Browser-to-display synchronization is opt-in. A ResizeObserver watches the visible desktop viewport, waits for 550 ms of stable size, then chooses a supported mode using viewport aspect ratio and available area. If the viewport is smaller than the smallest real mode, that mode is retained and noVNC scales it down.
- The bandwidth limiter applies to VNC stream bytes sent to the browser, uses fixed Kbps presets, and reports application-layer transmit/receive rates. It is not a promise to cap total wire-level TCP/TLS/IP traffic.
- Run Uvicorn with exactly one worker: tickets, display-operation lock, traffic controller and the single-viewer lock are process-local.
- The reverse proxy must forward WebSocket Upgrade headers for /api/; never publish the VNC TCP port or a standalone websockify listener.

- No permissive CORS; deployment is same-origin behind a loopback reverse proxy.

## Development

Create a virtual environment and install requirements.txt, then run from this directory:

    python -m venv .venv
    .venv/bin/pip install -r requirements.txt
    umask 077
    openssl rand -hex 32 > /tmp/hdm-web-token
    chmod 600 /tmp/hdm-web-token
    HDM_WEB_HDM_EXECUTABLE=/absolute/path/to/hdm HDM_WEB_TOKEN_FILE=/tmp/hdm-web-token PYTHONPATH=. .venv/bin/uvicorn hdm_web.main:app --host 127.0.0.1 --port 8765

For local repository development, dev/hdm is a wrapper around the repository's current hdm.sh. It is not a production install entrypoint.

Run tests:

    PYTHONPATH=. .venv/bin/python -m unittest discover -s tests -v

## Production requirements

Provision the token file as a regular file owned by the dedicated API service account, mode 0600 or stricter, containing 32–256 bytes. Keep its parent directory private. The API must run as an unprivileged service account and must not receive unrestricted sudo access. The production listener must remain on loopback behind a same-origin HTTPS reverse proxy with a strict hostname allowlist. Run one Uvicorn worker because desktop tickets, display-operation lock, traffic controller and the viewer lock remain process-local.

## Not implemented in this milestone

- Privileged agent or general system write operations. The only write operation is the constrained, unprivileged XRandR mode switch described above.
- Install, update, uninstall, or service-control API.
- Task execution and persistence.
- Public listener, user management, or browser token persistence.

These are separate security milestones. Do not add arbitrary shell execution as a shortcut.


## Restricted HDM online updater

The API remains non-root. Online installation and rollback require the root-owned helper provisioned from the repository root:

    sudo bash web/install-updater-agent.sh WEB_SERVICE_ACCOUNT

Replace the placeholder with the account that runs the API. The generated sudoers entry allows only four exact helper operations. The helper validates the managed /opt/hdm/current symlink and root ownership before updating, uses the existing GitHub Release SHA256 and archive verification pipeline, keeps older release directories, and records a bounded log under /var/log/hdm/. Never add a wildcard sudo rule or expose arbitrary command execution.
