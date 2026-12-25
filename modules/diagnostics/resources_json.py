#!/usr/bin/env python3
"""Fast, read-only live resource snapshot for the HDM Web Console."""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import time


def cpu_counters():
    try:
        fields = pathlib.Path("/proc/stat").read_text().splitlines()[0].split()[1:]
        values = [int(value) for value in fields[:8]]  # guest counters are already included in user/nice
        idle = values[3] + (values[4] if len(values) > 4 else 0)
        return sum(values), idle
    except (OSError, ValueError, IndexError):
        return None


def network_counters():
    totals = {"rx_bytes": 0, "tx_bytes": 0, "names": []}
    try:
        uplinks = {row.split()[0] for row in pathlib.Path("/proc/net/route").read_text().splitlines()[1:]
                   if len(row.split()) >= 8 and row.split()[1] == row.split()[7] == "00000000"
                   and int(row.split()[3], 16) & 1}
    except (OSError, ValueError):
        uplinks = set()
    try:
        for line in pathlib.Path("/proc/net/dev").read_text().splitlines()[2:]:
            if ":" not in line:
                continue
            name, raw = line.split(":", 1)
            if name.strip() == "lo" or (uplinks and name.strip() not in uplinks):
                continue
            values = raw.split()
            if len(values) >= 9:
                totals["names"].append(name.strip())
                totals["rx_bytes"] += int(values[0])
                totals["tx_bytes"] += int(values[8])
        totals["names"].sort()
        return totals if totals["names"] else None
    except (OSError, ValueError):
        return None


def memory_snapshot():
    values = {}
    try:
        for line in pathlib.Path("/proc/meminfo").read_text().splitlines():
            fields = line.split()
            if len(fields) >= 2 and fields[0].rstrip(":") in {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree"}:
                values[fields[0].rstrip(":")] = int(fields[1]) * 1024
    except (OSError, ValueError):
        return None
    total, available = values.get("MemTotal"), values.get("MemAvailable")
    if not total or available is None:
        return None
    used = max(0, total - available)
    swap_total = values.get("SwapTotal", 0)
    swap_free = values.get("SwapFree", 0)
    return {
        "total_bytes": total, "used_bytes": used, "available_bytes": available,
        "usage_percent": round(used * 100 / total, 1),
        "swap_total_bytes": swap_total, "swap_used_bytes": max(0, swap_total - swap_free),
    }


def is_mountpoint(path):
    target = str(pathlib.Path(path).resolve())
    try:
        for line in pathlib.Path("/proc/self/mountinfo").read_text().splitlines():
            fields = line.split()
            if len(fields) > 4 and fields[4].replace("\\040", " ") == target:
                return True
    except OSError:
        return False
    return False


def disk_snapshot(path, require_mount=False):
    if require_mount and not is_mountpoint(path):
        return None
    try:
        usage = shutil.disk_usage(path)
        return {
            "mount": path, "total_bytes": usage.total, "used_bytes": usage.used,
            "free_bytes": usage.free,
            "usage_percent": round(usage.used * 100 / usage.total, 1) if usage.total else None,
        }
    except OSError:
        return None


def data_disks():
    try:
        mounts=pathlib.Path("/proc/self/mountinfo").read_text().splitlines()
        devices={line.split()[2] for line in mounts if line.split()[4]=="/"}
        choices=[]
        for line in sorted(mounts, key=lambda row: row.split()[4] != "/data"):
            parts=line.split()
            path=parts[4].replace("\\040"," ")
            source=line.split(" - ",1)[1].split()[1]
            if parts[2] in devices or path.startswith(("/boot","/snap/","/var/lib/docker/")):
                continue
            if os.path.isdir(path) and (path=="/data" or (source.startswith("/dev/") and not source.startswith("/dev/loop"))):
                item=disk_snapshot(path)
                if item:
                    choices.append(item)
                    devices.add(parts[2])
        return sorted(choices,key=lambda x:(x["mount"]=="/data",x["total_bytes"]),reverse=True)
    except (OSError,IndexError):
        return []


def data_disk():
    return next(iter(data_disks()), None)


def main():
    started=time.monotonic()
    before_cpu = cpu_counters()
    before_net = network_counters()
    time.sleep(0.20)
    after_cpu = cpu_counters()
    after_net = network_counters()

    elapsed=max(time.monotonic()-started,0.001)
    cpu_percent = None
    if before_cpu and after_cpu:
        total_delta = after_cpu[0] - before_cpu[0]
        idle_delta = after_cpu[1] - before_cpu[1]
        if total_delta > 0:
            cpu_percent = round(max(0.0, min(100.0, (total_delta - idle_delta) * 100 / total_delta)), 1)

    network = None
    if before_net and after_net and before_net["names"] == after_net["names"]:
        network = {**after_net,
            "rx_bytes_per_second": max(0, after_net["rx_bytes"] - before_net["rx_bytes"]) / elapsed,
            "tx_bytes_per_second": max(0, after_net["tx_bytes"] - before_net["tx_bytes"]) / elapsed,
            "interfaces": len(after_net["names"]),
        }

    try:
        load = [round(float(value), 2) for value in os.getloadavg()]
    except (AttributeError, OSError):
        load = [None, None, None]
    try:
        uptime = int(float(pathlib.Path("/proc/uptime").read_text().split()[0]))
    except (OSError, ValueError, IndexError):
        uptime = None

    try:
        process_count = sum(1 for item in pathlib.Path("/proc").iterdir() if item.name.isdigit())
    except OSError:
        process_count = None

    disks = data_disks()
    payload = {
        "schema": 1,
        "sampled_at": time.time(),
        "ticks":after_cpu, "monotonic":time.monotonic(),
        "cpu": {"usage_percent": cpu_percent, "logical_cores": os.cpu_count(), "load_1m": load[0], "load_5m": load[1], "load_15m": load[2]},
        "memory": memory_snapshot(),
        "disk": {"root": disk_snapshot("/"), "data": next(iter(disks), None), "mounts": disks},
        "network": network,
        "uptime_seconds": uptime,
        "process_count": process_count,
    }
    print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
