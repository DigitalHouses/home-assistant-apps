from __future__ import annotations

import json
import shlex
from collections import Counter
from pathlib import Path
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Mapping
from uuid import uuid4

from .app import CollectorSample
from .collectors.disks import stable_disk_id
from dh_lib_storage.smart import SmartSnapshot
from dh_lib_storage import LinuxSource, StorageMonitor, parse_smart
from .daily_disk_stats import DailyDiskStats, update_daily_stats
from .disk_health import evaluate_disk_health
from dh_lib_storage import DiskTemperatureReader, parse_smart_temperature
from .storage_diagnostics import StorageDiagnostics
from .fan_max_rpm import FanMaxRpmRegistry
from .fan_presence import FanPresenceTracker
from .production import ProductionCollectors, _checkpoint, _run
from .collectors.cooling import collect_fans
from .publish_policy import MetricValue

MISSING_CONFIRMATIONS = 3
# Preserve the persisted key for upgrades and pending unsafe-shutdown events.
PENDING_DISK_EVENTS_KEY = "pending_unsafe_shutdown_events"
DISK_EVENT_TYPES = ("disk_unsafe_shutdowns_increased", "disk_wearout_increased")


def wearout_growth_event(disk_id, snapshot, previous, *, source=None, observed_at=None):
    """Compare verified percentages from the same physical disk and metric source."""
    from math import isfinite

    if not disk_id.startswith(("wwn_", "serial_")) or not isinstance(previous, Mapping):
        return None
    current = _checkpoint(snapshot)
    old = previous.get("wear_used_percent")
    new = current.get("wear_used_percent")
    if (
        not current.get("wear_event_source")
        or previous.get("wear_event_source") != current.get("wear_event_source")
        or not isinstance(old, (int, float)) or isinstance(old, bool)
        or not isfinite(old) or old < 0
        or not isinstance(new, (int, float)) or new <= old
    ):
        return None
    event = {
        "schema_version": 2, "event_type": "disk_wearout_increased",
        "event_id": f"disk:{disk_id}:wear:{uuid4().hex}",
        "observed_at": observed_at or datetime.now(timezone.utc).isoformat(),
        "category": "disk", "severity": "critical" if new >= 90 else "warning" if new >= 70 else "info",
        "object_id": disk_id, "object_name": snapshot.model or snapshot.device_path or disk_id,
        "metric": "wear_used_percent", "previous_value": old, "current_value": new,
        "delta": new - old, "crossed_thresholds": [t for t in (70, 90) if old < t <= new],
        "disk_type": snapshot.disk_type, "device_path": snapshot.device_path,
        "detection_source": current["wear_event_source"],
    }
    for key in ("source_type", "source_guest_id", "source_guest_name"):
        if isinstance(source, Mapping) and source.get(key) is not None:
            event[key] = source[key]
    return event


def unsafe_shutdown_growth_event(
    disk_id: str,
    snapshot: SmartSnapshot,
    previous: Mapping[str, object] | None,
    *,
    source: Mapping[str, object] | None = None,
    observed_at: str | None = None,
) -> dict[str, object] | None:
    """Describe a SMART counter increase without assuming its physical cause.

    The persisted counter is authoritative. Initial discovery, unreadable values
    and counter resets only establish a baseline; they emit no event.
    """
    old = previous.get("unsafe_shutdowns") if isinstance(previous, Mapping) else None
    new = snapshot.unsafe_shutdowns
    if (
        not isinstance(old, int) or isinstance(old, bool)
        or not isinstance(new, int) or isinstance(new, bool)
        or old < 0 or new <= old
    ):
        return None
    result: dict[str, object] = {
        "schema_version": 2,
        "event_type": "disk_unsafe_shutdowns_increased",
        "event_id": f"disk:{disk_id}:unsafe_shutdowns:{new}:{uuid4().hex}",
        "observed_at": observed_at or datetime.now(timezone.utc).isoformat(),
        "category": "disk",
        "severity": "warning",
        "object_id": disk_id,
        "object_name": snapshot.model or snapshot.device_path or disk_id,
        "metric": "unsafe_shutdowns",
        "previous_value": old,
        "current_value": new,
        "delta": new - old,
        "disk_type": snapshot.disk_type,
        "device_path": snapshot.device_path,
        "cause": "unknown",
    }
    if isinstance(source, Mapping):
        for key in ("source_type", "source_guest_id", "source_guest_name"):
            if source.get(key) is not None:
                result[key] = source[key]
    return result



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


