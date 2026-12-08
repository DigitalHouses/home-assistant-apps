"""Small allowlisted projection of NUT configuration; no credentials or I/O commands."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
import re
import shlex
from pathlib import Path

from .ups_shutdown_policy import _directive_map

# Only integer seconds with bounded operator tuning; fixed topology and
# arbitrary NUT command/path/credential values are not remotely writable.
DRIVER_FIELDS = {"offdelay": (1, 3600), "ondelay": (2, 7200)}
MONITOR_FIELDS = {"hostsync": (0, 120), "finaldelay": (0, 5),
                  "pollfreq": (2, 30), "pollfreqalert": (2, 30),
                  "deadtime": (6, 90)}
NUMBER_FIELDS = {**DRIVER_FIELDS, **MONITOR_FIELDS}
READ_ONLY_FIELDS = ("driver", "port", "vendorid", "productid", "serial",
                    "minsupplies", "mode", "powerdownflag")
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


def revision(files: dict[str, str]) -> str:
    # Private optimistic-concurrency token. Never sent in MQTT state.
    digest = hashlib.sha256()
    for name in CONFIG_FILES:
        digest.update(name.encode() + b"\0" + files[name].encode() + b"\0")
    return digest.hexdigest()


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
        if key in result:
            raise NutSettingsError("Duplicate NUT driver directive")
        parts = shlex.split(match.group(2), comments=True, posix=True)
        if len(parts) != 1:
            raise NutSettingsError("Ambiguous NUT driver directive")
        result[key] = parts[0]
    return result


def validated_driver_options(text: str, name: str) -> dict[str, str]:
    """Conservative single-USB write boundary; reject hidden flag directives."""
    if sections(text) != [name]:
        raise NutSettingsError("Only one local USB UPS can be edited")
    selected = False
    for line in text.splitlines():
        if re.fullmatch(r"[ \t]*\[([^\]\r\n]+)\][ \t]*(?:#.*)?", line):
            selected = True
            continue
        active = line.split("#", 1)[0].strip()
        if not active:
            continue
        if not selected:
            if not re.fullmatch(r"maxretry\s*=\s*[0-9]+", active):
                raise NutSettingsError("Unsupported global NUT directive")
        elif not re.fullmatch(r"\s*[A-Za-z0-9_.-]+\s*=\s*.+", line):
            raise NutSettingsError("Unsupported NUT driver directive")
    options = driver_values(text, name)
    allowed = {"driver", "port", "vendorid", "productid", "serial", "offdelay",
               "ondelay", "desc", "pollfreq", "pollinterval"}
    if set(options) - allowed:
        raise NutSettingsError("Additional driver settings require manual review")
    return options


def usb_identity(device: dict[str, str]) -> dict[str, str]:
    """Only unambiguous physical identifiers, never arbitrary regex input."""
    vid, pid = device.get("vid", ""), device.get("pid", "")
    if not all(re.fullmatch(r"[0-9a-f]{4}", value) for value in (vid, pid)):
        raise NutSettingsError("USB VID/PID не подтверждены")
    result = {"vendorid": vid, "productid": pid}
    serial = device.get("serial", "")
    if serial:
        if not re.fullmatch(r"[A-Za-z0-9_. -]{1,99}", serial):
            raise NutSettingsError("Серийный номер USB требует ручной настройки")
        result["serial"] = serial.replace(".", "[.]")
    return result


def missing_usb_settings(text: str, name: str, device: dict[str, str]) -> dict[str, str]:
    """Preview/repair ONLY absent fields in a local HID configuration.

    Existing values (including conflicting/invalid directives) are never
    overwritten. Non-CyberPower delays must be entered by the operator.
    """
    raw = validated_driver_options(text, name)
    if raw.get("driver") != "usbhid-ups" or raw.get("port") != "auto":
        raise NutSettingsError("Only USB HID configuration can be completed")
    identity = usb_identity(device)
    if any(key in raw and raw[key] != value for key, value in identity.items()):
        raise NutSettingsError("Existing USB identity conflicts with detected UPS")
    if "serial" in raw and "serial" not in identity:
        raise NutSettingsError("Configured serial cannot be verified")
    defaults = dict(identity)
    if device["vid"] == "0764":
        defaults.update(offdelay="60", ondelay="120")
    missing = {key: value for key, value in defaults.items() if key not in raw}
    merged = {**raw, **missing}
    for key in DRIVER_FIELDS:
        if key not in merged:
            raise NutSettingsError("Set both driver delays explicitly before repair")
        parse_number(key, merged[key])
    off, on = (int(merged[key]) for key in DRIVER_FIELDS)
    if not 0 < off < on or (device["vid"] == "0764" and
                            (off < 60 or on < 120 or off % 60 or on % 60)):
        raise NutSettingsError("Existing delays require explicit tuning before repair")
    return missing


def append_missing_usb_settings(text: str, missing: dict[str, str]) -> str:
    if not missing:
        return text
    # The caller has validated the one section and derived the allowlisted
    # values from USB identity / documented CyberPower defaults.
    ending = "\r\n" if "\r\n" in text else "\n"
    prefix = text if text.endswith("\n") else text + ending
    return prefix + "".join(
        f'    {key} = "{value}"{ending}' if key == "serial" else f"    {key} = {value}{ending}"
        for key, value in missing.items()
    )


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
    return values


def parse_number(key: str, text: str) -> int:
    if key not in NUMBER_FIELDS or not isinstance(text, str) or len(text) > 20:
        raise NutSettingsError("Unknown NUT setting")
    if not re.fullmatch(r"(?:0|[1-9][0-9]{0,4})(?:\.0+)?", text):
        raise NutSettingsError("NUT setting must be an integer")
    number = int(text.split(".")[0])
    lo, hi = NUMBER_FIELDS[key]
    if not lo <= number <= hi:
        raise NutSettingsError("NUT setting outside supported range")
    return number


def validate_changes(configured: dict, changes: dict, *, cyberpower: bool) -> dict:
    if not isinstance(changes, dict) or not changes or not set(changes) <= set(NUMBER_FIELDS):
        raise NutSettingsError("Invalid NUT settings request")
    for key, value in changes.items():
        if type(value) is not int or parse_number(key, str(value)) != value:
            raise NutSettingsError("Invalid NUT settings value")
    merged = {**configured, **changes}
    if set(changes) & DRIVER_FIELDS.keys():
        if configured.get("driver") != "usbhid-ups":
            raise NutSettingsError("Delay tuning requires a supported HID driver")
        off, on = merged.get("offdelay"), merged.get("ondelay")
        if type(off) is not int or type(on) is not int or not 0 < off < on:
            raise NutSettingsError("On Delay must exceed positive Off Delay")
        if cyberpower and (off < 60 or on < 120 or off % 60 or on % 60):
            raise NutSettingsError("CyberPower HID delays require whole minutes, at least 60/120 s")
    if set(changes) & MONITOR_FIELDS.keys():
        if any(type(merged.get(key)) is not int for key in MONITOR_FIELDS):
            raise NutSettingsError("Monitor timings must all be explicitly configured")
        if merged.get("minsupplies") != 1:
            raise NutSettingsError("Only a single power supply is managed")
        if (merged["pollfreqalert"] > merged["pollfreq"] or
                merged["deadtime"] < 3 * max(merged["pollfreq"], merged["pollfreqalert"])):
            raise NutSettingsError("Require POLLFREQALERT <= POLLFREQ and DEADTIME >= 3 * POLLFREQ")
        # Don't increase shutdown wait budget above the currently configured
        # total without a separate power-runtime/guest-budget review.
        # Native defaults are used ONLY for the safety budget, not published.
        prior = (configured.get("hostsync") if type(configured.get("hostsync")) is int else 15,
                 configured.get("finaldelay") if type(configured.get("finaldelay")) is int else 5)
        if merged["hostsync"] + merged["finaldelay"] > sum(prior):
            raise NutSettingsError("Increased shutdown wait budget requires manual review")
    return merged


def edit_files(files: dict[str, str], name: str, changes: dict) -> dict[str, str]:
    """Replace only explicitly allowed directives; preserve all other bytes/lines."""
    result = {}
    for filename, fields in (("ups.conf", DRIVER_FIELDS), ("upsmon.conf", MONITOR_FIELDS)):
        wanted = {key: value for key, value in changes.items() if key in fields}
        if not wanted:
            continue
        text = files[filename]
        if filename == "ups.conf" and sections(text) != [name]:
            raise NutSettingsError("Only a single named UPS can be edited")
        selected = filename == "upsmon.conf"
        seen = set()
        lines = []
        for line in text.splitlines(keepends=True):
            header = re.fullmatch(r"[ \t]*\[([^\]\r\n]+)\][ \t]*(?:#.*)?\r?\n?", line)
            if filename == "ups.conf" and header:
                selected = header.group(1).strip() == name
            pattern = (r"^([ \t]*)([A-Za-z0-9_]+)[ \t]*=[ \t]*" if filename == "ups.conf"
                       else r"^([ \t]*)([A-Za-z0-9_]+)[ \t]+")
            match = re.match(pattern, line) if selected else None
            key = match.group(2).lower() if match else ""
            if key not in wanted:
                lines.append(line)
                continue
            if key in seen:
                raise NutSettingsError("Duplicate NUT setting")
            seen.add(key)
            suffix = re.search(r"([ \t]+#.*?)(\r?\n)?$", line)
            comment = suffix.group(1) if suffix else ""
            delimiter = " = " if filename == "ups.conf" else " "
            ending = "\r\n" if line.endswith("\r\n") else "\n"
            lines.append(f"{match.group(1)}{match.group(2)}{delimiter}{wanted[key]}{comment}{ending}")
        missing = wanted.keys() - seen
        updated = "".join(lines)
        if missing:
            updated = updated.rstrip("\r\n") + "\n"
            for key in sorted(missing):
                updated += (f"    {key} = {wanted[key]}\n" if filename == "ups.conf"
                            else f"{key.upper()} {wanted[key]}\n")
        result[filename] = updated
    return result


REQUEST_FILE = "ups_nut_settings_request.json"


def save_request(state_dir: Path, rev: str, changes: dict[str, int | str]) -> None:
    """A one-use, private request from the Agent to its existing root oneshot."""
    payload = {"revision": rev, "changes": changes,
               "boot": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
               "created": time.monotonic()}
    fd, tmp = tempfile.mkstemp(prefix=".nut-settings-", dir=state_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, state_dir / REQUEST_FILE)
    finally:
        Path(tmp).unlink(missing_ok=True)


def consume_request(state_dir: Path) -> tuple[str, dict]:
    path = state_dir / REQUEST_FILE
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as exc:
        raise NutSettingsError("No fresh NUT settings request") from exc
    try:
        with os.fdopen(fd, "r", encoding="utf-8") as handle:
            import stat
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
                raise NutSettingsError("Invalid NUT request ownership")
            data = json.loads(handle.read(4097))
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        if (not isinstance(data, dict) or data.get("boot") != boot or
                type(data.get("created")) not in (int, float) or
                not 0 <= time.monotonic() - data["created"] <= 60 or
                not isinstance(data.get("revision"), str) or
                not re.fullmatch(r"[a-f0-9]{64}", data["revision"]) or
                not isinstance(data.get("changes"), dict)):
            raise NutSettingsError("Expired or invalid NUT settings request")
        return data["revision"], data["changes"]
    except (OSError, ValueError, TypeError) as exc:
        raise NutSettingsError("Invalid NUT settings request") from exc
    finally:
        path.unlink(missing_ok=True)
