from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Mapping

from .app import CollectorSample
from .storage_diagnostics import StorageDiagnostics
from .fan_max_rpm import FanMaxRpmRegistry
from .fan_presence import FanPresenceTracker
from .production import ProductionCollectors, _run
from .collectors.cooling import collect_fans
from .publish_policy import MetricValue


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


def _metric(value: object, policy: str) -> MetricValue:
    return MetricValue(value=value, policy=policy)


class ResilientProductionCollectors(ProductionCollectors):
    """PVE collectors; Storage owns the physical disk observations."""

    def __init__(
        self,
        *,
        node_name: str,
        disk_state_store,
        topology=None,
        fan_state_store=None,
        fan_max_rpm_registry: FanMaxRpmRegistry | None = None,
        **kwargs,
    ) -> None:
        super().__init__(
            node_name=node_name,
            disk_state_store=disk_state_store,
            **kwargs,
        )
        self.topology = topology
        self._storage_diagnostics = StorageDiagnostics(disk_state_store)
        self._fan_presence = FanPresenceTracker(state_store=fan_state_store)
        self._fan_max_rpm_registry = fan_max_rpm_registry

    def host(self) -> CollectorSample:
        sample = super().host()
        if not isinstance(sample.data, Mapping):
            return sample
        data = dict(sample.data)
        data["boot_time"] = boot_time_iso(data.get("boot_time_epoch"))

        primary_ip = None
        try:
            primary_ip = parse_primary_ip(
                _run(["ip", "-j", "route", "get", "1.1.1.1"], timeout=5)
            )
        except Exception:
            primary_ip = None
        data["primary_ip"] = primary_ip

        metrics = dict(sample.metrics)
        if data["boot_time"] is not None:
            metrics["boot_time"] = _metric(data["boot_time"], "discrete")
        if primary_ip is not None:
            metrics["primary_ip"] = _metric(primary_ip, "discrete")
        return CollectorSample(data=data, metrics=metrics)

    def fans(self) -> CollectorSample:
        raw = collect_fans(self.sys_root / "class" / "hwmon")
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
        metrics: dict[str, MetricValue] = {
            "detected": _metric(detected, "discrete"),
            "count": _metric(presence.confirmed_count, "discrete"),
            "candidate_count": _metric(presence.candidate_count, "discrete"),
            "confirmed_count": _metric(presence.confirmed_count, "discrete"),
            "unconfirmed_count": _metric(presence.unconfirmed_count, "discrete"),
        }
        for fan in presence.confirmed_fans:
            if fan.rpm is not None:
                metrics[f"{fan.fan_id}.rpm"] = _metric(fan.rpm, "fan_rpm")
            item = fan_items.get(fan.fan_id, {})
            speed = item.get("speed_percent")
            if isinstance(speed, int):
                metrics[f"{fan.fan_id}.speed_percent"] = _metric(
                    speed, "fan_percent"
                )
        return CollectorSample(data=data, metrics=metrics)

    def update_storage(self, *, smart, temperature, zfs):
        return self._storage_diagnostics.update(
            smart=smart, temperature=temperature, zfs=zfs)

    def smart(self) -> CollectorSample:
        return self._storage_diagnostics.smart_sample()

    def disk_temperature(self) -> CollectorSample:
        return self._storage_diagnostics.temperature_sample()

    def storage_diagnostics(self):
        return self._storage_diagnostics.payload

    def mapping(self):
        result = dict(super().mapping())
        result["disk_temperature"] = self.disk_temperature
        result["smart"] = self.smart
        return result
