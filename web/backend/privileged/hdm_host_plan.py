#!/usr/bin/python3 -I
"""HDM host boot plan. Only fixed paths and installed managers. No live restart."""
import json
import configparser
import io
import os
import stat
import pwd
import grp
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path("/var/lib/hdm-desktop-control")
BACKUP = ROOT/"boot-backup.json"
FILES = {
    "gdm": Path("/etc/gdm3/custom.conf") if Path("/etc/gdm3/custom.conf").exists() else Path("/etc/gdm3/daemon.conf"),
    "account": Path("/var/lib/AccountsService/users/hdm-seat"),
    "sddm": Path("/etc/sddm.conf.d/90-hdm.conf"),
    "auto": Path("/etc/lightdm/lightdm.conf.d/90-hdm-autologin.conf"),
    "target": Path("/etc/systemd/system/default.target"),
    "manager": Path("/etc/X11/default-display-manager"),
    "unit": Path("/etc/systemd/system/display-manager.service"),
    "dummy": Path("/etc/X11/xorg.conf.d/20-hdm-dummy.conf"),
    "vkms": Path("/etc/modules-load.d/hdm-vkms.conf"),
}
MANAGERS={"gdm3":("gdm3","gdm"),"lightdm":("lightdm",),"sddm":("sddm",)}
DUMMY=Path("/usr/local/lib/hdm-web/hdm-dummy.conf")


def require(test, reason):
    if not test:
        raise ValueError(reason)


def snapshot(key):
    path=FILES[key]
    for parent in path.parents:
        if parent.exists():
            st=parent.lstat()
            require(stat.S_ISDIR(st.st_mode) and not st.st_uid and not st.st_mode & 0o022,"ownership")
    try:
        st=path.lstat()
    except FileNotFoundError:
        return None
    require(not st.st_uid,"ownership")
    if key in ("unit","target"):
        require(stat.S_ISLNK(st.st_mode),"manager")
        require(path.name in ("display-manager.service","default.target"),"manager")
        return os.readlink(path)
    require(stat.S_ISREG(st.st_mode) and st.st_size<65536 and not st.st_mode & 0o022,"ownership")
    text=path.read_text()
    if key=="auto":
        require(text.startswith("# Managed by HDM\n"),"custom")
    if key=="dummy":
        require("Managed by HDM" in text,"custom")
    if key=="vkms":
        require(text.strip()=="vkms","custom")
    return text


def replace(path, value, link=False, private=False):
    if value is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o755)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        stage=Path(tmp)/"new"
        if link:
            stage.symlink_to(value)
        else:
            stage.write_text(value)
            stage.chmod(0o600 if private else 0o644)
        stage.replace(path)


def dedicated_user():
    marker=ROOT/"seat-uid"
    name="hdm-seat"
    try:
        account=pwd.getpwnam(name)
    except KeyError:
        require(not marker.exists() and not os.path.lexists("/home/hdm-seat"),"account")
        subprocess.run(["/usr/sbin/useradd","-m","-U","-d","/home/hdm-seat","-s","/bin/bash",
                        "-c","HDM dedicated desktop",name],check=True,timeout=8)
        account=pwd.getpwnam(name)
        replace(marker,str(account.pw_uid),private=True)
    require(marker.is_file() and str(account.pw_uid)==marker.read_text() and
            1000<=account.pw_uid<65534 and account.pw_dir=="/home/hdm-seat" and
            grp.getgrgid(account.pw_gid).gr_name==name and
            set(os.getgrouplist(name,account.pw_gid))=={account.pw_gid},"account")
    policy=subprocess.run(["/usr/bin/sudo","-n","-l","-U",name],capture_output=True,text=True,
                          env={"LC_ALL":"C","PATH":"/usr/bin:/bin"},timeout=4)
    require(policy.returncode==1 and "not allowed to run sudo" in policy.stdout+policy.stderr,"account")


def session_name(desktop):
    sessions={"xfce":("xfce",),"mate":("mate",),"gnome":("gnome-xorg","gnome","ubuntu-xorg"),
              "kde":("plasmax11","plasma")}
    session=next((s for s in sessions[desktop] if (Path("/usr/share/xsessions")/(s+".desktop")).is_file()),None)
    require(session,"desktop")
    return session


def auto_config(desktop):
    session=session_name(desktop)
    require(Path("/etc/pam.d/lightdm-autologin").is_file(),"pam")
    for path in [Path("/etc/lightdm/lightdm.conf"),*Path("/etc/lightdm/lightdm.conf.d").glob("*.conf")]:
        if path.exists() and path!=FILES["auto"]:
            require(not any(line.strip().startswith(("autologin-user","autologin-session"))
                            for line in path.read_text().splitlines()),"custom")
    return ("# Managed by HDM\n[Seat:seat0]\nautologin-user=hdm-seat\nautologin-user-timeout=0\n"
            f"autologin-session={session}\nuser-session={session}\n")


def ini(text, section, values):
    parser=configparser.ConfigParser(interpolation=None,strict=True)
    parser.optionxform=str
    try:
        parser.read_string(text)
    except configparser.Error as exc:
        raise ValueError("custom") from exc
    if not parser.has_section(section):
        parser.add_section(section)
    if section=="daemon" and "AutomaticLogin" in values:
        require(parser.get(section,"AutomaticLogin",fallback="").strip() in ("","hdm-seat"),"custom")
    parser[section].update(values)
    buf=io.StringIO()
    parser.write(buf,space_around_delimiters=False)
    return buf.getvalue()


