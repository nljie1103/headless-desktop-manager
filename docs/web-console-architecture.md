# HDM Web Console Architecture — v0.1 foundation

## Product direction

HDM's primary interactive experience is moving toward a browser-based management console. The existing terminal CLI remains supported as a rescue and maintenance path. This is an interface evolution, not a rewrite of the Linux desktop/display/RustDesk engine.

## Boundaries

    Browser (Vue 3 + TypeScript)
            | same-origin HTTPS
            v
    FastAPI Web API (unprivileged service account)
        | fixed read-only CLI adapter       | ticket-gated WebSocket bridge
        v                                   v
    Existing HDM diagnostics             127.0.0.1 VNC TCP listener
        |                                   |
        +-------------------- Linux desktop -+

A later privileged agent may be introduced over a permission-restricted Unix domain socket. It must expose named operations with validated schemas, never arbitrary shell strings, arbitrary paths, or caller-selected executables.

## Initial API contract

| Method | Path | Auth | Behavior |
|---|---|---|---|
| GET | /api/v1/health | No | Minimal process health only |
| POST | /api/v1/auth/login | No | Verify username/password and set HttpOnly session cookie |
| GET | /api/v1/auth/session | Session cookie | Restore current browser session after reload |
| POST | /api/v1/auth/logout | Session cookie | Revoke session and clear cookie |
| GET | /api/v1/system/overview | Session cookie / legacy Bearer | Existing sanitized HDM status JSON |
| GET | /api/v1/system/diagnosis | Session cookie / legacy Bearer | Existing actionable diagnosis JSON |
| GET | /api/v1/system/desktop-chain | Session cookie / legacy Bearer | Existing seven-stage chain JSON |
| GET | /api/v1/system/resources | Session cookie / legacy Bearer | Fast live CPU, memory, disk, network, uptime and process snapshot |
| GET | /api/v1/system/software | Session cookie / legacy Bearer | Read-only installed Debian package and desktop application inventory |
| GET | /api/v1/system/desktop-environments | Session cookie / legacy Bearer | Installed desktop package and Xorg/Wayland session inventory |
| GET | /api/v1/desktop/status | Session cookie / legacy Bearer | noVNC asset and loopback VNC availability |
| POST | /api/v1/desktop/session | Session cookie / legacy Bearer | Issue a 30-second, single-use desktop WebSocket ticket |
| WS | /api/v1/desktop/ws | Same-origin + single-use subprotocol ticket | Binary VNC-to-WebSocket bridge; one interactive connection at a time |

System-management writes remain narrowly scoped. The online updater is the only privileged maintenance operation: authenticated typed API routes call a root-owned helper through exact sudoers command entries. The helper accepts only fixed status, versions, install-release, and rollback-previous operations; it accepts no caller-selected shell, path, tag, URL, or environment. It reuses the existing release SHA256/archive verification and atomic version-switch logic. The desktop WebSocket remains the only interactive input channel. The software inventory deliberately omits desktop Exec command lines; future launch actions must resolve a validated desktop ID through a constrained agent. The resources endpoint uses a dedicated bounded read-only sampler and is polled by the browser every three seconds; the slower full diagnostic snapshot is not repeatedly executed for live charts.

## Security requirements

1. API process must not run as root.
2. Initial listener binds to loopback only; reverse proxy must enforce HTTPS and an allowlisted hostname.
3. Production login verifies a username and scrypt password hash stored in a root-owned, hdm-web-group-readable file (0640); the API account cannot modify its own login credentials. Plaintext passwords are never written to disk.
4. Successful login receives a 12-hour HttpOnly, SameSite=Strict, Secure cookie. Sessions are in memory and are invalidated by logout or service restart.
5. Login attempts are rate-limited; cookie-authenticated state-changing requests require a matching same-origin Origin. CORS is disabled.
6. The legacy Bearer-token path remains available for development and controlled compatibility. Its token file must be regular, non-symlink, owned by the service account, mode 0600 or stricter, and contain 32–256 bytes.
7. CLI execution uses an argument array, shell=False, fixed read-only argument allowlist, minimal environment, bounded timeout and bounded output.
8. Raw stderr, secrets, RustDesk credentials, and arbitrary command output are never returned to the browser.
9. No unrestricted sudoers entry is permitted.
10. The updater requires a single-operation lock, bounded persistent logs, fixed operation names, typed confirmation, exact sudoers rules, safe release-path validation, and a rollback-to-previous-version action. Future write actions require the same controls plus task persistence and risk tiers.

