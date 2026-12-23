# HDM Web API

FastAPI backend for the HDM browser console. The production process runs as the dedicated unprivileged hdm-web account and is supervised by hdm-web.service.

## Authentication

- Production login uses a private JSON authentication file (HDM_WEB_AUTH_FILE, default /etc/hdm/web-auth.json) containing a salted scrypt password hash.
- The file must be a regular non-symlink file owned by root, group-readable by hdm-web, and mode 0640.
- Successful login creates a 12-hour in-memory session and sets an HttpOnly, SameSite=Strict, Secure cookie.
- Login attempts are rate-limited; cookie-authenticated state-changing requests require a matching same-origin Origin.
- The API refuses to run as root and requires either a valid production authentication file or a private legacy Bearer token.
- The Bearer token path remains for local development and controlled legacy compatibility; the production installer provisions username/password login.

## Runtime and deployment

Production deployment is handled by web/install-console-service.sh from the repository/release root. It creates a dedicated service account, Python venv, builds the frontend if the release bundle lacks it, installs the restricted updater helper, and deploys a systemd service bound to 127.0.0.1. Default HTTP port is 8765; the terminal's option 3 updates the port and login credentials with an atomic write, service restart, health check and rollback on failure.

Use HTTPS/WSS at the public edge. The production default enables Secure cookies; do not expose the API directly over public plain HTTP. Keep the reverse proxy on the same origin, preserve Host, set X-Forwarded-Proto correctly, and preserve WebSocket Upgrade headers.

Run exactly one Uvicorn worker because desktop tickets, display-operation lock, traffic controller, login rate limiter and the single-viewer lock are process-local.

## Development

    python -m venv .venv
    .venv/bin/pip install -r requirements.txt
    python ../console-admin.py --initialize-dev --auth-file /tmp/hdm-web-auth.json
    HDM_WEB_HDM_EXECUTABLE=/absolute/path/to/hdm HDM_WEB_AUTH_FILE=/tmp/hdm-web-auth.json HDM_WEB_COOKIE_SECURE=0 PYTHONPATH=. .venv/bin/uvicorn hdm_web.main:app --host 127.0.0.1 --port 8765

For local repository development, dev/hdm wraps the repository's current hdm.sh. It is not a production install entrypoint.

Run tests:

    PYTHONPATH=. .venv/bin/python -m unittest discover -s tests -v

## Security boundaries

- Fixed read-only HDM CLI allowlist; no arbitrary shell or command endpoint.
- VNC target must be a literal loopback IP and listener checks reject wildcard/LAN listeners.
- noVNC is served same-origin; browser WebSocket requires Origin validation and a one-use short-lived ticket.
- Clipboard transfer is explicit and text-only; no background synchronization.
- Resolution changes select only modes advertised by the connected virtual display and included in the fixed allowlist.
- The updater uses a root-owned fixed-operation helper and exact sudoers command entries, then schedules a delayed Web service restart after update or rollback. No general sudo permission is granted.
- General desktop install/switch/remove, package mutation and service-control actions are not exposed as arbitrary web operations.
