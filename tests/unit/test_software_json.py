import json
import pathlib
import subprocess

root = pathlib.Path(__file__).resolve().parents[2]
direct = subprocess.run(
    ["python3", str(root / "modules/diagnostics/software_json.py")],
    capture_output=True, text=True, check=True, timeout=12,
)
payload = json.loads(direct.stdout)
assert payload["schema"] == 1
assert payload["package_count"] == len(payload["packages"])
assert payload["application_count"] == len(payload["applications"])
assert payload["package_count"] > 0
assert payload["packages"] == sorted(payload["packages"], key=lambda item: item["name"].casefold())
for app in payload["applications"]:
    assert app["id"].startswith(("usr/share/applications/", "usr/local/share/applications/"))
    assert "Exec" not in app and "command" not in app
cli = subprocess.run(["bash", str(root / "hdm.sh"), "--software-json"],
                     capture_output=True, text=True, check=True, timeout=12)
assert json.loads(cli.stdout)["schema"] == 1
print("PASS read-only installed software and desktop application inventory")