## Browser desktop security and runtime

- noVNC is served from the operating-system package at /usr/share/novnc on the same origin; the browser never connects directly to a VNC port.
- The VNC target is restricted to a literal loopback IP. Public or LAN VNC targets are rejected at configuration load.
- An authenticated POST issues a random, in-memory ticket valid for 30 seconds and one WebSocket upgrade only. The ticket is sent as an unselected WebSocket subprotocol, never as a URL query parameter.
- The WebSocket endpoint validates the browser Origin and requires the binary RFB subprotocol plus the one-time ticket. It bridges binary frames to the fixed loopback TCP target; it does not accept host, port, or command values from the browser.
- Only one interactive desktop connection is allowed at a time. Disconnecting closes the upstream TCP socket. Ticket and connection state are process-local, so the API must run with exactly one worker until a shared ticket/lock store is introduced.
- The reverse proxy must preserve WebSocket Upgrade headers and use HTTPS/WSS externally. Do not publish the VNC TCP port or a standalone unauthenticated websockify listener.
- Install the novnc package and configure an existing TigerVNC/X11 VNC server to listen on loopback only. VNC password authentication is supported by the noVNC client; the HDM login session and VNC password remain separate credentials.
- The current milestone connects to an already-running VNC server. It does not create, reconfigure, or restart the user's graphical session automatically.
- Example reverse-proxy requirements: /api/ must proxy to the loopback API with HTTP/1.1, preserve Host, forward Upgrade and Connection headers, and use a long read timeout for desktop sessions. /novnc/ must proxy to the same API origin without changing the path. Never proxy or publish the VNC TCP port.

## Runtime compatibility

The Web API itself does not install, start, or rewrite systemd during application startup. The supported production installer targets conventional Debian/Ubuntu systemd hosts and deploys hdm-web.service under the dedicated hdm-web account, bound to loopback. Non-systemd containers remain a manual foreground/development deployment and do not receive the terminal's automatic system-service provisioning.

## Migration strategy

- Keep sudo hdm working throughout the transition.
- Reuse existing diagnostic JSON interfaces.
- Extract business logic from terminal prompts incrementally before exposing write operations.
- Do not map numeric menu IDs directly to HTTP endpoints.
- Validate both systemd and no-systemd runtime behavior before claiming support.


## Desktop environment management boundary

The Web Console separates Desktop Environments from Remote Desktop. The former is a system inventory surface; the latter is the noVNC interactive display surface. The authenticated read-only endpoint /api/v1/system/desktop-environments reports installed package evidence for GNOME, KDE Plasma, XFCE and MATE, plus discovered Xorg and Wayland session-entry files.

An installed package or session file is not proof of an active graphical login. The first inventory milestone therefore reports active_session as null and explicitly documents that limitation. Install, switch and uninstall remain disabled until operations are implemented through fixed privileged actions with compatibility preflight, task persistence, bounded logs, confirmation and rollback. Xorg/Wayland session switching must be validated against the actual display manager, installed session files, GPU/display stack and remote-access path; it must not be represented as a simple desktop-package toggle.


## Production console configuration

The main HDM installer deploys the Web Console service and prints a randomly generated initial admin password once. The terminal's option 3 updates the service port and single login account. The listener is fixed to 127.0.0.1; public access must use an HTTPS reverse proxy or HTTPS-capable ingress, with the original Host, X-Forwarded-Proto, and WebSocket Upgrade headers preserved. The default production environment enables Secure cookies. Configuration writes are atomic, the service is restarted, /api/v1/health is checked, and previous auth/environment files are restored if the restart or health check fails.
