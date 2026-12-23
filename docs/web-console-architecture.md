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
| GET | /api/v1/system/software | Session cookie / legacy Bearer | Installed Debian package and desktop application inventory |
| POST | /api/v1/software/plan | Session cookie / legacy Bearer | Preview one validated APT install/remove operation and return a plan fingerprint; no mutation |
| POST | /api/v1/software/action | Session cookie / legacy Bearer + explicit confirmation | Start a fixed install/remove task in a transient systemd unit |
| GET | /api/v1/software/task | Session cookie / legacy Bearer | Read persistent package-task status and bounded/redacted log tail |
| GET | /api/v1/system/desktop-environments | Session cookie / legacy Bearer | Installed desktop package and Xorg/Wayland session inventory |
| GET | /api/v1/desktop/status | Session cookie / legacy Bearer | noVNC asset and loopback VNC availability |
| POST | /api/v1/desktop/session | Session cookie / legacy Bearer | Issue a 30-second, single-use desktop WebSocket ticket |
| WS | /api/v1/desktop/ws | Same-origin + single-use subprotocol ticket | Binary VNC-to-WebSocket bridge; one interactive connection at a time |

System-management writes remain narrowly scoped. The online updater and software manager use separate root-owned helpers through exact sudoers command entries. The updater accepts only status, versions, install-release, and rollback-previous operations; it accepts no caller-selected shell, path, tag, URL, or environment and reuses the existing release SHA256/archive verification and atomic version-switch logic. The software helper accepts only status, plan-install, plan-remove, start-install and start-remove plus one strictly validated Debian package name. It never accepts an APT option, repository URL, filesystem path, executable or shell string. The apt-get --print-uris preview must show no package removals for installation and only the explicitly selected package for removal; protected OS, SSH/network, desktop-session or remote-access components are rejected. The plan fingerprint is compared on confirmation and the worker re-simulates and compares again immediately before mutation. It never uses purge or autoremove. A single global lock serializes package tasks; transient systemd units keep work independent from the Web API process. Task state/logs are persisted with bounded size and repository credential redaction. The software inventory deliberately omits desktop Exec command lines; future launch actions must resolve a validated desktop ID through a constrained session-aware agent. The desktop WebSocket remains the only interactive input channel. The resources endpoint uses a dedicated bounded read-only sampler and is polled by the browser every three seconds; the slower full diagnostic snapshot is not repeatedly executed for live charts.

## Security requirements

1. API process must not run as root.
2. Listener binds to 0.0.0.0 only when the user explicitly selects public access; LAN-only mode binds to a private IPv4 address or loopback. The random access-path segment protects the UI, API, assets and WebSocket routes from root-path discovery.
3. Production login verifies a username and scrypt password hash stored in a root-owned, hdm-web-group-readable file (0640); the API account cannot modify its own login credentials. Plaintext passwords are never written to disk.
4. Successful login receives a 12-hour HttpOnly, SameSite=Strict cookie. The Secure attribute is set only for HTTPS requests. Sessions are in memory and are invalidated by logout or service restart. Public HTTP is supported but provides no TLS confidentiality or integrity.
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
- The reverse proxy must preserve WebSocket Upgrade headers. HTTPS/WSS is recommended when using a reverse proxy; direct HTTP is also supported but is unencrypted. Do not publish the VNC TCP port or a standalone unauthenticated websockify listener.
- Install the novnc package and configure an existing TigerVNC/X11 VNC server to listen on loopback only. VNC password authentication is supported by the noVNC client; the HDM login session and VNC password remain separate credentials.
- The current milestone connects to an already-running VNC server. It does not create, reconfigure, or restart the user's graphical session automatically.
- Example reverse-proxy requirements: /api/ must proxy to the loopback API with HTTP/1.1, preserve Host, forward Upgrade and Connection headers, and use a long read timeout for desktop sessions. /novnc/ must proxy to the same API origin without changing the path. Never proxy or publish the VNC TCP port.

## Runtime compatibility

