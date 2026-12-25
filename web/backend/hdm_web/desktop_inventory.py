from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

ENVIRONMENTS = {
    "GNOME": ("gnome-shell", "gnome-session", "ubuntu-desktop"),
    "KDE Plasma": ("plasma-desktop", "plasma-workspace", "kde-plasma-desktop"),
    "XFCE": ("xfce4-session", "xfce4-panel", "xfce4"),
    "MATE": ("mate-session-manager", "mate-session", "mate-panel", "mate-desktop-environment", "mate-desktop-environment-core"),
    "Cinnamon": ("cinnamon-session", "cinnamon-core", "cinnamon-desktop-environment"),
    "LXQt": ("lxqt-session", "lxqt", "lxqt-core"),
    "Budgie": ("budgie-desktop", "ubuntu-budgie-desktop"),
}
SESSION_DIRS = {
    "Xorg": Path("/usr/share/xsessions"),
    "Wayland": Path("/usr/share/wayland-sessions"),
}
SAFE_SESSION_ID = re.compile(r"[A-Za-z0-9_.-]{1,64}\Z")


class DesktopInventoryError(RuntimeError):
    pass


def _run_fixed(argv: list[str], timeout: int = 5) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
        env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C", "LC_ALL": "C"},
        shell=False,
    )


def _installed_packages() -> set[str]:
    try:
        result = _run_fixed([
            "/usr/bin/dpkg-query", "-W",
            "-f=${binary:Package}\t${db:Status-Abbrev}\n",
        ], timeout=8)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DesktopInventoryError("无法读取 dpkg 软件包数据库。") from exc
    if result.returncode not in (0, 1):
        raise DesktopInventoryError("dpkg-query 检测失败。")
    return {
        line.split("\t", 1)[0].split(":", 1)[0]
        for line in result.stdout.splitlines()
        if "\t" in line and line.split("\t", 1)[1].startswith("ii ")
    }


def _sessions(directory: Path, protocol: str) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    try:
        paths = sorted(directory.glob("*.desktop")) if directory.is_dir() else []
        for path in paths[:100]:
            try:
                if not path.is_file() or path.is_symlink() or path.stat().st_size > 65536:
                    continue
                name = path.stem.replace("-", " ").replace("_", " ")
                for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                    if line.startswith("Name="):
                        name = line[5:].strip()[:120] or name
                        break
                items.append({"id": path.stem, "name": name, "protocol": protocol})
            except OSError:
                continue
    except OSError:
        return []
    return items


