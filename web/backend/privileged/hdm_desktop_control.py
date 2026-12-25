"""Fixed, explicitly selected desktop profiles. No commands from web input."""
import fcntl
import importlib.util
import json
import subprocess
import time
from pathlib import Path

CONTROL = Path("/var/lib/hdm-desktop-control")
PROFILE = CONTROL / "profile.json"
UNIT = "hdm-desktop.service"
SHARE = "hdm-system-share.service"
SETUP = "hdm-desktop-setup.service"
INSTALL = "/usr/local/lib/hdm-web/install-desktop.sh"
policy_file = Path(__file__).with_name("hdm_desktop_policy.py")
if not policy_file.exists() and Path(__file__).parent.name=="privileged":
    policy_file = Path(__file__).parent.parent/"hdm_web"/policy_file.name
spec = importlib.util.spec_from_file_location("hdm_desktop_policy", policy_file)
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)


def active(unit):
    result = subprocess.run(["/usr/bin/systemctl","show","--property=ActiveState","--value",unit],
                            capture_output=True, text=True, timeout=6, check=True)
    return result.stdout.strip() in {"active", "activating", "deactivating", "reloading"}


def same_boot_config(current, selected):
    return (current.get("mode") == "system" and selected.get("access") in ("web","web-rustdesk","rustdesk")
            and all(current.get(k)==selected.get(k) for k in policy.KEYS if k!="access"))


def control(args, io, error):
    with (CONTROL/"lock").open("a") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        current = policy.upgrade(json.loads(PROFILE.read_text())) if PROFILE.exists() else {}
        private, shared, busy = active(UNIT), active(SHARE), active(SETUP)
        if args == ["status"]:
            return {**current, "running":private or shared, "busy":busy}
        if busy:
            raise error("正在准备桌面，请等待当前操作结束。",409)
        if args == ["stop"]:
            target=SHARE if current.get("mode")=="system" else UNIT
            if target==SHARE:
                desc=subprocess.run(["/usr/bin/systemctl","show",SHARE,"-p","Description","--value"],
                                    capture_output=True,text=True,timeout=5,check=True).stdout.strip()
                if desc!="HDM shared system desktop":
                    raise error("未找到 HDM 同屏服务。",409)
            else:
                unit = Path("/etc/systemd/system")/UNIT
                if not unit.is_file() or unit.is_symlink() or not unit.read_text().startswith("# HDM private desktop session\n"):
                    raise error("只能停止 HDM 托管的桌面。",409)
            subprocess.run(["/usr/bin/systemctl","stop",target],check=True,timeout=25)
            (CONTROL/"result.json").unlink(missing_ok=True)
            return current
        if private or shared:
            raise error("请先停止当前托管桌面或同屏服务。",409)
        if len(args)!=7:
            raise error("请先选择运行模式和五项桌面配置。",422)
        action=args[0]
        selected=dict(zip(policy.KEYS,args[1:]))
        problems=policy.issues(selected)
        if problems:
            raise error(" ".join(problems),422)
        if action in ("prepare","restore"):
            if selected!=current or selected["mode"]!="system" or selected["access"] in ("vnc","rdp"):
                raise error("请重新确认系统桌面配置。",409)
            job=subprocess.run(["/usr/bin/systemd-run","--quiet","--wait","--pipe","--collect",
                "--unit=hdm-host-plan.service","--","/usr/local/lib/hdm-web/hdm_host_plan.py",action],
                capture_output=True,text=True,timeout=28)
            if job.returncode:
                reason={"manager":"请先安装所选登录管理器。","desktop":"未安装所选桌面的 X11 会话。",
                        "pam":"缺少 LightDM 自动登录 PAM 配置。","account":"专用账户冲突或无法验证无 sudo 权限。",
                        "dummy":"请先安装 xserver-xorg-video-dummy。","drift":"启动文件已被其他程序修改，拒绝覆盖。","unchanged":"启动配置无需更改。",
                        "custom":"发现自定义配置，拒绝覆盖。"}.get(job.stdout.strip(),"请检查登录管理器、驱动、显示器和备份状态。")
                raise error(reason,409)
            (CONTROL/"result.json").unlink(missing_ok=True)
            return current
        if action=="select":
            if (CONTROL/"boot-backup.json").exists() and selected!=current and not same_boot_config(current,selected):
                raise error("请先在远程桌面恢复启动配置。",409)
            (CONTROL/"result.json").unlink(missing_ok=True)
            io.save(PROFILE,selected,0o644)
            return selected
        if action not in ("start","deploy") or selected["access"]=="vnc" or selected!=current:
            raise error("尚未选择或配置已变化，请重新确认。",409)
        deploy=action=="deploy"
        if deploy and (selected["mode"]!="system" or selected["access"]=="rdp" or (CONTROL/"boot-backup.json").exists()):
            raise error("只能部署尚未应用的系统桌面配置。",409)
        if not deploy and selected["manager"].endswith("-auto") and not (CONTROL/"boot-backup.json").is_file():
            raise error("请先应用启动配置，再重启主机进入专用桌面。",409)
        display="-"
        if selected["access"]=="web" and selected["mode"]=="virtual":
            display=next((f":{n}" for n in range(90,120) if not Path(f"/tmp/.X11-unix/X{n}").exists()
                          and not Path(f"/tmp/.X{n}-lock").exists()),None)
            if not display:
                raise error("没有空闲的虚拟显示编号。",409)
        io.save(CONTROL/"result.json",{"state":"starting","time":int(time.time())},0o644)
        try:
            subprocess.run(["/usr/bin/systemd-run","--quiet","--no-block","--collect","--unit="+SETUP,
                            "--property=Type=oneshot","--property=TimeoutStartSec=30min",
                            "--",INSTALL,"deploy" if deploy else selected["access"],selected["output"],selected["protocol"],
                            selected["desktop"],display],check=True,timeout=12)
        except (OSError,subprocess.SubprocessError):
            if not active(SETUP):
                io.save(CONTROL/"result.json",{"state":"failed","stage":"service"},0o644)
            raise
        return {**current,"busy":True}
