"""Read-only diagnostics for a locally connected USB UPS.

Unlike the normal UPS runtime, this collector works *before* NUT is installed.
No udev writes, service restarts or USB polling loops are performed here.
"""
from __future__ import annotations

import math
import re
import shutil
import subprocess
from pathlib import Path
from typing import Callable

from .config import AppConfig, UpsConfig
from .state_store import StateStore
from dataclasses import replace
from .ups_nut import NutReadError, read_ups
from .ups_control import resolve_nut_command_access
from .ups_policy_preflight import read_policy_preflight
from .ups_nut_identity import resolve_ups_config
from .ups_nut_settings import configured_values, read_files, sections

USB_VENDOR_IDS = frozenset({"0764", "051d", "0463", "09ae", "0d9f", "0665", "06da"})
USB_HINT = re.compile(
    r"ups|uninterruptible|cyberpower|cyber power|apc|eaton|mge|"
    r"powerwalker|powercom|tripp.lite|riello|voltronic|ippon",
    re.IGNORECASE,
)


def usb_ups_devices(root: Path = Path("/sys/bus/usb/devices")) -> list[dict[str, str]]:
    devices: list[dict[str, str]] = []
    if not root.is_dir():
        return devices
    for path in sorted(root.iterdir()):
        if not path.is_dir():
            continue
        try:
            def field(name: str) -> str:
                item = path / name
                return item.read_text(encoding="utf-8").strip() if item.is_file() else ""
            vid, pid = field("idVendor").lower(), field("idProduct").lower()
            if not re.fullmatch(r"[0-9a-f]{4}", vid) or not re.fullmatch(r"[0-9a-f]{4}", pid):
                continue
            maker, model = field("manufacturer"), field("product")
            if vid not in USB_VENDOR_IDS and not USB_HINT.search(f"{maker} {model}"):
                continue
            bus, dev = field("busnum"), field("devnum")
            devices.append({
                "vendor": maker[:80], "model": model[:100], "serial": field("serial")[:100],
                "vid": vid, "pid": pid,
                "bus": f"{int(bus):03d}" if bus.isdecimal() else "",
                "device": f"{int(dev):03d}" if dev.isdecimal() else "",
                "sysfs": path.name,
            })
        except (OSError, ValueError):
            continue
    return devices[:8]


def service_status(unit: str, *, runner: Callable = subprocess.run) -> str:
    try:
        result = runner(["systemctl", "is-active", unit], capture_output=True,
                        text=True, check=False, timeout=3)
        value = (result.stdout or "").strip().lower()
        return value if value in {"active", "inactive", "failed", "activating"} else "unknown"
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"


def _has_nut(*, which: Callable = shutil.which) -> bool:
    return bool(which("upsc") and which("upsd"))


def _managed_source(config: AppConfig, nut_dir: Path) -> bool:
    """Identify the local USB diagnostic path."""
    if config.ups.host not in ("127.0.0.1", "localhost"):
        return False
    path = nut_dir / "ups.conf"
    try:
        content = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return True
    except OSError:
        return False
    active = "\n".join(line.split("#", 1)[0] for line in content.splitlines())
    if re.search(r"^\s*driver\s*=\s*[\"']?(?:snmp-ups|netxml-ups|powerman-pdu)\b", active, re.I | re.M):
        return False
    return True


def _configured_name(config: AppConfig, state_dir: Path, nut_dir: Path) -> str:
    selected = StateStore(state_dir / "ups_selection.json").load().get("selected_name")
    if isinstance(selected, str) and re.fullmatch(r"[A-Za-z0-9_.-]+", selected):
        return selected
    if config.ups.enabled or config.ups.host not in {"127.0.0.1", "localhost", "::1"}:
        return config.ups.name
    try:
        text = (nut_dir / "ups.conf").read_text(encoding="utf-8")
    except OSError:
        return config.ups.name
    names = re.findall(r"^\s*\[([a-zA-Z0-9_.-]+)\]", text, re.M)
    return names[0] if len(names) == 1 else config.ups.name


def _passive_preflight(config: UpsConfig, *, ups_reader=read_ups,
                       nut_dir=Path("/etc/nut"), runner=subprocess.run):
    return read_policy_preflight(config, ups_reader=ups_reader, require_guest_budget=False,
                                 runner=runner, upsmon_path=nut_dir / "upsmon.conf",
                                 upsd_users_path=nut_dir / "upsd.users",
                                 ups_conf_path=nut_dir / "ups.conf",
                                 upssched_path=nut_dir / "upssched.conf")


