from __future__ import annotations

from math import isfinite

import json
import platform
import re
import subprocess
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from .app import CollectorSample
from .collectors.cooling import collect_fans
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
from .collectors.disks import stable_disk_id
from .collectors.host import (build_hardware_identity, parse_pve_manager_version,
                              read_installed_pve_manager_version)
from .collectors.memory import collect_memory, collect_memory_inventory
from .collectors.smart import SmartSnapshot, parse_smart_json
from .daily_disk_stats import DailyDiskStats, update_daily_stats
from .disk_health import evaluate_disk_health
from .publish_policy import MetricValue
from .pve_cache import read_pve_rrd, read_storage_config
from .state_store import StateStore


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


def _metric(value: object, policy: str) -> MetricValue:
    return MetricValue(value=value, policy=policy)


def _checkpoint(snapshot: SmartSnapshot) -> dict[str, int | float | str]:
    names = (
        "media_errors",
        "reallocated_sectors",
        "pending_sectors",
        "offline_uncorrectable",
        "uncorrectable_errors",
        "program_failures",
        "erase_failures",
        "runtime_bad_blocks",
        "unsafe_shutdowns",
    )
    result: dict[str, int | float | str] = {}
    for name in names:
        value = getattr(snapshot, name)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            result[name] = value
    wear = snapshot.wear_used_percent
    if (
        snapshot.wear_event_source and snapshot.smart_available
        and snapshot.disk_type in ("SSD", "NVMe")
        and isinstance(wear, (int, float)) and not isinstance(wear, bool)
        and isfinite(wear) and wear >= 0
        and (snapshot.wear_event_source == "nvme_percentage_used" or wear <= 100)
    ):
        result["wear_used_percent"] = wear
        result["wear_event_source"] = snapshot.wear_event_source
    return result


