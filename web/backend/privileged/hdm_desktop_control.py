"""Fixed, explicitly selected desktop profiles. No commands from web input."""
import fcntl
import json
import subprocess
import time
from pathlib import Path

CONTROL = Path("/var/lib/hdm-desktop-control")
PROFILE = CONTROL / "profile.json"
UNIT = "hdm-desktop.service"
SETUP = "hdm-desktop-setup.service"
INSTALL = "/usr/local/lib/hdm-web/install-desktop.sh"
PROFILES = {("xfce","xorg"), ("xfce","wayland"), ("gnome","xorg"),
            ("gnome","wayland"), ("mate","xorg"), ("external","vnc")}


def active(unit):
    result = subprocess.run(["/usr/bin/systemctl","show","--property=ActiveState","--value",unit],
                            capture_output=True, text=True, timeout=6, check=True)
    return result.stdout.strip() in {"active", "activating", "deactivating", "reloading"}


def control(args, io, error):
    with (CONTROL/"lock").open("a") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        current = json.loads(PROFILE.read_text()) if PROFILE.exists() else {}
        running = active(UNIT)
        busy = active(SETUP)
        if args == ["status"]:
            return {**current, "running":running, "busy":busy}
        if busy:
            raise error("正在准备桌面，请等待当前操作结束。",409)
        if args == ["stop"]:
            unit = Path("/etc/systemd/system")/UNIT
            if not unit.is_file() or unit.is_symlink() or not unit.read_text().startswith("# HDM private desktop session\n"):
                raise error("只能停止 HDM 托管的桌面。",409)
            subprocess.run(["/usr/bin/systemctl","stop",UNIT],check=True,timeout=25)
            (CONTROL/"result.json").unlink(missing_ok=True)
            return current
        if running:
            raise error("请先保存工作并停止当前托管桌面。",409)
        if len(args)!=3 or tuple(args[1:]) not in PROFILES:
            raise error("请选择支持的桌面环境与图形协议。",422)
        action, desktop, protocol = args
        selected = {"desktop":desktop, "protocol":protocol}
        if action=="select":
            (CONTROL/"result.json").unlink(missing_ok=True)
            io.save(PROFILE,selected,0o644)
            return selected
        if action!="start" or desktop=="external" or selected!=current:
            raise error("尚未选择或配置已变化，请重新确认。",409)
        display = next((f":{n}" for n in range(90,120) if not Path(f"/tmp/.X11-unix/X{n}").exists()
                        and not Path(f"/tmp/.X{n}-lock").exists()),None)
        if not display:
            raise error("没有空闲的虚拟显示编号。",409)
        io.save(CONTROL/"result.json",{"state":"starting","time":int(time.time())},0o644)
        try:
            subprocess.run(["/usr/bin/systemd-run","--quiet","--no-block","--collect","--unit="+SETUP,
                        "--property=Type=oneshot","--property=TimeoutStartSec=30min",
                        "--",INSTALL,protocol,desktop,display],check=True,timeout=12)
        except (OSError,subprocess.SubprocessError):
            if not active(SETUP):
                io.save(CONTROL/"result.json",{"state":"failed","stage":"service"},0o644)
            raise
        return {**current,"busy":True}
