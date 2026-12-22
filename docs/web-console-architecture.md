# HDM Web Console Architecture — v0.1 foundation

## Product direction

HDM's primary interactive experience is moving toward a browser-based management console. The existing terminal CLI remains supported as a rescue and maintenance path. This is an interface evolution, not a rewrite of the Linux desktop/display/RustDesk engine.

## Boundaries

    Browser (Vue 3 + TypeScript)
            | same-origin HTTPS
            v
    FastAPI Web API (unprivileged service account)
            | fixed read-only CLI adapter (initial milestone)
            v
    Existing HDM CLI and diagnostic modules
            |
            v
    Linux host / container runtime

A later privileged agent may be introduced over a permission-restricted Unix domain socket. It must expose named operations with validated schemas, never arbitrary shell strings, arbitrary paths, or caller-selected executables.

## Initial API contract

| Method | Path | Auth | Behavior |
|---|---|---|---|
| GET | /api/v1/health | No | Minimal process health only |
| GET | /api/v1/system/overview | Bearer | Existing sanitized HDM status JSON |
| GET | /api/v1/system/diagnosis | Bearer | Existing actionable diagnosis JSON |
| GET | /api/v1/system/desktop-chain | Bearer | Existing seven-stage chain JSON |
| GET | /api/v1/system/resources | Bearer | Fast live CPU, memory, disk, network, uptime and process snapshot |
| GET | /api/v1/system/software | Bearer | Read-only installed Debian package and desktop application inventory |

There are deliberately no write endpoints in this milestone. The software inventory deliberately omits desktop Exec command lines; future launch actions must resolve a validated desktop ID through a constrained agent. The resources endpoint uses a dedicated bounded read-only sampler and is polled by the browser every three seconds; the slower full diagnostic snapshot is not repeatedly executed for live charts.

## Security requirements

1. API process must not run as root.
2. Initial listener binds to loopback only; reverse proxy must enforce HTTPS and an allowlisted hostname.
3. All system-information routes require a high-entropy bearer token.
4. Token file must be regular, non-symlink, owned by the service account, mode 0600 or stricter, and contain 32–256 bytes.
5. CORS is disabled; browser uses same-origin requests.
6. CLI execution uses an argument array, shell=False, fixed read-only argument allowlist, minimal environment, bounded timeout and bounded output.
7. Raw stderr, secrets, RustDesk credentials, and arbitrary command output are never returned to the browser.
8. No unrestricted sudoers entry is permitted.
9. Future write actions require task persistence, operation locks, audit records, typed parameters, risk tiers, explicit confirmation for destructive actions, and rollback integration.

## Runtime compatibility

The Web API itself must not assume systemd exists. Process supervision is a deployment concern:
- systemd service on a conventional Linux host;
- container supervisor or explicit foreground process in no-systemd containers.

The Web API must not install, start, or rewrite systemd during application startup.

## Migration strategy

- Keep sudo hdm working throughout the transition.
- Reuse existing diagnostic JSON interfaces.
- Extract business logic from terminal prompts incrementally before exposing write operations.
- Do not map numeric menu IDs directly to HTTP endpoints.
- Validate both systemd and no-systemd runtime behavior before claiming support.