class ProductionCollectors:
    def __init__(
        self,
        *,
        node_name: str,
        disk_state_store: StateStore,
        sys_root: Path = Path("/sys"),
        proc_root: Path = Path("/proc"),
        pve_root: Path = Path("/etc/pve"),
        now_epoch=time.time,
    ) -> None:
        self.node_name = node_name
        self.disk_state_store = disk_state_store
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
        fingerprint = (
            data["proxmox_version"], data["kernel_version"], data["manufacturer"],
            data["model"], topology.model, topology.cores, topology.threads,
        )
        return CollectorSample(data=data, metrics={"inventory": _metric(repr(fingerprint), "discrete")})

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
        metrics = {"throttling_active": _metric(throttling, "discrete")}
        if usage is not None:
            metrics["usage_percent"] = _metric(usage, "cpu_percent")
        if temperature is not None:
            metrics["temperature_c"] = _metric(temperature, "temperature_c")
        if package_power is not None:
            metrics["package_power_w"] = _metric(package_power, "power_w")
        if frequency.average_mhz is not None:
            metrics["frequency_mhz"] = _metric(frequency.average_mhz, "frequency_mhz")
        return CollectorSample(data=data, metrics=metrics)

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
        return CollectorSample(
            data=data,
            metrics={
                "usage_percent": _metric(snapshot.usage_percent, "memory_percent"),
                "swap_usage_percent": _metric(snapshot.swap_usage_percent, "memory_percent"),
            },
        )

    def storage(self) -> CollectorSample:
        configured = read_storage_config(self.pve_root / "storage.cfg")
        runtime = read_pve_rrd(
            self.pve_root / ".rrd",
            node_name=self.node_name,
            now_epoch=self.now_epoch(),
        )
        data: dict[str, dict[str, object]] = {}
        metrics: dict[str, MetricValue] = {}
        for storage_id, config in configured.items():
            live = runtime.storages.get(storage_id)
            total = live.total if live is not None else None
            used = live.used if live is not None else None
            available = live.free if live is not None else None
            usage = live.usage_percent if live is not None else None
            item = {
                "name": storage_id,
                "storage_type": config.storage_type,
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
            if usage is not None:
                metrics[f"{storage_id}.usage_percent"] = _metric(round(usage, 2), "storage_percent")
        return CollectorSample(data=data, metrics=metrics)

    @staticmethod
    def _smart_scan_entries(text: str) -> tuple[tuple[str, ...], ...]:
        result = []
        for raw in text.splitlines():
            command = raw.split("#", 1)[0].strip()
            if not command:
                continue
            parts = command.split()
            if parts and parts[0].startswith("/dev/"):
                result.append(tuple(parts))
        return tuple(result)

    def smart(self) -> CollectorSample:
        scan = _run(["smartctl", "--scan-open"], timeout=20, check=False)
        entries = self._smart_scan_entries(scan)
        persisted = self.disk_state_store.load()
        previous = persisted.get("checkpoints", {})
        daily_raw = persisted.get("daily", {})
        previous = previous if isinstance(previous, dict) else {}
        daily_raw = daily_raw if isinstance(daily_raw, dict) else {}
        data = {}
        metrics = {}
        checkpoints = {}
        daily_next = {}
        for entry in entries:
            device = entry[0]
            raw = _run(["smartctl", "-a", "-j", *entry], timeout=25)
            snap = parse_smart_json(json.loads(raw), device)
            disk_id = stable_disk_id(
                wwn=snap.wwn, serial=snap.serial, path=device,
                model=snap.model, size_bytes=snap.capacity_bytes,
            )
            prior = previous.get(disk_id)
            prior = prior if isinstance(prior, dict) else None
            health = evaluate_disk_health(snap, prior)
            current_daily = None
            item = daily_raw.get(disk_id)
            if isinstance(item, dict):
                try:
                    current_daily = DailyDiskStats(**item)
                except TypeError:
                    current_daily = None
            daily, _completed = update_daily_stats(current_daily, snap, datetime.now().astimezone())
            data[disk_id] = {
                **asdict(snap),
                "disk_id": disk_id,
                "health_state": health.state.value,
                "health_reasons": list(health.reasons),
                "recommendation": health.recommendation,
                "daily": asdict(daily),
            }
            data[disk_id].pop("wear_event_source", None)
            metrics[f"{disk_id}.health"] = _metric(health.state.value, "discrete")
            for field in (
                "media_errors", "reallocated_sectors", "pending_sectors",
                "offline_uncorrectable", "uncorrectable_errors", "program_failures",
                "erase_failures", "runtime_bad_blocks", "unsafe_shutdowns",
            ):
                value = getattr(snap, field)
                if value is not None:
                    metrics[f"{disk_id}.{field}"] = _metric(value, "counter")
            if snap.temperature_c is not None:
                metrics[f"{disk_id}.temperature_c"] = _metric(snap.temperature_c, "temperature_c")
            if snap.wear_used_percent is not None:
                metrics[f"{disk_id}.wear_used_percent"] = _metric(snap.wear_used_percent, "discrete")
            checkpoints[disk_id] = _checkpoint(snap)
            daily_next[disk_id] = asdict(daily)
        self.disk_state_store.save({"checkpoints": checkpoints, "daily": daily_next})
        return CollectorSample(data=data, metrics=metrics)

    def gpu(self) -> CollectorSample:
        # GPU inventory/ownership belongs to STATIC topology. The base collector
        # intentionally fails closed so it cannot resurrect legacy lspci/qm/pct
        # polling if instantiated without the guest-aware topology layer.
        return CollectorSample(data={}, metrics={})

    def fans(self) -> CollectorSample:
        fans = collect_fans(self.sys_root / "class" / "hwmon")
        data = {fan.fan_id: asdict(fan) for fan in fans}
        metrics = {
            f"{fan.fan_id}.rpm": _metric(fan.rpm, "fan_rpm")
            for fan in fans if fan.rpm is not None
        }
        return CollectorSample(data=data, metrics=metrics)

    def mapping(self):
        return {
            "host": self.host,
            "cpu": self.cpu,
            "memory": self.memory,
            "storage": self.storage,
            "smart": self.smart,
            "gpu": self.gpu,
            "fans": self.fans,
        }
