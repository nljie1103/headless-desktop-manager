#!/usr/bin/env python3
"""Run APT with its native terminal progress while keeping a private text log."""
import errno
import fcntl
import os
import pty
import re
import signal
import struct
import subprocess
import sys
import termios

ANSI = re.compile(rb"\x1b\[[0-?]*[ -/]*[@-~]")
DOWNLOAD = re.compile(rb"(?<=\r)([ ]{0,4})(\d{1,3})%(?= \[)")
def render_progress(data, width):
    """Use only APT's own percentage; never estimate from package numbers."""
    if width < 60:
        return data
    def bar(match):
        value = int(match.group(2))
        if value > 100:
            return match.group(0)
        filled = value * 10 // 100
        return b"[" + b"#" * filled + b"-" * (10-filled) + b"] " + match.group(0)
    return DOWNLOAD.sub(bar, data)

DOWNLOAD = re.compile(rb"(?<=\r)([ ]{0,4})(\d{1,3})%(?= \[)")
def render_progress(data, width):
    """Use only APT's own percentage; never estimate from package numbers."""
    if width < 60:
        return data
    def bar(match):
        value = int(match.group(2))
        if value > 100:
            return match.group(0)
        filled = value * 10 // 100
        return b"[" + b"#" * filled + b"-" * (10-filled) + b"] " + match.group(0)
    return DOWNLOAD.sub(bar, data)

DOWNLOAD = re.compile(rb"(?<=\r)([ ]{0,4})(\d{1,3})%(?= \[)")
def render_progress(data, width):
    """Use only APT's own percentage; never estimate from package numbers."""
    if width < 60:
        return data
    def bar(match):
        value = int(match.group(2))
        if value > 100:
            return match.group(0)
        filled = value * 10 // 100
        return b"[" + b"#" * filled + b"-" * (10-filled) + b"] " + match.group(0)
    return DOWNLOAD.sub(bar, data)

DOWNLOAD = re.compile(rb"(?<=\r)([ ]{0,4})(\d{1,3})%(?= \[)")
def render_progress(data, width):
    """Use only APT's own percentage; never estimate from package numbers."""
    if width < 60:
        return data
    def bar(match):
        value = int(match.group(2))
        if value > 100:
            return match.group(0)
        filled = value * 10 // 100
        return b"[" + b"#" * filled + b"-" * (10-filled) + b"] " + match.group(0)
    return DOWNLOAD.sub(bar, data)


def main():
    log, *command = sys.argv[1:]
    if not command:
        return 2
    master, slave = pty.openpty()
    try:
        try:
            size = fcntl.ioctl(sys.stdout.fileno(), termios.TIOCGWINSZ, b"\0" * 8)
            if not struct.unpack("HHHH", size)[1]:
                raise OSError("no terminal width")
        except OSError:
            size = struct.pack("HHHH", 24, 80, 0, 0)
        rows, width, xp, yp = struct.unpack("HHHH", size)
        if width >= 60:
            size = struct.pack("HHHH", rows, width - 13, xp, yp)
        rows, width, xp, yp = struct.unpack("HHHH", size)
        if width >= 60:
            size = struct.pack("HHHH", rows, width - 13, xp, yp)
        rows, width, xp, yp = struct.unpack("HHHH", size)
        if width >= 60:
            size = struct.pack("HHHH", rows, width - 13, xp, yp)
        rows, width, xp, yp = struct.unpack("HHHH", size)
        if width >= 60:
            size = struct.pack("HHHH", rows, width - 13, xp, yp)
        fcntl.ioctl(slave, termios.TIOCSWINSZ, size)
        with open(log, "ab", buffering=0) as out:
            # Enable the native dpkg install bar. No change to package policy.
            if "apt-get" in command:
                pos = command.index("apt-get") + 1
                command[pos:pos] = ["-o", "Dpkg::Progress-Fancy=1"]
            # Enable the native dpkg install bar. No change to package policy.
            if "apt-get" in command:
                pos = command.index("apt-get") + 1
                command[pos:pos] = ["-o", "Dpkg::Progress-Fancy=1"]
            # Enable the native dpkg install bar. No change to package policy.
            if "apt-get" in command:
                pos = command.index("apt-get") + 1
                command[pos:pos] = ["-o", "Dpkg::Progress-Fancy=1"]
            # Enable the native dpkg install bar. No change to package policy.
            if "apt-get" in command:
                pos = command.index("apt-get") + 1
                command[pos:pos] = ["-o", "Dpkg::Progress-Fancy=1"]
            child = subprocess.Popen(command, stdout=slave, stderr=slave)
            os.close(slave)
            slave = -1
            pending = b""
            def resize(*_):
                nonlocal width
                try:
                    size = fcntl.ioctl(sys.stdout.fileno(), termios.TIOCGWINSZ, b"\0" * 8)
                    rows, width, xp, yp = struct.unpack("HHHH", size)
                    if width >= 60:
                        size = struct.pack("HHHH", rows, width - 13, xp, yp)
                    fcntl.ioctl(master, termios.TIOCSWINSZ, size)
                except OSError:
                    pass
            def forward(sig, _frame):
                if child.poll() is None:
                    child.send_signal(sig)
            signal.signal(signal.SIGWINCH, resize)
            signal.signal(signal.SIGINT, forward)
            signal.signal(signal.SIGTERM, forward)
            try:
                while True:
                    try:
                        data = os.read(master, 65536)
                    except OSError as exc:
                        if exc.errno != errno.EIO:
                            raise
                        break
                    if not data:
                        break
                    sys.stdout.buffer.write(render_progress(data, width))
                    sys.stdout.buffer.flush()
                    pending += data
                    # Preserve complete messages, including CR-only progress.
                    lines = re.split(rb"[\r\n]+", pending)
                    pending = lines.pop()
                    for line in lines:
                        line = ANSI.sub(b"", line)
                        if line:
                            out.write(line + b"\n")
                    if len(pending) > 65536:
                        out.write(ANSI.sub(b"", pending) + b"\n")
                        pending = b""
                if pending:
                    out.write(ANSI.sub(b"", pending) + b"\n")
                rc = child.wait()
                return rc if rc >= 0 else 128 - rc
            finally:
                if child.poll() is None:
                    child.terminate()
                    child.wait()
    finally:
        os.close(master)
        if slave >= 0:
            os.close(slave)

if __name__ == "__main__":
    sys.exit(main())