def _properties(output: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in output.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            if re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", key):
                values[key] = value[:256]
    return values


def _active_graphical_sessions() -> dict[str, Any]:
    try:
        listed = _run_fixed(["/usr/bin/loginctl", "list-sessions", "--no-legend", "--no-pager"], timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return {"available": False, "items": [], "reason": "无法读取 logind 会话清单。"}
    if listed.returncode != 0:
        return {"available": False, "items": [], "reason": "当前系统未提供可读取的 logind 会话清单。"}

    graphical: list[dict[str, str]] = []
    session_ids = []
    for line in listed.stdout.splitlines()[:64]:
        fields = line.split()
        if fields and SAFE_SESSION_ID.fullmatch(fields[0]):
            session_ids.append(fields[0])

    for session_id in session_ids:
        try:
            result = _run_fixed([
                "/usr/bin/loginctl", "show-session", session_id,
                "--property=Name", "--property=Type", "--property=Class",
                "--property=State", "--property=Active", "--property=Remote",
                "--property=Display", "--property=Seat", "--property=Service", "--property=Desktop",
            ], timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if result.returncode != 0:
            continue
        props = _properties(result.stdout)
        protocol = props.get("Type", "").lower()
        if protocol not in {"x11", "wayland"} or props.get("Class") not in {"user", "user-early"}:
            continue
        graphical.append({
            "session_id": session_id,
            "user": props.get("Name", ""),
            "protocol": "Xorg" if protocol == "x11" else "Wayland",
            "state": props.get("State", "unknown"),
            "active": props.get("Active") == "yes",
            "remote": props.get("Remote") == "yes",
            "display": props.get("Display", ""),
            "seat": props.get("Seat", ""),
            "service": props.get("Service", ""),
            "desktop": props.get("Desktop", ""),
        })
    return {
        "available": True,
        "items": graphical,
        "truncated": len(listed.stdout.splitlines()) > 64,
        "reason": None,
    }


def _display_manager() -> dict[str, str]:
    try:
        result = _run_fixed([
            "/usr/bin/systemctl", "show", "display-manager.service",
            "--property=Id", "--property=LoadState", "--property=ActiveState",
            "--property=SubState", "--no-pager",
        ], timeout=4)
    except (OSError, subprocess.TimeoutExpired):
        return {"service": "unknown", "state": "unknown", "substate": "unknown"}
    if result.returncode != 0:
        return {"service": "unknown", "state": "unknown", "substate": "unknown"}
    props = _properties(result.stdout)
    service = props.get("Id", "unknown")
    if service.endswith(".service"):
        service = service[:-8]
    return {
        "service": service,
        "state": props.get("ActiveState", "unknown"),
        "substate": props.get("SubState", "unknown"),
    }


def graphics_inventory(packages, sessions, environments, drm=Path("/sys/class/drm")):
    cards=[]
    outputs=[]
    for card in sorted(drm.glob("card*")):
        try:
            if re.fullmatch(r"card\d+",card.name):
                driver=card/"device/driver"
                cards.append({"name":card.name,"driver":driver.resolve().name if driver.exists() else "unknown"})
            elif (card/"status").read_text().strip()=="connected":
                outputs.append(card.name)
        except (OSError,RuntimeError):
            continue
    vkms=Path("/sys/module/vkms").is_dir() or any(c["driver"]=="vkms" for c in cards)
    installed={e["name"].split()[0].lower():e["installed"] for e in environments}
    installed.update({m:m in packages for m in ("gdm3","lightdm","sddm","rustdesk")})
    virtual_cards={c["name"] for c in cards if c["driver"] in {"vkms","virtio_gpu","evdi","vmwgfx","qxl"}}
    installed.update(xorg="xserver-xorg-core" in packages,wayland=bool(sessions.get("Wayland")),
                     physical=any("virtual" not in x.lower() and x.split("-",1)[0] not in virtual_cards for x in outputs),vkms=vkms,
                     dummy="xserver-xorg-video-dummy" in packages or Path("/usr/lib/xorg/modules/drivers/dummy_drv.so").is_file(),
                     xvfb="xvfb" in packages,tigervnc="tigervnc-standalone-server" in packages,
                     web="tigervnc-scraping-server" in packages,rdp="xrdp" in packages)
    installed["web-rustdesk"]=installed["web"] and installed["rustdesk"]
    return {"cards":cards,"connected":outputs,"installed":installed}


def detected_values(active, manager, graphics):
    result = {}
    service=manager.get("service","")
    if manager.get("state")=="active" and service in {"lightdm","gdm","gdm3","sddm"}:
        result["manager"]="gdm3" if service=="gdm" else service
    local=[s for s in active.get("items",[]) if s.get("active") and not s.get("remote") and s.get("seat")]
    if len(local)==1:
        session=local[0]
        name=session.get("desktop","").lower()
        for key,aliases in {"gnome":("gnome","ubuntu"),"xfce":("xfce","xubuntu"),
                            "mate":("mate",),"kde":("plasma","kde")}.items():
            if any(name==a or name.startswith((a+"-",a+":")) for a in aliases):
                result["desktop"]=key
        if session.get("protocol") in ("Xorg","Wayland"):
            result["protocol"]=session["protocol"].lower()
    installed=graphics["installed"]
    if len(graphics["connected"])==1 and installed["physical"]:
        result["output"]="physical"
    elif len(graphics["connected"])==1 and installed["vkms"]:
        card=graphics["connected"][0].split("-",1)[0]
        if any(c["name"]==card and c["driver"]=="vkms" for c in graphics["cards"]):
            result["output"]="vkms"
    return result


def detect_desktop_environment() -> dict[str, Any]:
    packages = _installed_packages()
    environments = []
    for name, candidates in ENVIRONMENTS.items():
        found = sorted(set(candidates) & packages)
        environments.append({
            "name": name,
            "installed": bool(found),
            "evidence_packages": found,
            "status": "installed" if found else "not_installed",
        })
    sessions = {name: _sessions(path, name) for name, path in SESSION_DIRS.items()}
    active = _active_graphical_sessions()
    manager = _display_manager()
    graphics = graphics_inventory(packages,sessions,environments)
    return {
        "schema": 1,
        "environments": environments,
        "graphics":graphics,
        "detected":detected_values(active,manager,graphics),
        "sessions": sessions,
        "active_graphical_sessions": active,
        "display_manager": manager,
        "capabilities": {
            "install": False,
            "switch": False,
            "uninstall": False,
            "reason": "此清单只读。安装与切换由全机桌面配置负责，卸载使用软件中心。",
        },
    }