The Web API itself does not install, start, or rewrite systemd during application startup. The supported production installer targets conventional Debian/Ubuntu systemd hosts and deploys hdm-web.service under the dedicated hdm-web account, bound to 0.0.0.0 for public mode or a private LAN IPv4/loopback for LAN-only mode. Non-systemd containers remain a manual foreground/development deployment and do not receive the terminal's automatic system-service provisioning.

## Migration strategy

- Keep sudo hdm working throughout the transition.
- Reuse existing diagnostic JSON interfaces.
- Extract business logic from terminal prompts incrementally before exposing write operations.
- Do not map numeric menu IDs directly to HTTP endpoints.
- Validate both systemd and no-systemd runtime behavior before claiming support.


## Desktop environment management boundary

The Web Console separates Desktop Environments from Remote Desktop. The former is a system inventory surface; the latter is the noVNC interactive display surface. The authenticated read-only endpoint /api/v1/system/desktop-environments reports installed package evidence for GNOME, KDE Plasma, XFCE and MATE, plus discovered Xorg and Wayland session-entry files.

An installed package or session file is not proof of an active graphical login. The first inventory milestone therefore reports active_session as null and explicitly documents that limitation. The generic software manager can install or remove ordinary packages, but desktop-environment install/uninstall and Xorg/Wayland session switching remain unavailable. Those operations must use curated package sets, display-manager-specific preflight, task persistence, bounded logs, confirmation and a recovery path. Xorg/Wayland switching must be validated against the actual display manager, installed session files, GPU/display stack and remote-access path; it must not be represented as a simple desktop-package toggle. Generic package removal explicitly protects display managers, Xorg, desktop session packages and RustDesk/VNC components.


## Production console configuration

The main HDM installer deploys the Web Console service, then runs an interactive first-run wizard after the single progress bar. The wizard selects public IPv4 binding (0.0.0.0) or a private LAN address, port (default 8765), optional advertised IPv4/domain, a random URL path, username and password. Every incomplete first-run uses generated random username/password defaults regardless of stale setup metadata; blank values use those defaults. Any non-empty password is accepted without a minimum or maximum length restriction; terminal input remains visible and the final URL and credentials are printed. The random path prefixes the UI, API, static assets and WebSocket endpoints. HTTP and HTTPS are both supported: session cookies receive Secure only when the actual request scheme is HTTPS. Public HTTP is intentionally unencrypted and must be treated as a lower-security transport. Running hdm always displays the four-item management menu first; choosing 1. 安装 HDM resumes an interrupted first-run wizard from the installed local release without downloading HDM again. Any incomplete first-run state uses newly generated random username/password defaults even if retained configuration has a legacy FRESH=0 marker. Terminal option 3 can update the same settings. HTTPS reverse proxies remain supported when they preserve the configured path, original Host, X-Forwarded-Proto, and WebSocket Upgrade headers. Configuration writes are atomic, the service is restarted, the path-prefixed health endpoint is checked, and previous auth/environment files are restored if restart or health validation fails.


## Uninstall behavior

HDM uninstall removes the active command link, versioned release tree, managed Web Console service and updater permissions, the Web Python virtual environment, and the dedicated hdm-web account. The operator chooses whether to delete /etc/hdm and whether to remove installed GNOME/XFCE/MATE plus GDM3/LightDM, Xvfb and Xorg Dummy packages. Desktop cleanup uses an APT remove simulation and refuses any plan that includes packages outside the explicit desktop allowlist or protected base-system, SSH, networking, Xorg or RustDesk packages. It does not run purge or autoremove. The HDM recovery timer is disabled and removed; verified HDM-owned Dummy/VKMS/LightDM/Xvfb configuration is cleaned only when the operator selects config or desktop cleanup, while shared GDM configuration is preserved. User home directories, /var/lib/hdm, /var/lib/hdm-web, caches and logs remain. The destructive phase is run behind a single animated terminal progress bar; detailed command output is kept in a temporary log and shown only if the operation fails.
