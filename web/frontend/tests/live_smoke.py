"""Launch the real release UI, non-root API and read-only CLI under a URL prefix."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request


def main():
    root = Path(__file__).resolve().parents[3]
    with tempfile.TemporaryDirectory() as tmp, socket.socket() as sock:
        auth = Path(tmp) / "auth.json"
        output = subprocess.check_output([sys.executable, root / "web/console-admin.py", "--initialize-dev",
                                          "--auth-file", auth], text=True)
        password = next(line.split("：", 1)[1] for line in output.splitlines() if line.startswith("密码："))
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        url = f"http://127.0.0.1:{sock.getsockname()[1]}/demo/"
        with subprocess.Popen([sys.executable, "-m", "uvicorn", "hdm_web.main:app", "--fd", str(sock.fileno()),
                               "--no-access-log"], pass_fds=(sock.fileno(),), cwd=root / "web/backend",
                              env=dict(os.environ, HDM_WEB_BASE_PATH="/demo", HDM_WEB_AUTH_FILE=str(auth),
                                       HDM_WEB_HDM_EXECUTABLE=str(root / "hdm.sh"))) as server:
            try:
                for _ in range(40):
                    if server.poll() is not None:
                        raise RuntimeError("FastAPI startup failed")
                    try:
                        with urllib.request.urlopen(url, timeout=1) as page:
                            assert page.headers.get("Cache-Control") == "no-store"
                            break
                    except OSError:
                        time.sleep(.15)
                else:
                    raise RuntimeError("Could not load packaged UI")
                subprocess.run(["node", "tests/browser-smoke.mjs"], cwd=root / "web/frontend",
                               env=dict(os.environ, HDM_LIVE_URL=url, HDM_LIVE_PASSWORD=password),
                               check=True, timeout=85)
            finally:
                server.terminate()


if __name__ == "__main__":
    main()
