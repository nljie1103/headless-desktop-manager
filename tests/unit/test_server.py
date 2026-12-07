"""Unit checks for the independent server manager; no Docker daemon required."""
from pathlib import Path
import importlib.util
import socket
import contextlib
import io
from unittest.mock import patch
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
assert "7.1|new:server-deploy" in (root/"ui/menu-targets.tsv").read_text()
assert "7.10|new:server-uninstall" in (root/"ui/menu-targets.tsv").read_text()
print("PASS RustDesk OSS server port bounds, endpoint validation, conflict detection, container ownership, secure defaults and menu routes")

assert m.public_ipv4("8.8.8.8\n") == "8.8.8.8"
for bad in ("", "192.168.0.1", "10.0.0.1", "100.64.0.1", "127.0.0.1", "224.0.0.1", "203.0.113.10", "not-an-ip"):
    assert m.public_ipv4(bad) == ""
with patch.object(m.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "1.1.1.1 via 8.8.8.1 dev eth0 src 8.8.8.8", "")), patch.object(m.http.client, "HTTPSConnection") as connection:
    assert m.detect_host() == "8.8.8.8"
    connection.assert_not_called()
with patch.object(m.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "1.1.1.1 dev eth0 src 10.0.0.2", "")), patch.object(m.http.client, "HTTPSConnection") as connection:
    response = connection.return_value.getresponse.return_value
    response.status = 200
    response.read.return_value = b"8.8.4.4"
    assert m.detect_host() == "8.8.4.4"
    response.read.return_value = b"10.0.0.2"
    assert m.detect_host() == ""
with patch.object(m, "key", return_value="PUBLIC_KEY"), contextlib.redirect_stdout(io.StringIO()) as output:
    m.client_config(c)
assert "ID 服务器：example.com:21116" in output.getvalue()
assert "中继服务器：example.com:21117" in output.getvalue()
assert "Key：PUBLIC_KEY" in output.getvalue()
assert "API 服务器：留空" in output.getvalue()
print("PASS public IPv4 detection, HTTPS fallback and shared client configuration output")

# Explicit independent relay and backward-compatible legacy configuration.
legacy = dict(c, port=32116)
custom = dict(legacy, relay_port=43117)
assert m.relay_port(legacy) == 32117
assert m.relay_port(custom) == 43117
assert m.ports(custom, "hbbs") == [(32115, "tcp"), (32116, "tcp"), (32116, "udp")]
assert m.ports(custom, "hbbr") == [(43117, "tcp")]
assert m.valid_relay_port(65533) == 65533
for bad in (1024, 65534, 65535):
    try:
        m.valid_relay_port(bad)
    except ValueError:
        pass
    else:
        raise AssertionError(bad)
for bad in (32115, 32116):
    try:
        m.validate_ports(dict(custom, relay_port=bad))
    except RuntimeError:
        pass
    else:
        raise AssertionError("overlapping ports accepted")
calls.clear()
m.docker = lambda *args, **kwargs: calls.append(args)
m.create(custom, "hbbs")
m.create(custom, "hbbr")
assert "example.com:43117" in calls[0]
assert "127.0.0.1:43117:43117/tcp" in calls[1]
assert calls[1][-4:] == ("-p", "43117", "-k", "_")
assert sum(x == "-p" for call in calls for x in call) == 6  # four Docker mappings plus two binary flags
assert not any(":43119/" in x or ":32118/" in x for call in calls for x in call)
with patch.object(m, "key", return_value="PUBLIC_KEY"), contextlib.redirect_stdout(io.StringIO()) as output:
    m.client_config(custom)
assert "中继服务器：example.com:43117" in output.getvalue()
print("PASS independent relay, legacy fallback, collisions, custom client endpoint and four published ports")