class GuestTemperatureBatchFormatError(ValueError):
    """A completed QGA result has invalid frame syntax."""


class ResilientProductionCollectors(ProductionCollectors):
    """Production collectors with isolated SMART health and disk temperature paths.

    An authoritative local/guest SMART scan may remove a disk only after three
    consecutive missing scans. A failed HEALTH SMART read keeps the last
    successful disk payload but marks only that disk unavailable. SLOW disk
    temperature reads reuse the persisted disk inventory and never run a full
    SMART inventory/health scan.
    """

    def __init__(
        self,
        *,
        node_name: str,
        disk_state_store,
        topology=None,
        fan_state_store=None,
        fan_max_rpm_registry: FanMaxRpmRegistry | None = None,
        manual_refresh_active=lambda: False,
        **kwargs,
    ) -> None:
        super().__init__(
            node_name=node_name,
            disk_state_store=disk_state_store,
            **kwargs,
        )
        self.topology = topology
        self._manual_refresh_active = manual_refresh_active
        self._disk_temperature_reader = DiskTemperatureReader(sys_root=self.sys_root)
        self._storage_source = LinuxSource(expected_mounts={"/": {"writable": True}})
        self._storage_diagnostics = StorageDiagnostics(
            StorageMonitor(disk_state_store.path.with_name("storage-diagnostics.json"),
                           normal_interval=3600), self._storage_source)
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

    def _guest_smart_read(self, source) -> str:
        command = f"smartctl -a -j {shlex.quote(source.device_path)}"
        guest_exec = getattr(self.topology, "guest_exec", None)
        if callable(guest_exec):
            return guest_exec(source.guest_id, command, timeout=30.0)

        outer_text = _run(
            [
                "qm", "guest", "exec", source.guest_id,
                "--", "/bin/sh", "-c", command,
            ],
            timeout=35,
        )
        outer = json.loads(outer_text)
        if not isinstance(outer, Mapping):
            raise ValueError("QEMU guest exec SMART result is not an object")
        exitcode = outer.get("exitcode")
        if not isinstance(exitcode, int) or isinstance(exitcode, bool) or exitcode != 0:
            raise ValueError(f"guest smartctl failed: exitcode={exitcode!r}")
        raw = outer.get("out-data")
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError("guest smartctl returned no data")
        return raw

    def _guest_temperature_read(self, guest_id: str, device_path: str) -> str:
        command = f"smartctl -A -j -n standby {shlex.quote(device_path)}"
        guest_exec = getattr(self.topology, "guest_exec", None)
        if callable(guest_exec):
            return guest_exec(guest_id, command, timeout=12.0)

        outer_text = _run(
            [
                "qm", "guest", "exec", guest_id,
                "--", "/bin/sh", "-c", command,
            ],
            timeout=15,
        )
        outer = json.loads(outer_text)
        if not isinstance(outer, Mapping):
            raise ValueError("QEMU guest exec temperature result is not an object")
        exitcode = outer.get("exitcode")
        if not isinstance(exitcode, int) or isinstance(exitcode, bool) or exitcode != 0:
            raise ValueError(f"guest smartctl temperature failed: exitcode={exitcode!r}")
        raw = outer.get("out-data")
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError("guest smartctl temperature returned no data")
        return raw

    def _guest_temperature_batch(self, guest_id: str, paths: list[str]) -> dict[str, str | Exception]:
        """One bounded synchronous QGA execution for several disks; preserve per-disk status."""
        if not 2 <= len(paths) <= 4 or any(not p.startswith("/dev/") for p in paths):
            raise ValueError("invalid guest temperature batch")
        commands = []
        for index, path in enumerate(paths):
            commands.append(
                f"printf '%s\\n' DH_TEMP_BEGIN_{index}; "
                f"smartctl -A -j -n standby {shlex.quote(path)}; "
                f"rc=$?; printf '\\nDH_TEMP_END_{index}:%s\\n' \"$rc\""
            )
        command = "; ".join(commands)
        timeout = 12 * len(paths)
        guest_exec = getattr(self.topology, "guest_exec", None)
        if callable(guest_exec):
            raw = guest_exec(guest_id, command, timeout=float(timeout))
        else:
            response = json.loads(_run(
                ["qm", "guest", "exec", guest_id, "--timeout", str(timeout),
                 "--", "/bin/sh", "-c", command], timeout=timeout + 3))
            if (not isinstance(response, Mapping) or type(response.get("exitcode")) is not int
                    or response["exitcode"] != 0 or response.get("out-truncated")):
                raise RuntimeError("guest temperature batch did not complete")
            raw = response.get("out-data")
        if not isinstance(raw, str):
            raise GuestTemperatureBatchFormatError("invalid guest temperature batch output")
        lines = iter(raw.splitlines())
        result: dict[str, str | Exception] = {}
        for index, path in enumerate(paths):
            first = next(lines, None)
            if first != f"DH_TEMP_BEGIN_{index}":
                raise GuestTemperatureBatchFormatError("missing guest temperature batch frame")
            frame = []
            marker = f"DH_TEMP_END_{index}:"
            for line in lines:
                if line.startswith(marker):
                    rc = line[len(marker):]
                    if not rc.isdigit():
                        raise GuestTemperatureBatchFormatError("invalid guest temperature exit status")
                    result[path] = ("\n".join(frame) if int(rc) == 0 else
                                    ValueError(f"guest smartctl temperature failed: exitcode={rc}"))
                    break
                frame.append(line)
            else:
                raise GuestTemperatureBatchFormatError("incomplete guest temperature batch frame")
        if any(line.strip() for line in lines):
            raise GuestTemperatureBatchFormatError("unexpected guest temperature batch output")
        return result

    @staticmethod
    def _daily_from_mapping(value: object) -> DailyDiskStats | None:
        if not isinstance(value, Mapping):
            return None
        try:
            return DailyDiskStats(**dict(value))
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _metrics_for_disk(
        disk_id: str,
        data: Mapping[str, object],
        snapshot: SmartSnapshot | None,
    ) -> dict[str, MetricValue]:
        result: dict[str, MetricValue] = {
            f"{disk_id}.available": _metric(bool(data.get("available")), "discrete")
        }
        if not data.get("available") or snapshot is None:
            return result

        health = data.get("health_state")
        if health is not None:
            result[f"{disk_id}.health"] = _metric(health, "discrete")

        for field in (
            "media_errors",
            "reallocated_sectors",
            "pending_sectors",
            "offline_uncorrectable",
            "uncorrectable_errors",
            "program_failures",
            "erase_failures",
            "runtime_bad_blocks",
            "unsafe_shutdowns",
        ):
            value = getattr(snapshot, field)
            if value is not None:
                result[f"{disk_id}.{field}"] = _metric(value, "counter")

        if snapshot.wear_used_percent is not None:
            result[f"{disk_id}.wear_used_percent"] = _metric(
                snapshot.wear_used_percent, "discrete"
            )
        return result

    def disk_temperature(self) -> CollectorSample:
        persisted = self.disk_state_store.load()
        inventory_raw = persisted.get("inventory", {})
        last_data_raw = persisted.get("last_data", {})
        inventory = dict(inventory_raw) if isinstance(inventory_raw, Mapping) else {}
        last_data = dict(last_data_raw) if isinstance(last_data_raw, Mapping) else {}

        # Group only current, accessible guest disks. Keep single-disk requests
        # unchanged and avoid storing temperature results beyond this scan.
        groups: dict[str, set[str]] = {}
        if self.topology is not None:
            for raw_id, item in inventory.items():
                prev = last_data.get(raw_id, last_data.get(str(raw_id)))
                if not isinstance(item, Mapping) or not isinstance(prev, Mapping):
                    continue
                if (item.get("source_type") or prev.get("source_type")) != "guest":
                    continue
                guest, path = prev.get("source_guest_id"), prev.get("source_device_path")
                if (isinstance(guest, str) and isinstance(path, str) and path.startswith("/dev/")
                        and self.topology.guest_status(guest) == "running"
                        and self.topology.qga_state(guest) == "available"):
                    groups.setdefault(guest, set()).add(path)
        batch_results: dict[tuple[str, str], str | Exception] = {}
        for guest, paths in groups.items():
            ordered = sorted(paths)
            for offset in range(0, len(ordered), 4):
                chunk = ordered[offset:offset + 4]
                if len(chunk) < 2:
                    continue
                try:
                    batch = self._guest_temperature_batch(guest, chunk)
                    batch_results.update({(guest, path): result for path, result in batch.items()})
                except GuestTemperatureBatchFormatError:
                    # A completed but incompatible output can safely use the
                    # previous per-disk reader.
                    pass
                except Exception as exc:
                    # A timeout may leave the guest process running. Never
                    # immediately retry the same devices after that failure.
                    batch_results.update({(guest, path): exc for path in chunk})

        output: dict[str, dict[str, object]] = {}
        metrics: dict[str, MetricValue] = {}
        for raw_disk_id, raw_inventory in sorted(inventory.items(), key=lambda item: str(item[0])):
            disk_id = str(raw_disk_id)
            if not isinstance(raw_inventory, Mapping):
                continue
            previous = last_data.get(raw_disk_id)
            if previous is None:
                previous = last_data.get(disk_id)
            previous = dict(previous) if isinstance(previous, Mapping) else {}

            source_type = raw_inventory.get("source_type") or previous.get("source_type")
            temperature: float | None = None
            source = "unavailable"
            error: str | None = None

            if source_type == "guest":
                guest_id = previous.get("source_guest_id")
                device_path = previous.get("source_device_path")
                if not isinstance(guest_id, str) or not isinstance(device_path, str):
                    error = "guest disk identity unavailable"
                elif self.topology is None:
                    error = "guest topology unavailable"
                elif self.topology.guest_status(guest_id) != "running":
                    error = f"guest VM {guest_id} is not running"
                elif self.topology.qga_state(guest_id) != "available":
                    error = f"QEMU Guest Agent for {guest_id} is unavailable"
                else:
                    try:
                        raw = batch_results.get((guest_id, device_path))
                        if isinstance(raw, Exception):
                            raise raw
                        if raw is None:
                            raw = self._guest_temperature_read(guest_id, device_path)
                        temperature = parse_smart_temperature(raw)
                        if temperature is not None:
                            source = "guest_smartctl"
                        else:
                            error = "guest SMART temperature unavailable"
                    except Exception as exc:
                        error = f"{type(exc).__name__}: {exc}"
            else:
                path = raw_inventory.get("path")
                if isinstance(path, str) and path.startswith("/"):
                    sample = self._disk_temperature_reader.read(path)
                    temperature = sample.temperature_c
                    source = sample.source
                    if temperature is None:
                        error = "disk temperature unavailable"
                else:
                    error = "disk path unavailable"

            data: dict[str, object] = {
                "disk_id": disk_id,
                "disk_type": previous.get("disk_type"),
                "model": previous.get("model"),
                "serial": previous.get("serial"),
                "device_path": previous.get("device_path"),
                "source_type": source_type or "host",
                "temperature_c": temperature,
                "source": source,
                "available": temperature is not None,
                "error": error,
            }
            if source_type == "guest":
                data.update(
                    {
                        "source_guest_id": previous.get("source_guest_id"),
                        "source_guest_name": previous.get("source_guest_name"),
                        "source_device_path": previous.get("source_device_path"),
                        "passthrough_hostpci": previous.get("passthrough_hostpci"),
                    }
                )
                # A QGA disk is known to live behind one or more PCI storage
                # controllers. Assert its physical PCI address only when the
                # native PVE topology identifies exactly one such controller.
                topology_snapshot = getattr(self.topology, "snapshot", None)
                matched = set()
                if topology_snapshot is not None:
                    keys = set(str(previous.get("passthrough_hostpci") or "").split(","))
                    for pci_address, assignment in topology_snapshot.pci.items():
                        if (
                            str(assignment.owner_id) == str(previous.get("source_guest_id"))
                            and assignment.device.config_key in keys
                            and assignment.device.pci_class.startswith("01")
                        ):
                            matched.add(pci_address)
                if len(matched) == 1:
                    data["passthrough_pci_address"] = matched.pop()
            output[disk_id] = data
            if temperature is not None:
                metrics[f"{disk_id}.temperature_c"] = _metric(
                    temperature, "temperature_c"
                )

        return CollectorSample(data=output, metrics=metrics)

    def smart(self) -> CollectorSample:
        entries = self._storage_source.scan_smart()
        scan_failed = entries is None
        entries = entries or ()
        # Only unambiguous local paths can be offered as library-owned
        # observations; explicit scan entries still retain their old entities.
        counts = Counter(Path(entry[0]).name for entry in entries)
        observations = {}
        persisted = self.disk_state_store.load()

        checkpoints_raw = persisted.get("checkpoints", {})
        daily_raw = persisted.get("daily", {})
        path_map_raw = persisted.get("path_map", {})
        inventory_raw = persisted.get("inventory", {})
        last_data_raw = persisted.get("last_data", {})
        missing_raw = persisted.get("missing_counts", {})

        checkpoints = dict(checkpoints_raw) if isinstance(checkpoints_raw, Mapping) else {}
        daily = dict(daily_raw) if isinstance(daily_raw, Mapping) else {}
        path_map = dict(path_map_raw) if isinstance(path_map_raw, Mapping) else {}
        inventory = dict(inventory_raw) if isinstance(inventory_raw, Mapping) else {}
        last_data = dict(last_data_raw) if isinstance(last_data_raw, Mapping) else {}
        missing_counts = dict(missing_raw) if isinstance(missing_raw, Mapping) else {}

        pending_raw = persisted.get(PENDING_DISK_EVENTS_KEY, [])
        pending_events = list(pending_raw) if isinstance(pending_raw, list) else []

        output: dict[str, dict[str, object]] = {}
        metrics: dict[str, MetricValue] = {}
        scan_paths: set[str] = set()
        present_ids: set[str] = set()

        def record_snapshot(
            snapshot: SmartSnapshot,
            source_key: str,
            source_attrs: Mapping[str, object] | None = None,
            *, facts=None,
        ) -> str:
            disk_id = stable_disk_id(
                wwn=snapshot.wwn,
                serial=snapshot.serial,
                path=snapshot.device_path,
                model=snapshot.model,
                size_bytes=snapshot.capacity_bytes,
            )
            prior = checkpoints.get(disk_id)
            prior = dict(prior) if isinstance(prior, Mapping) else None
            health = evaluate_disk_health(snapshot, prior, facts=facts)
            current_daily = self._daily_from_mapping(daily.get(disk_id))
            daily_stats, _completed = update_daily_stats(
                current_daily, snapshot, datetime.now().astimezone()
            )
            item: dict[str, object] = {
                **asdict(snapshot),
                "disk_id": disk_id,
                "available": True,
                "error": None,
                "health_state": health.state.value,
                "last_success_at": datetime.now(timezone.utc).isoformat(),
                "health_reasons": list(health.reasons),
                "recommendation": health.recommendation,
                "daily": asdict(daily_stats),
            }
            item.pop("wear_event_source", None)
            if source_attrs:
                item.update(dict(source_attrs))
            output[disk_id] = item
            metrics.update(self._metrics_for_disk(disk_id, item, snapshot))
            checkpoints[disk_id] = _checkpoint(snapshot)
            daily[disk_id] = asdict(daily_stats)
            path_map[source_key] = disk_id
            inventory[disk_id] = {
                "path": source_key,
                **({"source_type": source_attrs.get("source_type")} if source_attrs else {}),
            }
            event = unsafe_shutdown_growth_event(
                disk_id, snapshot, prior, source=source_attrs
            )
            if event is not None:
                pending_events.append(event)
            wear_event = wearout_growth_event(disk_id, snapshot, prior, source=source_attrs)
            if wear_event is not None:
                pending_events.append(wear_event)
            last_data[disk_id] = dict(item)
            missing_counts[disk_id] = 0
            present_ids.add(disk_id)
            return disk_id

        def mark_unavailable(source_key: str, error: str) -> None:
            disk_id = path_map.get(source_key)
            previous_item = last_data.get(disk_id) if isinstance(disk_id, str) else None
            if isinstance(disk_id, str) and isinstance(previous_item, Mapping):
                item = dict(previous_item)
                item["available"] = False
                item["error"] = error
                output[disk_id] = item
                metrics.update(self._metrics_for_disk(disk_id, item, None))
                missing_counts[disk_id] = 0
                present_ids.add(disk_id)

        if scan_failed:
            # Preserve registered entities, history and missing counters on
            # a failed scan, including the first scan after Agent restart.
            for path in tuple(path_map):
                if isinstance(path, str) and not path.startswith("guest:"):
                    scan_paths.add(path)
                    mark_unavailable(path, "SMART inventory unavailable")

        for entry in entries:
            device = entry[0]
            scan_paths.add(device)
            prior_id = path_map.get(device)
            try:
                observation = self._storage_source.observe_smart(entry)
                facts = observation.get("facts") or {}
                name = Path(device).name
                if counts[name] == 1:
                    observations[name] = observation
                projection = facts.get("projection")
                if projection is None:
                    raise ValueError(facts.get("reason", "SMART projection unavailable"))
                snapshot = SmartSnapshot(**projection)
                disk_id = record_snapshot(snapshot, device, facts=facts)
                if isinstance(prior_id, str) and prior_id != disk_id:
                    path_map = {
                        key: value for key, value in path_map.items()
                        if value != prior_id or key == device
                    }
            except Exception as exc:
                mark_unavailable(device, f"{type(exc).__name__}: {exc}")

        if self.topology is not None:
            try:
                guest_sources = tuple(self.topology.vm_storage_sources())
            except Exception:
                # Discovery failure is not evidence that a passthrough disk
                # was disconnected or its PCI assignment removed.
                guest_sources = ()
                for prior_key in tuple(path_map):
                    if isinstance(prior_key, str) and prior_key.startswith("guest:"):
                        scan_paths.add(prior_key)
                        mark_unavailable(prior_key, "guest storage inventory temporarily unavailable")
            for source in guest_sources:
                source_key = f"guest:{source.guest_id}:{source.device_path}"
                scan_paths.add(source_key)
                status = self.topology.guest_status(source.guest_id)
                qga = self.topology.qga_state(source.guest_id)
                if status != "running":
                    mark_unavailable(source_key, f"guest VM {source.guest_id} is {status}")
                    continue
                if qga != "available":
                    mark_unavailable(source_key, f"QEMU Guest Agent is {qga}")
                    continue
                try:
                    raw = self._guest_smart_read(source)
                    facts = parse_smart(json.loads(raw), device_path=source.device_path)
                    projection = facts.get("projection")
                    if projection is None:
                        raise ValueError(facts.get("reason", "guest SMART projection unavailable"))
                    snapshot = SmartSnapshot(**projection)
                    record_snapshot(
                        snapshot,
                        source_key,
                        {
                            "source_type": "guest",
                            "source_guest_id": source.guest_id,
                            "source_guest_name": source.guest_name,
                            "source_device_path": source.device_path,
                            "passthrough_hostpci": source.passthrough_hostpci,
                        },
                        facts=facts,
                    )
                except Exception as exc:
                    mark_unavailable(source_key, f"{type(exc).__name__}: {exc}")

        for disk_id, raw_inventory in list(inventory.items()):
            if disk_id in present_ids:
                continue
            path = None
            if isinstance(raw_inventory, Mapping):
                raw_path = raw_inventory.get("path")
                if isinstance(raw_path, str):
                    path = raw_path

            if path is not None and path in scan_paths:
                continue

            # Native Proxmox PCI lookup is temporarily unavailable: do not
            # evict a formerly discovered passthrough disk just because its
            # owning VM cannot be resolved this cycle.
            if isinstance(path, str) and path.startswith("guest:") and self.topology is not None:
                errors_reader = getattr(self.topology, "pci_inventory_errors", None)
                errors = errors_reader() if callable(errors_reader) else {}
                guest_id = path.split(":", 2)[1]
                if isinstance(errors, Mapping) and ("_global" in errors or guest_id in errors):
                    mark_unavailable(path, "native PCI inventory unavailable")
                    continue

            count = int(missing_counts.get(disk_id, 0) or 0) + 1
            missing_counts[disk_id] = count
            if count < MISSING_CONFIRMATIONS:
                previous_item = last_data.get(disk_id)
                if isinstance(previous_item, Mapping):
                    item = dict(previous_item)
                    item["available"] = False
                    item["error"] = "disk missing from authoritative SMART inventory"
                    output[str(disk_id)] = item
                    metrics.update(
                        self._metrics_for_disk(str(disk_id), item, None)
                    )
                continue

            inventory.pop(disk_id, None)
            checkpoints.pop(disk_id, None)
            daily.pop(disk_id, None)
            last_data.pop(disk_id, None)
            missing_counts.pop(disk_id, None)
            path_map = {
                key: value for key, value in path_map.items() if value != disk_id
            }

        # Preserve all previous product state keys. The library reads only the
        # fresh local observations and never issues another full SMART command.
        persisted.update({
            "checkpoints": checkpoints, "daily": daily, "path_map": path_map,
            "inventory": inventory, "last_data": last_data,
            "missing_counts": missing_counts,
            PENDING_DISK_EVENTS_KEY: pending_events,
        })
        accepted = self._storage_diagnostics.collect(
            observations, persisted, pending_events,
            force=not self._manual_refresh_active(),
            ambiguous_names=sorted(name for name, count in counts.items() if count > 1),
        )
        self.disk_state_store.save(persisted)
        # Storage ACK follows the same durable product checkpoint/outbox save.
        self._storage_diagnostics.acknowledge(accepted)
        return CollectorSample(data=output, metrics=metrics)

    def storage_diagnostics(self):
        return self._storage_diagnostics.payload

    def mapping(self):
        result = dict(super().mapping())
        result["disk_temperature"] = self.disk_temperature
        result["smart"] = self.smart
        return result