def plan(profile):
    manager=profile["manager"]
    output=profile["output"]
    changes={}
    unattended=manager.endswith("-auto")
    manager=manager.removesuffix("-auto")
    session=session_name(profile["desktop"])
    if manager in MANAGERS:
        changes["target"]=str(Path("/lib/systemd/system/graphical.target").resolve(strict=True))
    if manager=="gdm3":
        original=snapshot("gdm")
        require(original is not None,"manager")
        settings={"WaylandEnable":"false"}
        if unattended:
            settings.update(AutomaticLoginEnable="true",AutomaticLogin="hdm-seat",TimedLoginEnable="false")
            changes["account"]=ini(snapshot("account") or "","User",{"XSession":session,"Session":session})
        changes["gdm"]=ini(original,"daemon",settings)
    if unattended:
        require(profile["protocol"]=="xorg" and profile["access"] in ("web","web-rustdesk","rustdesk"),"profile")
        if manager=="lightdm":
            require(not os.path.lexists(FILES["auto"]),"custom")
            changes["auto"]=auto_config(profile["desktop"])
        if manager=="sddm":
            require(not os.path.lexists(FILES["sddm"]),"custom")
            for file in [Path("/etc/sddm.conf"),*Path("/etc/sddm.conf.d").glob("*.conf")]:
                if file.is_file():
                    require("[Autologin]" not in file.read_text(),"custom")
            changes["sddm"]=f"[Autologin]\nUser=hdm-seat\nSession={session}.desktop\nRelogin=false\n"
    if manager=="none":
        changes["unit"]="/dev/null"
        changes["manager"]=None
    elif manager!="keep":
        names=MANAGERS[manager]
        executable=next((Path("/usr/sbin")/n for n in names if (Path("/usr/sbin")/n).is_file()),None)
        executable=executable or next((Path("/usr/bin")/n for n in names if (Path("/usr/bin")/n).is_file()),None)
        unit=next((Path("/lib/systemd/system")/(n+".service") for n in names
                   if (Path("/lib/systemd/system")/(n+".service")).is_file()),None)
        require(executable and unit and os.access(executable,os.X_OK),"manager")
        changes.update(manager=str(executable)+"\n",unit=str(unit.resolve(strict=True)))
    if output!="keep":
        require(output in ("dummy","physical","vkms"),"output")
        if output=="dummy":
            require(Path("/usr/lib/xorg/modules/drivers/dummy_drv.so").is_file(),"dummy")
        if output=="vkms" and not Path("/sys/module/vkms").is_dir():
            require(subprocess.run(["/usr/sbin/modinfo","vkms"],capture_output=True,timeout=5).returncode==0,"vkms")
        if output=="physical":
            require(any(path.read_text().strip()=="connected" and "Virtual" not in path.parent.name
                        for path in Path("/sys/class/drm").glob("card*-*/status")),"physical")
        changes["dummy"]=DUMMY.read_text() if output=="dummy" else None
        changes["vkms"]="vkms\n" if output=="vkms" else None
    return changes


def apply(operation,profile):
    require(profile.get("mode")=="system","profile")
    if operation=="restore":
        record=json.loads(BACKUP.read_text())
        before=record["after"]
        after=record["before"]
        # AccountsService adds its own keys on login. Restore only the two
        # session keys we set, retaining any later unrelated preferences.
        if "account" in before and snapshot("account")!=before["account"]:
            live=snapshot("account")
            if live is not None:
                old,expected,current=[configparser.ConfigParser(interpolation=None) for _ in range(3)]
                for parser,content in ((old,after["account"]),(expected,before["account"]),(current,live)):
                    parser.optionxform=str
                    parser.read_string(content or "")
                for key in ("Session","XSession"):
                    value=current.get("User",key,fallback=None)
                    require(value in (None,expected.get("User",key)),"drift")
                    if old.has_option("User",key):
                        if not current.has_section("User"):
                            current.add_section("User")
                        current.set("User",key,old.get("User",key))
                    elif current.has_section("User"):
                        current.remove_option("User",key)
                buf=io.StringIO()
                current.write(buf,space_around_delimiters=False)
                after["account"]=buf.getvalue()
            before["account"]=live
        require(all(snapshot(k)==v for k,v in before.items()),"drift")
    else:
        require(operation=="prepare" and not BACKUP.exists(),"backup")
        after=plan(profile)
        before={k:snapshot(k) for k in after}
        if after==before:
            return
        if profile["manager"].endswith("-auto"):
            dedicated_user()
        replace(BACKUP,json.dumps({"before":before,"after":after}),private=True)
    try:
        for key,value in after.items():
            replace(FILES[key],value,key in ("unit","target"),private=key=="account")
        subprocess.run(["/usr/bin/systemctl","daemon-reload"],timeout=12,check=True)
    except Exception:
        for key,value in before.items():
            replace(FILES[key],value,key in ("unit","target"),private=key=="account")
        if operation=="prepare":
            BACKUP.unlink()
        raise
    if operation=="restore":
        BACKUP.unlink()


if __name__=="__main__":
    require(os.geteuid()==0 and len(sys.argv)==2,"usage")
    try:
        apply(sys.argv[1],json.loads((ROOT/"profile.json").read_text()))
    except ValueError as exc:
        print(str(exc))
        sys.exit(1)
