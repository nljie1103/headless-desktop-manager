from pathlib import Path
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time

root = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("runtime", root / "modules/container/runtime.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
with tempfile.TemporaryDirectory() as d:
    mod.CONTROL = Path(d)
    p = subprocess.Popen(["sleep", "20"], start_new_session=True)
    try:
        token = mod.identity(p.pid)
        assert token
        record = {"pid": p.pid, "start": token}
        (mod.CONTROL / "desktop.json").write_text(json.dumps(record))
        (mod.CONTROL / "desktop.ready").write_text(token)
        assert mod.ready("desktop")
        (mod.CONTROL / "desktop.json").write_text(json.dumps(dict(record, start="stale")))
        assert not mod.read_record("desktop") and not mod.ready("desktop")
        assert mod.stop("desktop") == 0 and p.poll() is None
        (mod.CONTROL / "desktop.json").write_text(json.dumps(record))
        if hasattr(os, "pidfd_open"):
            assert mod.stop("desktop") == 0
            p.wait(timeout=3)
            assert not mod.ready("desktop")
    finally:
        if p.poll() is None:
            p.terminate()
            p.wait()
print("PASS container runtime process identity, stale state, targeted stop")
