from __future__ import annotations

import json
import platform
import re
import subprocess
import time
from dataclasses import asdict
from pathlib import Path
from datetime import datetime, timezone
from collections.abc import Callable
from typing import Mapping

from .app import CollectorSample
from .collectors.cooling import FanSnapshot, collect_fans, collect_ipmi_fans
from .collectors.cpu_power import CpuPackagePower
from .collectors.cpu import (
    CpuTimes,
    cpu_breakdown_percent,
    cpu_usage_percent,
    parse_lscpu,
    read_cpu_frequency,
    read_cpu_temperature,
    read_cpu_times,
    read_throttle_counters,
    thermal_throttling_active,
)
from .collectors.host import (build_hardware_identity, parse_pve_manager_version,
                              read_installed_pve_manager_version)
from .collectors.memory import collect_memory, collect_memory_inventory
from .pve_cache import read_pve_rrd, read_storage_config
from .state_store import StateStore
from .storage_diagnostics import StorageDiagnostics
from .fan_max_rpm import FanMaxRpmRegistry
from .fan_presence import FanPresenceTracker


def _run(argv: list[str], *, timeout: float = 20.0, check: bool = True) -> str:
    result = subprocess.run(
        argv,
        check=check,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return result.stdout


def _read(path: Path) -> str | None:
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return value or None


def _gib_from_kib(value: int) -> float:
    return round(value / (1024 * 1024), 2)


def _gib_from_bytes(value: float | None) -> float | None:
    if value is None:
        return None
    return round(value / (1024 ** 3), 2)


def _kib_from_bytes(value: float | None) -> int | None:
    if value is None:
        return None
    return int(value / 1024)


def boot_time_iso(epoch: int | float | None) -> str | None:
    if not isinstance(epoch, (int, float)) or isinstance(epoch, bool):
        return None
    try:
        return datetime.fromtimestamp(float(epoch), timezone.utc).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def parse_primary_ip(text: str) -> str | None:
    try:
        routes = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(routes, list):
        return None
    for route in routes:
        if not isinstance(route, Mapping):
            continue
        value = route.get("prefsrc")
        if isinstance(value, str) and value.strip():
            return value.strip()
        value = route.get("src")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


class ProductionCollectors:
    """PVE hardware collectors; Storage owns physical disk observations."""

    def __init__(
        self,
        *,
        node_name: str,
        disk_state_store: StateStore,
        topology=None,
        fan_state_store=None,
        fan_max_rpm_registry: FanMaxRpmRegistry | None = None,
        fan_refresh_requested: Callable[[], bool] | None = None,
        sys_root: Path = Path("/sys"),
        proc_root: Path = Path("/proc"),
        pve_root: Path = Path("/etc/pve"),
        now_epoch=time.time,
    ) -> None:
        self.node_name = node_name
        self.topology = topology
        self._storage_diagnostics = StorageDiagnostics(disk_state_store)
        self._fan_presence = FanPresenceTracker(state_store=fan_state_store)
        self._fan_max_rpm_registry = fan_max_rpm_registry
        self._fan_refresh_requested = fan_refresh_requested
        self._ipmi_fans: tuple[FanSnapshot, ...] = ()
        self._ipmi_next_read = 0.0
        self.sys_root = sys_root
        self.proc_root = proc_root
        self.pve_root = pve_root
        self.now_epoch = now_epoch
        self._cpu_previous: CpuTimes | None = None
        self._throttle_previous = None
        self._cpu_power = CpuPackagePower(sys_root)

    def host(self) -> CollectorSample:
        dmi_dir = self.sys_root / "class" / "dmi" / "id"
        values = {
            name: _read(dmi_dir / name)
            for name in (
                "sys_vendor",
                "product_name",
                "product_version",
                "board_vendor",
                "board_name",
                "board_version",
            )
        }
        hardware = build_hardware_identity(values)
        pve_version = read_installed_pve_manager_version()
        if pve_version is None:
            # Preserve the previous authoritative fallback on unusual installs.
            pve_version = parse_pve_manager_version(_run(["pveversion", "-v"], timeout=15))
        topology = parse_lscpu(_run(["lscpu"], timeout=10))
        try:
            memory_inventory = collect_memory_inventory()
        except Exception:
            memory_inventory = None
        uptime_seconds = None
        uptime_raw = _read(self.proc_root / "uptime")
        if uptime_raw:
            try:
                uptime_seconds = round(float(uptime_raw.split()[0]), 1)
            except (ValueError, IndexError):
                pass
        boot_time = None
        stat_raw = _read(self.proc_root / "stat")
        if stat_raw:
            match = re.search(r"(?m)^btime\s+(\d+)$", stat_raw)
            if match:
                boot_time = int(match.group(1))
        data = {
            "node_name": self.node_name,
            "hostname": platform.node(),
            "kernel_version": platform.release(),
            "proxmox_version": pve_version,
            "manufacturer": hardware.manufacturer,
            "model": hardware.model,
            "product_version": hardware.product_version,
            "board_vendor": hardware.board_vendor,
            "board_model": hardware.board_model,
            "board_version": hardware.board_version,
            "cpu": asdict(topology),
            "memory_inventory": asdict(memory_inventory) if memory_inventory is not None else None,
            "uptime_seconds": uptime_seconds,
            "boot_time_epoch": boot_time,
        }
        data["boot_time"] = boot_time_iso(data.get("boot_time_epoch"))

        primary_ip = None
        try:
            primary_ip = parse_primary_ip(
                _run(["ip", "-j", "route", "get", "1.1.1.1"], timeout=5)
            )
        except Exception:
            primary_ip = None
        data["primary_ip"] = primary_ip

        return CollectorSample(data=data)

    def cpu(self) -> CollectorSample:
        current_times = read_cpu_times(self.proc_root / "stat")
        usage = cpu_usage_percent(self._cpu_previous, current_times) if self._cpu_previous is not None else None
        breakdown = cpu_breakdown_percent(self._cpu_previous, current_times) if self._cpu_previous is not None else None
        self._cpu_previous = current_times
        temperature = read_cpu_temperature(self.sys_root)
        frequency = read_cpu_frequency(self.sys_root)
        package_power = self._cpu_power.sample()
        throttles = read_throttle_counters(self.sys_root)
        throttling = thermal_throttling_active(self._throttle_previous, throttles)
        self._throttle_previous = throttles
        data = {
            "usage_percent": usage,
            "breakdown": breakdown,
            "temperature_c": temperature,
            "package_power_w": package_power,
            "frequency": asdict(frequency),
            "throttling_active": throttling,
            "throttling": asdict(throttles),
        }
        return CollectorSample(data=data)

    def memory(self) -> CollectorSample:
        snapshot = collect_memory(self.proc_root / "meminfo")
        data = {
            **asdict(snapshot),
            "total_gib": _gib_from_kib(snapshot.total_kib),
            "used_gib": _gib_from_kib(snapshot.used_kib),
            "available_gib": _gib_from_kib(snapshot.available_kib),
            "swap_total_gib": _gib_from_kib(snapshot.swap_total_kib),
            "swap_used_gib": _gib_from_kib(snapshot.swap_used_kib),
        }
        return CollectorSample(data=data)

    def storage(self) -> CollectorSample:
        configured = read_storage_config(self.pve_root / "storage.cfg")
        runtime = read_pve_rrd(
            self.pve_root / ".rrd",
            node_name=self.node_name,
            now_epoch=self.now_epoch(),
        )
        data: dict[str, dict[str, object]] = {}
        for storage_id, config in configured.items():
            live = runtime.storages.get(storage_id)
            total = live.total if live is not None else None
            used = live.used if live is not None else None
            available = live.free if live is not None else None
            usage = live.usage_percent if live is not None else None
            backing = {
                key: config.options[key]
                for key in ("path", "vgname", "thinpool", "pool")
                if config.options.get(key)
            }
            item = {
                "name": storage_id,
                "storage_type": config.storage_type,
                "backing": backing,
                "status": "active" if live is not None else "inactive",
                "active": live is not None,
                "total_kib": _kib_from_bytes(total),
                "used_kib": _kib_from_bytes(used),
                "available_kib": _kib_from_bytes(available),
                "total_gib": _gib_from_bytes(total),
                "used_gib": _gib_from_bytes(used),
                "available_gib": _gib_from_bytes(available),
                "usage_percent": round(usage, 2) if usage is not None else None,
            }
            data[storage_id] = item
        return CollectorSample(data=data)

    def _read_ipmi_fans(self) -> tuple[FanSnapshot, ...]:
        now = time.monotonic()
        manual = self._fan_refresh_requested is not None and self._fan_refresh_requested()
        if not manual and now < self._ipmi_next_read:
            return self._ipmi_fans
        fans = collect_ipmi_fans()
        self._ipmi_fans = fans
        # Never confirm a new positive channel from two copies of one reading.
        # On missing/failed/zero-only IPMI data, keep the existing FAST retry.
        confirmed = self._fan_presence.confirmed_ids
        stable = any((fan.rpm or 0) > 0 for fan in fans) and all(
            fan.fan_id in confirmed or (fan.rpm or 0) <= 0 for fan in fans
        )
        self._ipmi_next_read = time.monotonic() + 60.0 if stable else 0.0
        return fans

    def fans(self) -> CollectorSample:
        raw = collect_fans(self.sys_root / "class" / "hwmon", ipmi_reader=self._read_ipmi_fans)
        presence = self._fan_presence.observe(raw)
        fan_items: dict[str, dict[str, object]] = {}
        for fan in presence.confirmed_fans:
            item: dict[str, object] = asdict(fan)
            item.update(
                self._fan_max_rpm_registry.presentation(fan)
                if self._fan_max_rpm_registry is not None
                else {"max_rpm": 0, "speed_percent": 0 if fan.rpm is not None else None}
            )
            fan_items[fan.fan_id] = item
        detected = presence.confirmed_count > 0
        data: dict[str, object] = {
            "detected": detected,
            "count": presence.confirmed_count,
            "candidate_count": presence.candidate_count,
            "confirmed_count": presence.confirmed_count,
            "unconfirmed_count": presence.unconfirmed_count,
            "candidate_ids": [fan.fan_id for fan in raw],
            "status": "Detected" if detected else "Not detected",
            **fan_items,
        }
        return CollectorSample(data=data)

    def update_storage(self):
        return self._storage_diagnostics.update()

    def smart(self) -> CollectorSample:
        return self._storage_diagnostics.smart_sample()

    def disk_temperature(self) -> CollectorSample:
        return self._storage_diagnostics.temperature_sample()

    def storage_diagnostics(self, storages=None):
        return self._storage_diagnostics.diagnostics_payload(storages)