def setup_snapshot(
    config: AppConfig,
    *,
    state_dir: Path,
    sysfs_root: Path = Path("/sys/bus/usb/devices"),
    nut_dir: Path = Path("/etc/nut"),
    which: Callable = shutil.which,
    runner: Callable = subprocess.run,
    preflight: Callable = _passive_preflight,
    ups_reader: Callable = read_ups,
) -> dict[str, object]:
    config = replace(config, ups=resolve_ups_config(config.ups, nut_dir / "upsmon.conf"))
    secondary = config.ups.nut_role == "secondary"
    usb = [] if secondary else usb_ups_devices(sysfs_root)
    name = config.ups.name if secondary else _configured_name(config, state_dir, nut_dir)
    installed = bool(which("upsc") and which("upsmon")) if secondary else _has_nut(which=which)
    client_available = bool(which("upsc"))
    can_manage = not secondary and _managed_source(config, nut_dir)
    driver_reported = ""
    ups_online = False
    observed = None
    if client_available:
        try:
            observed = ups_reader(replace(config.ups, enabled=True, name=name))
            driver_reported = observed.driver_name or ""
            ups_online = bool(observed.line_power)
        except Exception:
            pass
    unit_driver = service_status(f"nut-driver@{name}.service", runner=runner) if installed and not secondary else "missing"
    unit_server = service_status("nut-server.service", runner=runner) if installed and not secondary else "missing"
    unit_monitor = service_status("nut-monitor.service", runner=runner) if installed else "missing"
    checks: dict[str, bool] = {}
    issues: list[str] = []
    report = None
    if client_available:
        def observed_reader(_config):
            if observed is None:
                raise NutReadError("UPS telemetry unavailable")
            return observed
        try:
            options = {"ups_reader": observed_reader}
            if preflight is _passive_preflight:
                options.update(nut_dir=nut_dir, runner=runner)
            report = preflight(replace(config.ups, enabled=True, name=name), **options)
            checks = {c.key: c.ok for c in report.checks}
            issues = [c.detail for c in report.checks if not c.ok]
        except Exception:
            issues = ["Preflight UPS/NUT недоступен"]
    configured = {}
    if secondary or config.ups.host in {"127.0.0.1", "localhost"}:
        try:
            files = read_files(nut_dir)
            if secondary or sections(files["ups.conf"]).count(name) == 1:
                configured = configured_values(files, name)
        except (OSError, ValueError):
            issues.append("Конфигурация NUT не читается однозначно.")
    if secondary:
        configured["role"] = "SECONDARY"
    actual = {}
    if observed is not None:
        for key, attr in (("driver", "driver_name"), ("serial", "serial"),
                          ("offdelay", "ups_shutdown_delay_seconds"),
                          ("ondelay", "ups_start_delay_seconds")):
            value = getattr(observed, attr, None)
            actual[key] = value if not isinstance(value, float) or math.isfinite(value) else None
        raw = getattr(observed, "raw", {})
        for key in ("vendorid", "productid", "port"):
            actual[key] = raw.get("ups." + key) or raw.get("driver.parameter." + key)
    local_nut = config.ups.host.strip().casefold() in {"127.0.0.1", "localhost", "::1"}
    role_ok = checks.get("primary_role", False) and (
        not local_nut or all(checks.get(key, False) for key in
                            ("nut_primary_role", "monitor_identity", "credentials_consistent")))
    monitor_ok = checks.get("monitor_active", False)
    shutdown_ok = all(checks.get(key, False) for key in
                      ("shutdown_enabled", "powerdownflag_valid", "killpower_absent"))
    if secondary:
        role_ok = checks.get("monitor_identity", False)
        shutdown_ok = checks.get("shutdown_enabled", False) and checks.get("monitor_power", False)
    native_ready = bool(report and report.native_ready)
    trigger_ready = None if secondary else bool(report and report.ready)
    ready = native_ready
    selected = StateStore(state_dir / "ups_selection.json").load().get("selected_name")
    unconfigured = not selected and not config.ups.enabled and observed is None
    access = resolve_nut_command_access(replace(config.ups, name=name), nut_dir=nut_dir)
    status = {
        "telemetry_available": observed is not None,
        "native_ready": native_ready,
        "agent_commands_configured": access.configured,
        "agent_command_auth_source": access.source,
        "trigger_policy_ready": trigger_ready,
        "native_issues": [check.detail for check in report.native_checks if not check.ok] if report else [],
        "ready": bool(ready), "state": "ready" if ready else ("not_configured" if unconfigured else "blocked"),
        "transport": "netclient" if secondary else ("usb" if can_manage else "external"),
        "role": "secondary" if secondary else (str(configured.get("role") or "unknown").lower()),
        "usb": {"detected": len(usb) == 1, "count": len(usb), "devices": usb,
                "selected": usb[0] if len(usb) == 1 else None},
        "nut": {"installed": installed, "server": unit_server},
        "driver": {"selected": configured.get("driver") or driver_reported, "reported": driver_reported,
                   "service": unit_driver, "responding": bool(driver_reported)},
        "primary": {"ready": role_ok},
        "monitor": {"ready": monitor_ok, "service": unit_monitor},
        "shutdown": {"ready": shutdown_ok},
        "ups": {"name": name, "on_line": ups_online},
        "checks": checks, "issues": issues[:30],
        "configured": configured, "actual": actual,
    }
    return status
