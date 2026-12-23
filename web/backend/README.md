# HDM Web API

FastAPI backend for the HDM browser console. The production process runs as the dedicated unprivileged hdm-web account and is supervised by hdm-web.service.

## Authentication

- Production login uses a private JSON authentication file (HDM_WEB_AUTH_FILE, default /etc/hdm/web-auth.json) containing a salted scrypt password hash.
- The file must be a regular non-symlink file owned by root, group-readable by hdm-web, and mode 0640.
- Successful login creates a 12-hour in-memory session and sets an HttpOnly, SameSite=Strict cookie. The Secure attribute is added automatically for HTTPS requests; direct HTTP uses a non-Secure cookie.
- Login attempts are rate-limited; cookie-authenticated state-changing requests require a matching same-origin Origin.
- The API refuses to run as root and requires either a valid production authentication file or a private legacy Bearer token.
- The Bearer token path remains for local development and controlled legacy compatibility; the production installer provisions username/password login.

## Runtime and deployment

Production deployment is handled by web/install-console-service.sh from the repository/release root. It creates a dedicated service account, Python venv, builds the frontend if the release bundle lacks it, installs the restricted updater and software-management helpers, and deploys a systemd service. First-run setup selects 0.0.0.0 for public access or a private LAN IPv4/loopback for LAN-only access; default HTTP port is 8765. It also configures an optional advertised IP/domain, random path prefix, username and password. Terminal option 3 updates these values with atomic writes, service restart, health check and rollback on failure.

HTTP and HTTPS are both supported. Public HTTP is unencrypted and exposes credentials and sessions to on-path attackers; HTTPS is recommended. HTTPS requests receive Secure cookies automatically. Keep the reverse proxy on the same origin and preserve the configured random path prefix, Host, X-Forwarded-Proto and WebSocket Upgrade headers.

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
- The updater uses a root-owned fixed-operation helper and exact sudoers command entries, then schedules a delayed Web service restart after update or rollback.
- Software install/remove uses a separate root-owned helper with a strict Debian package-name schema. The apt-get --print-uris preview must prove that install removes nothing and remove affects only the selected package; the preview fingerprint is checked on confirmation and again in the worker before mutation. Protected OS, SSH/network, desktop-session and remote-access packages cannot be removed through the generic package page. No purge, autoremove, arbitrary APT flags, URL, path, shell command or caller-selected executable is accepted.
- Mutating package operations run as a transient systemd unit, not as a child tied to the Web request. The helper maintains one global package-task lock, bounded persistent task state/logs, rechecks the plan before execution and redacts common repository credentials in log output.
- The API exposes only typed plan/action/status routes for package tasks. Desktop-app launch, desktop-environment lifecycle, Xorg/Wayland switching, mirror selection and general service control remain unavailable pending separate session-aware and recovery-safe designs. No general sudo permission is granted.
