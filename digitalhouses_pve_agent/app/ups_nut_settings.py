"""Small allowlisted projection of NUT configuration; no credentials or I/O commands."""
from __future__ import annotations

import re
import shlex
from pathlib import Path

from .ups_shutdown_policy import _directive_map

# Allowlisted fields for read-only diagnostics.
DRIVER_FIELDS = {"offdelay": (1, 3600), "ondelay": (2, 7200)}
MONITOR_FIELDS = {"hostsync": (0, 120), "finaldelay": (0, 5),
                  "pollfreq": (2, 30), "pollfreqalert": (2, 30),
                  "deadtime": (6, 90)}
NUMBER_FIELDS = {**DRIVER_FIELDS, **MONITOR_FIELDS}
READ_ONLY_FIELDS = ("driver", "port", "vendorid", "productid", "serial",
                    "minsupplies", "mode", "powerdownflag", "role", "monitor_ups")
CONFIG_FILES = ("ups.conf", "upsmon.conf", "nut.conf")


class NutSettingsError(ValueError):
    pass


def read_files(root: Path) -> dict[str, str]:
    files = {}
    for name in CONFIG_FILES:
        path = root / name
        if path.is_symlink():
            raise NutSettingsError("NUT configuration link; manual review required")
        try:
            files[name] = path.read_bytes().decode("utf-8")
        except FileNotFoundError:
            files[name] = ""
    return files


def sections(text: str) -> list[str]:
    return [m.group(1).strip() for m in re.finditer(
        r"^[ \t]*\[([^\]\r\n]+)\][ \t]*(?:#.*)?$", text, re.M)]


def driver_values(text: str, name: str) -> dict[str, str]:
    result = {}
    selected = False
    for line in text.splitlines():
        match = re.fullmatch(r"[ \t]*\[([^\]\r\n]+)\][ \t]*(?:#.*)?", line)
        if match:
            selected = match.group(1).strip() == name
            continue
        if not selected or not line.strip() or line.lstrip().startswith("#"):
            continue
        match = re.fullmatch(r"\s*([A-Za-z0-9_.-]+)\s*=\s*(.+)", line)
        if not match:
            continue
        key = match.group(1).lower()
        if key not in {"driver", "port", "vendorid", "productid", "serial", *DRIVER_FIELDS}:
            continue
        if key in result:
            raise NutSettingsError("Duplicate NUT driver directive")
        parts = shlex.split(match.group(2), comments=True, posix=True)
        if len(parts) != 1:
            raise NutSettingsError("Ambiguous NUT driver directive")
        result[key] = parts[0]
    return result


def _int(value) -> int | None:
    if isinstance(value, str) and re.fullmatch(r"-?[0-9]{1,9}", value):
        return int(value)
    return None


def _one(directives, key):
    values = directives.get(key.upper(), [])
    return values[0][0] if len(values) == 1 and len(values[0]) == 1 else None


def configured_values(files: dict[str, str], name: str) -> dict[str, object]:
    driver = driver_values(files["ups.conf"], name)
    monitor = _directive_map(files["upsmon.conf"])
    values = {key: driver.get(key) for key in ("driver", "port", "vendorid", "productid", "serial")}
    values.update({key: _int(driver.get(key)) for key in DRIVER_FIELDS})
    values.update({key: _int(_one(monitor, key)) for key in (*MONITOR_FIELDS, "minsupplies")})
    # Only export known non-secret values from the local config.
    mode = re.findall(r"^[ \t]*MODE[ \t]*=[ \t]*([a-z]+)[ \t]*(?:#.*)?$", files["nut.conf"], re.M)
    values["mode"] = mode[0] if len(mode) == 1 else None
    values["powerdownflag"] = _one(monitor, "POWERDOWNFLAG")
    # Show the exact local MONITOR role and UPS target, never credentials.
    monitors = monitor.get("MONITOR", [])
    values["role"] = values["monitor_ups"] = None
    if len(monitors) == 1 and len(monitors[0]) == 5:
        target, _, _, _, role = monitors[0]
        if (target.split("@", 1)[0] == name
                and re.fullmatch(r"[A-Za-z0-9_.-]+@[A-Za-z0-9_.:\[\]-]+", target)
                and role.lower() in {"primary", "secondary", "master", "slave"}):
            values["role"] = role.upper()
            values["monitor_ups"] = target
    return values
