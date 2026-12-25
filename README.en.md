<div align="center">

# 🖥️ Headless Desktop Manager

**HDM · Linux headless desktop and RustDesk management**

Configure XFCE, GNOME or MATE, display outputs, graphical login sessions and remote access.

[![Version](https://img.shields.io/badge/Version-v5.6.13-2473d1?style=for-the-badge)](https://github.com/nljie1103/headless-desktop-manager/releases)
[![License](https://img.shields.io/badge/License-MIT-378a64?style=for-the-badge)](LICENSE)

[简体中文](README.md) · **English** · [Releases](https://github.com/nljie1103/headless-desktop-manager/releases)

</div>

---

## 🚀 Quick start

Run on Ubuntu:

```bash
curl -fsSLo hdm-install.sh https://raw.githubusercontent.com/nljie1103/headless-desktop-manager/main/install.sh && sudo bash hdm-install.sh
```

The installer opens a minimal management menu. After installation, run:

```bash
sudo hdm
```

The terminal menu contains only Install HDM, Update HDM, Console configuration and Uninstall HDM. Uninstall offers scope choices: remove HDM only, also delete /etc/hdm, also remove GNOME/XFCE/MATE, GDM3/LightDM, Xvfb and Xorg Dummy packages, or both. Desktop cleanup is APT-simulated and refuses unexpected removals; Xorg, RustDesk and user files are preserved. Complex desktop and system administration is moving to the Web Console. The installer deploys **HDM itself**, not an entire desktop without asking. `main` is mutable; review the script or use a [pinned Release](https://github.com/nljie1103/headless-desktop-manager/releases). Keep SSH/provider-console access when configuring a remote host.

## ✨ Features

| Area | Capabilities |
|---|---|
| **Desktop environments** | Detect GNOME, KDE Plasma, XFCE, MATE and available Xorg / Wayland session entries |
| **Display and sessions** | Inspect display outputs, display manager and active graphical sessions |
| **Remote desktop** | Browser desktop, resolution, scaling, fullscreen and bandwidth controls |
| **RustDesk** | Client/server management, connection settings and permission diagnostics |
| **System maintenance** | Software inventory, resource monitoring, diagnostics, logs and secure online updates |

The seven-node desktop dependency chain remains available through explicit diagnostic commands. A green local prerequisite does not mean remote capture or reboot recovery has been externally verified.

## 🔐 RustDesk permissions

The existing RustDesk permission engine supports Full Access, View Only, custom presets, and individual input, clipboard, file transfer, audio, TCP tunnel, remote restart and recording permissions. Its detailed controls are no longer exposed in the default terminal menu.

Configuration writes are snapshotted, verified for both root and the logged-in user, and rolled back on errors. Changing permissions on an active service may disconnect RustDesk briefly and requires one safety confirmation. A greyed-out RustDesk GUI can instead be caused by a missing XFCE Polkit authentication agent, missing Unlock authorization, or higher-priority server policies. See [RustDesk security settings](https://rustdesk.com/docs/en/self-host/client-configuration/advanced-settings/).

## 🧭 Compatibility and limitations

| Host | Recommended stack | Verification |
|---|---|---|
| Ubuntu 26.04 ARM64 | **XFCE + X11 + LightDM + RustDesk** | Real-world greeter and XFCE user session reached remotely; reboot and lock screen still require separate testing |
| Ubuntu 26.04 x86_64 | XFCE/X11 or GNOME/Wayland | Depends on graphics output and session support |
| Ubuntu 24.04 x86_64 / ARM64 | XFCE, MATE or GNOME | Code/package verification does not certify every remote host |

**DRM/KMS** is a kernel display interface, not an alternative to X11 or Wayland. Xorg commonly provides X11; the display manager provides the login greeter. Do not install Dummy, Xvfb and VKMS without checking the actual display chain first.

Ubuntu 26 GNOME is Wayland-only. Do not force `WaylandEnable=false` to resurrect a removed GNOME Xorg session. For a traditional RustDesk login screen, XFCE + X11 / LightDM is a practical route, but verify login, keyboard/mouse, **Lock screen**, and cold reboot separately. See [Ubuntu 26 ARM64 notes](docs/ubuntu26-arm64.md) and [testing/limitations](docs/testing-and-limitations.md).

## ⌨️ Commands

| Command | Purpose |
|---|---|
| `sudo hdm` | Minimal management menu |
| `hdm --chain` | Seven-node dependency chain |
| `hdm --readiness` | Required packages and service readiness |
| `hdm --doctor` | Read-only checks |
| `hdm --rustdesk-permissions` | Read-only GUI authorization diagnostic |
| `sudo hdm --export-diagnostics` | Export redacted diagnostics |

## 🗂️ Project structure and data storage

```text
hdm.sh       Minimal management menu and CLI entry point
install.sh   Installer
ui/          Menu definitions and action dispatch
modules/     Display, desktops, RustDesk, sessions, diagnostics
scripts/     Configuration validation and menu generator
config/      Compatibility and version metadata
tests/       Regression suite
docs/        Guides
```

HDM versions live under `/opt/hdm/`, HDM configuration under `/etc/hdm/`, snapshots in `/var/lib/hdm/`, and operational logs in `/var/log/hdm/`.

[Installation](docs/installation.md) · [Menu guide](docs/menu-guide.md) · [Issues](https://github.com/nljie1103/headless-desktop-manager/issues) · [MIT License](LICENSE)

Experimental non-systemd X11 sessions: see [container mode](docs/container-mode.md). External RustDesk control and restart persistence are not verified.

## RustDesk Server OSS

The existing RustDesk Server OSS module deploys the official Docker-based OSS ID/relay server independently of the desktop and client, with optional detected IPv4, independent ID/relay ports (defaults 21116/21117), automatic Docker setup on supported systems and immediate client connection details. See [server setup](docs/rustdesk-server.md).

## Web Console

On supported Debian/Ubuntu systemd hosts, HDM installation provisions a dedicated hdm-web service. Non-systemd containers retain the CLI/manual development mode. The Web Console provides username/password login, system status, diagnosis, software inventory, live resources, desktop-environment detection and browser remote desktop. After the installation progress bar, the first-run wizard configures public/LAN access, port (default 8765), advertised address, a random URL path, username and password. Terminal option 3 can change these later. Direct public HTTP and HTTPS reverse proxies are both supported; public HTTP does not provide TLS encryption. Arbitrary shell execution and general desktop/package mutations are not exposed.
See the [Web Console architecture](docs/web-console-architecture.md).

## Desktop modes

Choose a virtual desktop or share one unlocked local X11 session with RustDesk. Sharing requires one active monitor, a matching RustDesk server and approval on the original screen. Boot changes require separate confirmation. Existing VNC and xrdp services require prior configuration.

## Unattended LightDM

Install LightDM, the X11 desktop and display driver, and configure RustDesk for startup and remote input. Select unattended LightDM in system mode, confirm separately and reboot. Local console access grants access to the dedicated hdm-seat desktop. Only its verified single X11 session skips local approval. Stop sharing, restore boot settings and reboot to disable. The account and files remain.
