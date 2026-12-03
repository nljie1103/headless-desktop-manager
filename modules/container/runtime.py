#!/usr/bin/env python3
"""Experimental no-systemd X11 session. Only supervise HDM-owned processes."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import shutil
import signal
import socket
import stat
import subprocess
import sys
import time

BASE = Path("/run/hdm-container")
CONTROL = BASE / "control"
SESSION = BASE / "session"
USER = "hdm-desktop"
COMMANDS = {
    "gnome": ["gnome-session", "--builtin", "--session=gnome"],
    "xfce": ["xfce4-session"],
    "mate": ["mate-session"],
}
stopping = False

def identity(pid):
    try:
        raw = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return None if raw[0] == "Z" else raw[19]
    except (OSError, IndexError):
        return None

def read_record(role):
    try:
        data = json.loads((CONTROL / f"{role}.json").read_text())
        pid = data["pid"]
        if type(pid) is int and pid > 1 and identity(pid) == data["start"] and os.getpgid(pid) == pid:
            return data
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None

def ready(role):
    record = read_record(role)
    if not record:
        return False
    try:
        return (CONTROL / f"{role}.ready").read_text() == record["start"]
    except OSError:
        return False

def root_dir(path, mode):
    path.mkdir(mode=mode, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
        raise RuntimeError(f"拒绝不安全目录：{path}")
    path.chmod(mode)

def account(create=False):
    try:
        user = pwd.getpwnam(USER)
    except KeyError:
        if not create:
            raise RuntimeError("尚未创建 HDM 独立桌面用户")
        subprocess.run(["useradd", "-m", "-U", "-s", "/usr/sbin/nologin", USER], check=True)
        user = pwd.getpwnam(USER)
    if user.pw_uid == 0 or user.pw_dir != f"/home/{USER}" or user.pw_shell != "/usr/sbin/nologin":
        raise RuntimeError("同名账户不是预期的 HDM 专用账户，拒绝复用")
    return user

def user_dir(path, user):
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid not in (0, user.pw_uid):
        raise RuntimeError(f"拒绝不安全目录：{path}")
    os.chown(path, user.pw_uid, user.pw_gid, follow_symlinks=False)
    path.chmod(0o700)

def user_opts(user):
    return dict(user=user.pw_uid, group=user.pw_gid, extra_groups=[], cwd=user.pw_dir)

def environment(user, display, desktop):
    system_bus = "/run/dbus/system_bus_socket"
    if not Path(system_bus).is_socket():
        system_bus = str(BASE / "system-bus")
    return {
        "PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": user.pw_dir,
        "USER": USER, "LOGNAME": USER, "LANG": "C.UTF-8",
        "DISPLAY": f":{display}", "XAUTHORITY": str(SESSION / "Xauthority"),
        "XDG_RUNTIME_DIR": str(SESSION), "XDG_SESSION_TYPE": "x11",
        "XDG_CURRENT_DESKTOP": {"gnome": "GNOME", "xfce": "XFCE", "mate": "MATE"}[desktop],
        "XDG_SESSION_DESKTOP": desktop, "GDK_BACKEND": "x11", "LIBGL_ALWAYS_SOFTWARE": "1",
        "DBUS_SYSTEM_BUS_ADDRESS": f"unix:path={system_bus}",
        "DBUS_SESSION_BUS_ADDRESS": f"unix:path={SESSION / 'bus'}",
    }

def run_user(user, env, args, **kwargs):
    return subprocess.run(args, env=env, **user_opts(user), **kwargs)

def wait_for(test, children, seconds=20):
    until = time.monotonic() + seconds
    while time.monotonic() < until and not stopping:
        if any(child.poll() is not None for child in children):
            return False
        if test():
            return True
        time.sleep(.3)
    return False

def can_connect(path):
    try:
        with socket.socket(socket.AF_UNIX) as conn:
            conn.settimeout(.3)
            conn.connect(str(path))
        return True
    except OSError:
        return False

def wm_ready(user, env):
    try:
        result = run_user(user, env, ["xprop", "-root", "_NET_SUPPORTING_WM_CHECK"],
                          capture_output=True, text=True, timeout=2)
        return result.returncode == 0 and bool(re.search(r"0x[1-9a-fA-F][0-9a-fA-F]*", result.stdout))
    except (OSError, subprocess.TimeoutExpired):
        return False

def term(*_):
    global stopping
    stopping = True

def worker(role, display, desktop, resolution, depth):
    signal.signal(signal.SIGTERM, term)
    signal.signal(signal.SIGINT, term)
    user = account()
    env = environment(user, display, desktop)
    children = []
    def child(args, as_user=True):
        p = subprocess.Popen(args, env=env, stdin=subprocess.DEVNULL,
                             **(user_opts(user) if as_user else {}))
        children.append(p)
        return p
    try:
        if role == "desktop":
            user_dir(SESSION, user)
            # Never remove another server's socket or bypass X authentication.
            if Path(f"/tmp/.X11-unix/X{display}").exists() or Path(f"/tmp/.X{display}-lock").exists():
                raise RuntimeError("DISPLAY 已被占用；拒绝覆盖现有 X11")
            if not Path("/run/dbus/system_bus_socket").is_socket():
                child(["dbus-daemon", "--system", "--nofork", "--nopidfile",
                       f"--address=unix:path={BASE / 'system-bus'}"], False)
                if not wait_for(lambda: can_connect(BASE / "system-bus"), children, 5):
                    raise RuntimeError("独立 system D-Bus 启动失败")
            run_user(user, env, ["xauth", "-f", env["XAUTHORITY"]], input=
                     f"add :{display} MIT-MAGIC-COOKIE-1 {secrets.token_hex(16)}\n",
                     text=True, check=True, timeout=5)
            child(["Xvfb", f":{display}", "-screen", "0", f"{resolution}x{depth}",
                   "-nolisten", "tcp", "-auth", env["XAUTHORITY"]])
            def x_ready():
                try:
                    return run_user(user, env, ["xdpyinfo"], stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, timeout=2).returncode == 0
                except subprocess.TimeoutExpired:
                    return False
            if not wait_for(x_ready, children, 10):
                raise RuntimeError("Xvfb 未通过带授权的 X11 检查")
            child(["dbus-daemon", "--session", "--nofork", "--nopidfile",
                   f"--address=unix:path={SESSION / 'bus'}"])
            if not wait_for(lambda: can_connect(SESSION / "bus"), children, 5):
                raise RuntimeError("会话 D-Bus 启动失败")
            child(COMMANDS[desktop])
            if not wait_for(lambda: wm_ready(user, env), children, 30):
                raise RuntimeError("未确认桌面窗口管理器；GNOME/logind/GLX 兼容性须实测")
        else:
            if not ready("desktop") or not wm_ready(user, env):
                raise RuntimeError("先建立可用的 HDM 图形会话")
            child(["rustdesk"])
            if not wait_for(lambda: time.monotonic() >= began + 2, children, 5):
                raise RuntimeError("RustDesk 客户端提前退出")
        (CONTROL / f"{role}.ready").write_text(identity(os.getpid()))
        print(f"{role} 本地进程启动；外部远控仍需验证", flush=True)
        last_check = time.monotonic()
        while not stopping and all(p.poll() is None for p in children):
            if role == "rustdesk" and not ready("desktop"):
                break
            if role == "desktop" and time.monotonic() - last_check >= 5:
                last_check = time.monotonic()
                if not wm_ready(user, env):
                    raise RuntimeError("桌面窗口管理器不再响应")
            time.sleep(.5)
    finally:
        (CONTROL / f"{role}.ready").unlink(missing_ok=True)
        if os.getpgrp() == os.getpid():
            os.killpg(os.getpgrp(), signal.SIGTERM)
        for p in reversed(children):
            if p.poll() is None:
                p.terminate()
        for p in reversed(children):
            try:
                p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()

def launch(role, args):
    if read_record(role):
        print(f"{role} 已启动或正在启动；请查看状态")
        return 0
    (CONTROL / f"{role}.ready").unlink(missing_ok=True)
    with (CONTROL / f"{role}.log").open("ab") as log:
        p = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "_worker",
                              role, str(args.display), args.desktop, args.resolution, str(args.depth)],
                             stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                             start_new_session=True, close_fds=True)
        start = identity(p.pid)
        if not start:
            raise RuntimeError("启动进程失败")
        (CONTROL / f"{role}.json").write_text(json.dumps(
            {"pid": p.pid, "start": start, "display": args.display, "desktop": args.desktop,
             "resolution": args.resolution, "depth": args.depth}))
    print(f"{role} 启动请求已提交；日志 {CONTROL}/{role}.log")
    deadline = time.monotonic() + (50 if role == "desktop" else 8)
    while time.monotonic() < deadline:
        if ready(role):
            print("本地启动检查通过；不代表 RustDesk 外部连接成功")
            return 0
        if p.poll() is not None:
            print("启动失败；请查看上述日志", file=sys.stderr)
            return 1
        time.sleep(.5)
    print("尚未确认就绪；请查看状态和日志", file=sys.stderr)
    return 1

def stop(role):
    record = read_record(role)
    if not record:
        return 0
    pid = record["pid"]
    # Signal only the recorded, verified worker, not an arbitrary system service.
    if not hasattr(os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
        raise RuntimeError("内核/Python 不支持安全进程句柄；拒绝按 PID 盲目停止")
    fd = os.pidfd_open(pid)
    try:
        if identity(pid) != record["start"]:
            raise RuntimeError("进程身份已变化，取消停止")
        signal.pidfd_send_signal(fd, signal.SIGTERM)
    finally:
        os.close(fd)
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if not read_record(role):
            return 0
        time.sleep(.2)
    print(f"{role} 未正常退出，拒绝盲目 kill；检查日志", file=sys.stderr)
    return 1

def status():
    for role in ("desktop", "rustdesk"):
        record = read_record(role)
        state = "本地启动检查通过" if ready(role) else "启动中/待检查" if record else "未运行"
        print(f"{role}: {state}" + (f" · {record['desktop']} :{record['display']}" if record else ""))
    print(f"仅 HDM 自己的会话；日志 {CONTROL}/；外部远控和实例重启恢复未验证。")

def main():
    global began
    began = time.monotonic()
    os.umask(0o077)
    if os.geteuid() != 0:
        raise RuntimeError("容器会话管理需要 root")
    if len(sys.argv) > 1 and sys.argv[1] == "_worker":
        _, _, role, display, desktop, resolution, depth = sys.argv
        worker(role, int(display), desktop, resolution, int(depth))
        return 0
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["start", "stop", "status", "rustdesk-start", "rustdesk-stop", "rustdesk-id", "rustdesk-password"])
    parser.add_argument("--desktop", choices=COMMANDS, default="gnome")
    parser.add_argument("--display", type=int, choices=range(90, 200), default=99)
    parser.add_argument("--resolution", choices=["1280x720", "1600x900", "1920x1080", "2560x1440"], default="1280x720")
    parser.add_argument("--depth", type=int, choices=[16, 24, 32], default=24)
    args = parser.parse_args()
    if args.action == "status":
        status()
        return 0
    root_dir(BASE, 0o755)
    root_dir(CONTROL, 0o700)
    with (CONTROL / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.action == "start":
            for exe in ("Xvfb", "xauth", "xdpyinfo", "xprop", "dbus-daemon", COMMANDS[args.desktop][0]):
                if not shutil.which(exe):
                    raise RuntimeError(f"缺少 {exe}；请先安装组件")
            account(create=True)
            return launch("desktop", args)
        if args.action == "stop":
            return stop("rustdesk") or stop("desktop")
        if args.action == "rustdesk-stop":
            return stop("rustdesk")
        record = read_record("desktop")
        if not record or not ready("desktop"):
            raise RuntimeError("请先从图形会话菜单启动桌面")
        for key in ("display", "desktop", "resolution", "depth"):
            setattr(args, key, record[key])
        if args.action == "rustdesk-start":
            if not shutil.which("rustdesk"):
                raise RuntimeError("请先安装 RustDesk")
            return launch("rustdesk", args)
        if not ready("rustdesk"):
            raise RuntimeError("请先启动 RustDesk 客户端")
        user = account()
        env = environment(user, args.display, args.desktop)
        if args.action == "rustdesk-password":
            import getpass
            password = getpass.getpass("RustDesk 永久密码（不回显）：")
            if not password:
                raise RuntimeError("密码不能为空")
            result = run_user(user, env, ["rustdesk", "--password", password],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8)
            if result.returncode:
                raise RuntimeError("此版本 RustDesk 用户模式未接受密码命令")
            print("已提交客户端密码命令；必须从另一设备验证，不能保证已生效。")
            return 0
        result = run_user(user, env,
                          ["rustdesk", "--get-id"], capture_output=True, text=True, timeout=8)
        value = result.stdout.strip()
        if result.returncode or not re.fullmatch(r"[A-Za-z0-9_-]{3,64}", value):
            raise RuntimeError("客户端未返回可确认的 ID，请在 RustDesk 窗口检查")
        print(f"RustDesk ID: {value}（不代表已注册或可远控）")
        return 0

if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as exc:
        print(f"HDM 容器模式：{exc}", file=sys.stderr)
        sys.exit(1)
