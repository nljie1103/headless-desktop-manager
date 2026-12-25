#!/usr/bin/python3 -I
"""HDM active seat bridge. Never launch a display server or import X cookies."""
import json
import os
from pathlib import Path
import pwd
import re
import signal
import subprocess
import sys
import time

BASE = Path("/run/hdm-system-share")
ROOT = Path("/var/lib/hdm-desktop-control")
BINARY = "/usr/local/lib/hdm-web/hdm_system_session.py"
USER_UNIT = "hdm-seat-export.service"
MANAGERS = {"gdm": "gdm3", "gdm3":"gdm3", "lightdm":"lightdm", "sddm":"sddm"}
DESKTOPS = {"gnome":("gnome","ubuntu"), "xfce":("xfce","xubuntu"), "mate":("mate",),
            "kde":("kde","plasma")}


def run(*args):
    return subprocess.run(args, capture_output=True, text=True, timeout=6, check=True).stdout.strip()


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def seat(profile, check_service=True):
    sessions = []
    for row in run("/usr/bin/loginctl","list-sessions","--no-legend","--no-pager").splitlines():
        sid = row.split()[0]
        if not re.fullmatch("[a-zA-Z0-9]+",sid):
            continue
        info = run("/usr/bin/loginctl","show-session",sid,"-p","Active","-p","Class","-p","Remote",
                   "-p","Type","-p","User","-p","Display","-p","Desktop","-p","LockedHint","-p","Seat")
        data = dict(line.split("=",1) for line in info.splitlines() if "=" in line)
        if data.get("Class") in ("user","user-early") and data.get("Type") in ("x11","wayland") and data.get("Active")=="yes":
            sessions.append((sid,data))
    check(len(sessions)==1,"seat")
    sid, info = sessions[0]
    check(info.get("Remote")=="no" and info.get("Seat") and info.get("LockedHint")=="no","seat")
    check(info.get("Type")=="x11" and profile["protocol"]=="xorg","protocol")
    display=info.get("Display","")
    check(re.fullmatch(r":[0-9]+(?:\.0)?",display),"display")
    uid=int(info["User"])
    check(1000 <= uid < 65534,"seat")
    name=pwd.getpwuid(uid).pw_name
    check(re.fullmatch("[a-z_][a-z0-9_-]*",name),"seat")
    manager=profile["manager"]
    if manager.endswith("-auto"):
        check(name=="hdm-seat" and info.get("Seat")=="seat0" and
              (ROOT/"seat-uid").read_text()==str(uid),"account")
        record=json.loads((ROOT/"boot-backup.json").read_text())
        manager=manager.removesuffix("-auto")
        key={"lightdm":"auto","gdm3":"gdm","sddm":"sddm"}[manager]
        file={"auto":"/etc/lightdm/lightdm.conf.d/90-hdm-autologin.conf","sddm":"/etc/sddm.conf.d/90-hdm.conf",
              "gdm":"/etc/gdm3/custom.conf" if Path("/etc/gdm3/custom.conf").exists() else "/etc/gdm3/daemon.conf"}[key]
        check(key in record["after"] and record["after"][key]==Path(file).read_text(),"account")
    if manager!="keep":
        dm=run("/usr/bin/systemctl","show","--property=Id","--value","display-manager.service")
        dm=MANAGERS.get(dm.removesuffix(".service"),"unknown")
        if manager=="none":
            check(run("/usr/bin/systemctl","show","--property=ActiveState","--value","display-manager.service")=="inactive","manager")
        else:
            check(dm==manager and run("/usr/bin/systemctl","is-active","display-manager.service")=="active","manager")
    if check_service and profile["access"]=="web-rustdesk":
        check(run("/usr/bin/systemctl","show","--property=ActiveState","--value","rustdesk.service")=="active","rustdesk")
    return sid,name,uid,display.split(".")[0]


def check_capture(servers, display):
    expected=b"DISPLAY="+display.encode()
    check(len(servers)==1 and servers[0] in ([expected],[expected+b".0"]),"capture")


def rustdesk_display(display, allow_missing=False):
    """Check only the local user's packaged capture server, never another user's environment."""
    servers=[]
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if proc.stat().st_uid!=os.getuid() or (proc/"comm").read_text().strip()!="rustdesk":
                continue
            exe=(proc/"exe").resolve(strict=True)
            if exe not in (Path("/usr/bin/rustdesk"),Path("/usr/share/rustdesk/rustdesk"),Path("/opt/rustdesk/rustdesk")):
                continue
            if exe.stat().st_uid or exe.stat().st_mode & 0o022:
                continue
            if b"--server" not in (proc/"cmdline").read_bytes().split(b"\0"):
                continue
            values=(proc/"environ").read_bytes().split(b"\0")
            servers.append([item for item in values if item.startswith(b"DISPLAY=")])
        except FileNotFoundError:
            continue
    if not servers and allow_missing:
        return False
    check_capture(servers,display)
    return True


