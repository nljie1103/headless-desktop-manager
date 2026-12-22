import json
import pathlib
import subprocess

root = pathlib.Path(__file__).resolve().parents[2]
result = subprocess.run(
    ["python3", str(root / "modules/diagnostics/resources_json.py")],
    capture_output=True, text=True, check=True, timeout=5,
)
data = json.loads(result.stdout)
assert data["schema"] == 1
assert isinstance(data["cpu"]["logical_cores"], int)
assert data["memory"] is None or 0 <= data["memory"]["usage_percent"] <= 100
assert data["disk"]["root"]["total_bytes"] > 0
assert data["uptime_seconds"] is None or data["uptime_seconds"] >= 0
assert data["process_count"] is None or data["process_count"] > 0
assert "network" in data
cli = subprocess.run(["bash", str(root / "hdm.sh"), "--resources-json"],
                     capture_output=True, text=True, check=True, timeout=5)
assert json.loads(cli.stdout)["schema"] == 1
print("PASS fast live resource snapshot")
