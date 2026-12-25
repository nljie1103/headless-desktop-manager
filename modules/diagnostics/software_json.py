#!/usr/bin/env python3
"""Read-only inventory of installed Debian packages and desktop launchers."""
from __future__ import annotations

import json
import pathlib
import re
import subprocess

APP_DIRS = (pathlib.Path("/usr/share/applications"), pathlib.Path("/usr/local/share/applications"))
MAX_PACKAGES = 5000
MAX_APPS = 1200
PACKAGE_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9+:.~_-]{0,255}$")


def installed_packages():
    try:
        result = subprocess.run(
            ["dpkg-query", "-W", "-f=${binary:Package}\t${Version}\t${db:Status-Status}\n"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", errors="replace", timeout=8, check=False,
            env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8"},
            shell=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if result.returncode != 0 or len(result.stdout.encode("utf-8")) > 2_000_000:
        return []
    packages = []
    for line in result.stdout.splitlines():
        fields = line.split("\t")
        if len(fields) != 3 or fields[2] != "installed":
            continue
        name, version = fields[0], fields[1]
        if PACKAGE_RE.fullmatch(name):
            packages.append({"name": name, "version": version[:160]})
        if len(packages) >= MAX_PACKAGES:
            break
    return sorted(packages, key=lambda item: item["name"].casefold())


def parse_desktop(path: pathlib.Path, root: pathlib.Path):
    try:
        if path.stat().st_size > 128_000:
            return None
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    section = ""
    values = {}
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            continue
        if section == "Desktop Entry" and "=" in line:
            key, value = line.split("=", 1)
            if key in {"Type", "Name", "Name[zh_CN]", "Comment", "Comment[zh_CN]", "Icon", "Categories", "NoDisplay", "Hidden"}:
                values[key] = value.strip()
    if values.get("Type") != "Application" or not values.get("Name"):
        return None
    if values.get("NoDisplay", "").lower() == "true" or values.get("Hidden", "").lower() == "true":
        return None
    try:
        desktop_id = str(path.relative_to(root))
    except ValueError:
        return None
    return {
        "id": f"{root.relative_to('/').as_posix()}/{desktop_id}",
        "name": (values.get("Name[zh_CN]") or values["Name"])[:160],
        "description": (values.get("Comment[zh_CN]") or values.get("Comment", ""))[:240],
        "icon": pathlib.Path(values.get("Icon", "")).name[:160],
        "categories": [item for item in values.get("Categories", "").split(";") if item][:12],
    }


def applications():
    result = []
    seen = set()
    for root in APP_DIRS:
        if not root.is_dir():
            continue
        try:
            files = sorted(root.rglob("*.desktop"))
        except OSError:
            continue
        for path in files:
            entry = parse_desktop(path, root)
            if not entry or entry["id"] in seen:
                continue
            seen.add(entry["id"])
            result.append(entry)
            if len(result) >= MAX_APPS:
                return sorted(result, key=lambda item: item["name"].casefold())
    return sorted(result, key=lambda item: item["name"].casefold())


def attach_packages(apps):
    by_path={"/"+entry["id"]:entry for entry in apps}
    if not by_path:
        return
    try:
        result=subprocess.run(["dpkg-query","-S","--",*by_path],capture_output=True,text=True,
                              errors="replace",timeout=6,check=False)
    except (OSError,subprocess.TimeoutExpired):
        return
    try:
        native=subprocess.check_output(["dpkg","--print-architecture"],text=True,timeout=3).strip()
    except (OSError,subprocess.SubprocessError):
        native=""
    for line in result.stdout.splitlines():
        owner,_,path=line.partition(": ")
        if ":" in owner:
            # Do not map a foreign-architecture desktop file to a native package.
            name, _, arch = owner.partition(":")
            if arch != native:
                continue
            owner = name
        if path in by_path and re.fullmatch(r"[a-z0-9][a-z0-9+.-]{0,127}",owner):
            by_path[path]["package"]=owner


def main():
    packages = installed_packages()
    apps = applications()
    attach_packages(apps)
    print(json.dumps({
        "schema": 1,
        "package_count": len(packages),
        "application_count": len(apps),
        "packages": packages,
        "applications": apps,
    }, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
