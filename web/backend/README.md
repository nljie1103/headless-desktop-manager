# HDM Web Console — foundation

This directory starts the browser-based console over the existing HDM engine. It does not replace the terminal CLI and does not yet perform system mutations.

## Current scope

- FastAPI read-only API over existing HDM status, diagnosis, and desktop-chain JSON interfaces.
- Bearer authentication for all machine information.
- API refuses to start as root and refuses to start without a valid private token file.
- Fixed allowlist of read-only CLI arguments; no shell or arbitrary-command endpoint.
- Dedicated fast live-resource endpoint for CPU utilization, memory, root/data disk, network rates, uptime and process count.
- Authenticated read-only software inventory for installed Debian packages and visible desktop application launchers; raw Exec commands are never exposed.
- Browser desktop bridge: same-origin noVNC assets, loopback-only VNC TCP target, short-lived one-use WebSocket tickets, origin checks and a single interactive connection.

### Browser desktop configuration

- Install noVNC assets with the operating-system package manager (Debian/Ubuntu: apt install novnc).
- Keep an existing TigerVNC/X11 VNC listener bound only to 127.0.0.1 or ::1. HDM checks /proc/net/tcp and tcp6 and refuses a port that also listens on a wildcard or non-loopback address.
- HDM_WEB_VNC_HOST defaults to 127.0.0.1 and only accepts literal loopback IP addresses (no DNS names).
- HDM_WEB_VNC_PORT defaults to 5901.
- HDM_WEB_NOVNC_DIR defaults to /usr/share/novnc.
- Run Uvicorn with exactly one worker: tickets and the single-viewer lock are process-local.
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

Provision the token file as a regular file owned by the dedicated API service account, mode 0600 or stricter, containing 32–256 bytes. Keep its parent directory private. The API must run as an unprivileged service account and must not receive unrestricted sudo access. The production listener must remain on loopback behind a same-origin HTTPS reverse proxy with a strict hostname allowlist. Run one Uvicorn worker while desktop tickets and the viewer lock remain process-local.

## Not implemented in this milestone

- Privileged agent or system write operations.
- Install, update, uninstall, or service-control API.
- Task execution and persistence.
- Public listener, user management, or browser token persistence.

These are separate security milestones. Do not add arbitrary shell execution as a shortcut.