def check_output(output):
    lines=run("/usr/bin/xrandr","--listactivemonitors").splitlines()
    check(len(lines)==2 and lines[0].endswith(": 1"),"monitors")
    connector=lines[-1].split()[-1]
    if output=="keep":
        return
    if output=="dummy":
        check(connector.upper().startswith("DUMMY"),"output")
        return
    matches=[]
    for device in Path("/sys/class/drm").glob("card*-*"):
        label=device.name.split("-",1)[-1].replace("HDMI-A-","HDMI-")
        if label!=connector or not (device/"status").is_file() or (device/"status").read_text().strip()!="connected":
            continue
        driver=(device.parent/device.name.split("-")[0]/"device/driver").resolve(strict=True).name
        matches.append(driver)
    check(len(matches)==1,"output")
    check((output=="vkms" and matches[0]=="vkms") or
          (output=="physical" and matches[0] not in {"vkms","virtio_gpu","evdi","vmwgfx","qxl"}
           and not connector.lower().startswith("virtual")),"output")


def query_required(manager):
    if not manager.endswith("-auto"):
        return "1"
    check(pwd.getpwuid(os.getuid()).pw_name=="hdm-seat","account")
    return "0"


def export_command(display,sock,query):
    return ["/usr/bin/X0tigervnc","-display",display,"-localhost","-rfbport","-1",
                              "-rfbunixpath",str(sock),"-rfbunixmode","0660","-SecurityTypes","None",
                              "-QueryConnect",query,"-QueryConnectTimeout","30","-AlwaysShared","1","-AcceptKeyEvents","1","-AcceptPointerEvents","1"]


def export(display,desktop,output,manager,access):
    check(os.getuid()!=0 and os.getenv("DISPLAY","").split(".")[0]==display,"display")
    check(os.environ.get("XDG_SESSION_TYPE","x11")=="x11","protocol")
    names=os.environ.get("XDG_CURRENT_DESKTOP","").lower().split(":")
    check(set(names).intersection(DESKTOPS[desktop]),"environment")
    if access=="web-rustdesk":
        for _ in range(30):
            if rustdesk_display(display, allow_missing=True):
                break
            time.sleep(.2)
        else:
            raise ValueError("capture")
    check_output(output)
    sock=BASE/"user/rfb.sock"
    process=subprocess.Popen(export_command(display,sock,query_required(manager)))
    try:
        last_seen=time.monotonic()
        while process.poll() is None:
            if access=="web-rustdesk":
                # Allow a short service restart after a settings change. A
                # different or ambiguous DISPLAY always fails immediately.
                if rustdesk_display(display, allow_missing=True):
                    last_seen=time.monotonic()
                check(time.monotonic()-last_seen<10,"capture")
            check_output(output)
            time.sleep(2)
        raise ValueError("capture")
    finally:
        process.terminate()
        process.wait(timeout=5)


def supervise():
    profile=json.loads((ROOT/"profile.json").read_text())
    check(profile.get("mode")=="system" and profile["access"] in ("web","web-rustdesk"),"profile")
    identity=seat(profile)
    sid,name,uid,display=identity
    import grp
    directory=BASE/"user"
    directory.mkdir(mode=0o700)
    os.chown(directory,uid,grp.getgrnam("hdm-web").gr_gid)
    os.chmod(directory,0o2750)
    bus="--machine="+name+"@.host"
    userctl=["/usr/bin/systemctl","--user",bus]
    try:
        run("/usr/bin/systemd-run","--user",bus,"--collect","--quiet","--unit="+USER_UNIT,
            "--property=Type=exec","--",BINARY,"export",display,profile["desktop"],profile["output"],profile["manager"],profile["access"])
        for _ in range(60):
            if (directory/"rfb.sock").is_socket():
                break
            time.sleep(.2)
        else:
            raise ValueError("capture")
        last_service=time.monotonic()
        while True:
            check(seat(profile,check_service=False)==identity,"seat")
            if profile["access"]=="web-rustdesk":
                if run("/usr/bin/systemctl","show","--property=ActiveState","--value","rustdesk.service")=="active":
                    last_service=time.monotonic()
                check(time.monotonic()-last_service<10,"rustdesk")
            check(run(*userctl,"is-active",USER_UNIT)=="active","capture")
            check((directory/"rfb.sock").is_socket(),"capture")
            if not (BASE/"ready").exists():
                (BASE/"ready").write_text(json.dumps({"session":sid,"display":display,"uid":uid}))
            time.sleep(2)
    finally:
        (BASE/"ready").unlink(missing_ok=True)
        subprocess.run([*userctl,"stop",USER_UNIT],timeout=10,check=False)


if __name__=="__main__":
    signal.signal(signal.SIGTERM,lambda *_: sys.exit(0))
    if sys.argv[1:2]==["export"] and len(sys.argv)==7:
        export(*sys.argv[2:])
    elif len(sys.argv)==1 and os.getuid()==0:
        try:
            supervise()
        except Exception as exc:
            stage=str(exc) if isinstance(exc,ValueError) and re.fullmatch("[a-z]+",str(exc)) else "session"
            tmp=ROOT/"share-error.tmp"
            tmp.write_text(json.dumps({"state":"failed","stage":stage}))
            tmp.replace(ROOT/"result.json")
            raise SystemExit(1)
    else:
        raise SystemExit(2)
