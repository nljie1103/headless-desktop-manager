"""Unit checks for the independent server manager; no Docker daemon required."""
from pathlib import Path
import importlib.util
import socket
import subprocess
import sys

root = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("server", root / "modules/server/server.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
assert m.valid_host("Example.COM") == "example.com"
assert m.valid_host("192.0.2.1") == "192.0.2.1"
for invalid in ["localhost", "127.0.0.1", "::1", "2001:db8::1", "https://example.com", "example.com:21116", "0.0.0.0", "bad;command"]:
    try:
        m.valid_host(invalid)
    except ValueError:
        pass
    else:
        raise AssertionError(invalid)
assert m.valid_port("21116") == 21116
for invalid in [0, 1024, 65533, 65535]:
    try:
        m.valid_port(invalid)
    except ValueError:
        pass
    else:
        raise AssertionError(invalid)
c = dict(host="example.com", port=21116, bind="127.0.0.1", image="sha256:"+"0"*64)
assert m.ports(c,"hbbs") == [(21115,"tcp"),(21116,"tcp"),(21116,"udp")]
assert m.ports(c,"hbbr") == [(21117,"tcp")]
with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
    s.bind(("127.0.0.1",0))
    p = s.getsockname()[1]
    if p < 65532:
        try:
            m.check_ports(dict(c,port=p+1))
        except RuntimeError:
            pass
        else:
            raise AssertionError("port conflict not detected")
calls = []
m.docker = lambda *args, **kwargs: calls.append(args)
m.create(c,"hbbs")
assert "-k" in calls[0] and "_" in calls[0] and "example.com:21117" in calls[0]
assert "127.0.0.1:21116:21116/udp" in calls[0]
assert not any("21118" in a for a in calls[0])
assert "--privileged" not in calls[0]
assert "--pull" in calls[0] and "never" in calls[0]
m.create(c,"hbbr")
assert "127.0.0.1:21117:21117/tcp" in calls[1]
assert "21119" not in str(calls[1])
assert "--cap-drop" in calls[0]
# Reject foreign containers before mutations.
def foreign(*args, **kwargs):
    if args[0] == "ps":
        return subprocess.CompletedProcess(args,0,"hdm-rustdesk-hbbs\n","")
    return subprocess.CompletedProcess(args,0,'[{"Config":{"Labels":{}}}]',"")
m.docker = foreign
try:
    m.inspect("hbbs")
except RuntimeError:
    pass
else:
    raise AssertionError("foreign container accepted")
assert "6.14.1|new:server-deploy" in (root/"ui/menu-targets.tsv").read_text()
assert "6.14.10|new:server-uninstall" in (root/"ui/menu-targets.tsv").read_text()
print("PASS RustDesk OSS server port bounds, endpoint validation, conflict detection, container ownership, secure defaults and menu routes")
