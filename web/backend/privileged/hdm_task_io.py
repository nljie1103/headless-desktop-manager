"""Bounded output and atomic snapshots for HDM's fixed operation helpers."""
import json
import os
import re
import selectors
import subprocess
import tempfile
import time
from pathlib import Path


def redact(value):
    value = re.sub(r"(?i)(https?://)[^/\s@]+@", r"\1[redacted]@", value)
    return re.sub(r"(?i)([?&](?:token|password|passwd|access_token|api_key|secret)=)[^&\s]+",
                  r"\1[redacted]", value)


def save(path, data, mode=0o600):
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(data, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(fd)
            os.fchmod(fd, mode)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def tail(path, limit=24000):
    if not path.exists():
        return ""
    with path.open("rb") as stream:
        stream.seek(max(0, os.fstat(stream.fileno()).st_size - limit))
        return redact(stream.read(limit).decode("utf8", "replace"))


def archive(directory, state, log):
    """Under the operation lock, retain only terminal results and sanitized tails."""
    if state.get("status") not in ("success", "failed", "interrupted"):
        return
    path = directory / "hdm-web-history.json"
    entries = history(directory)
    item = {k: state[k] for k in ("task_id", "action", "package", "started_at",
            "updated_at", "exit_code", "status", "message") if k in state}
    item["log_tail"] = tail(log, 12000)
    item["message"] = redact(item.get("message", ""))
    entries = [e for e in entries if e.get("task_id") != item.get("task_id")]
    save(path, [item] + entries[:49])


def history(directory):
    path = directory / "hdm-web-history.json"
    try:
        return json.loads(path.read_text())[:50]
    except (FileNotFoundError, ValueError, TypeError):
        return []


def run_logged(command, output, timeout, limit, **kwargs):
    """Drop oversized lines in full so split credentials cannot escape redaction."""
    deadline = time.monotonic() + timeout
    buf = bytearray()
    dropping = False

    def write(line):
        text = redact(line.decode("utf8", "replace")) + "\n"
        if output.tell() + len(text.encode()) > limit:
            output.seek(0)
            output.truncate()
            output.write("[较早输出已截断]\n")
        output.write(text)
        output.flush()

    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          stdin=subprocess.DEVNULL, shell=False, **kwargs) as process:
        try:
            with selectors.DefaultSelector() as poll:
                poll.register(process.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not poll.select(remaining):
                        raise subprocess.TimeoutExpired(command, timeout)
                    chunk = os.read(process.stdout.fileno(), 16384)
                    if not chunk:
                        if buf and not dropping:
                            write(buf)
                        break
                    for part in chunk.splitlines(keepends=True):
                        if not dropping:
                            buf.extend(part)
                            if len(buf) > 32768:
                                dropping = True
                                write(b"[oversized line omitted]")
                        if part.endswith((b"\n", b"\r")):
                            if not dropping:
                                write(buf.rstrip(b"\r\n"))
                            buf.clear()
                            dropping = False
            process.wait(timeout=max(0, deadline - time.monotonic()))
            return process
        finally:
            if process.poll() is None:
                process.kill()
