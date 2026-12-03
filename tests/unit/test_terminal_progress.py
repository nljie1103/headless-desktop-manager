from pathlib import Path
import importlib.util
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
path = root / "core/terminal_progress.py"
spec = importlib.util.spec_from_file_location("progress", path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
assert b"[####------] 40%" in mod.render_progress(b"\r40% [package]", 80)
assert mod.render_progress(b"\r107% [invalid]", 80) == b"\r107% [invalid]"
assert mod.render_progress(b"\r40% [package]", 40) == b"\r40% [package]"
with tempfile.TemporaryDirectory() as d:
    log = Path(d) / "log"
    result = subprocess.run([sys.executable, str(path), str(log), sys.executable, "-c",
                             "import os,sys; assert os.isatty(1); print('\\r40% [fetching]'); print('403 Forbidden', file=sys.stderr); sys.exit(100)"],
                             capture_output=True)
    assert result.returncode == 100, result
    assert b"40%" in result.stdout and b"403 Forbidden" in result.stdout
    assert b"403 Forbidden" in log.read_bytes()
    assert b"\r" not in log.read_bytes()
print("PASS real PTY, download bar rendering, error code, preserved logs")
