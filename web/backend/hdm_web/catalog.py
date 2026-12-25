"""Read-only APT index search. Never refresh sources or run a shell."""
import re
import subprocess
import threading
import time

_lock = threading.Lock()
_names = []
_expires = 0


def _read(*args):
    return subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          errors="replace", timeout=15, check=True,
                          env={"LC_ALL": "C.UTF-8", "PATH": "/usr/bin:/bin"}).stdout


def search(query, page):
    global _names, _expires
    with _lock:
        if time.monotonic() >= _expires:
            names = _read("/usr/bin/apt-cache", "pkgnames").splitlines()
            _names = sorted({n for n in names if re.fullmatch(r"[a-z0-9][a-z0-9+.-]{0,127}", n)})
            _expires = time.monotonic() + 60
        names = _names
    if not names:
        raise ValueError("empty index")
    q = query.strip().lower()
    matches = [n for n in names if q in n]
    matches.sort(key=lambda n: not n.startswith(q))
    selected = matches[(page - 1)*15:page*15]
    items = []
    if selected:
        policy = _read("/usr/bin/apt-cache", "policy", *selected)
        for name, installed, candidate in re.findall(
                r"^(\S+):\n +Installed: (\S+)\n +Candidate: (\S+)", policy, re.M):
            if name in selected:
                items.append({"name": name, "installed": None if installed == "(none)" else installed,
                              "version": None if candidate == "(none)" else candidate})
    return {"items": items, "total": len(matches), "page": page}
