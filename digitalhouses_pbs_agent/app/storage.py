"""Storage projections and due times for the existing PBS collection loop."""
from __future__ import annotations

import hashlib
import logging
import re
import time
from collections import Counter
from pathlib import Path

from dh_lib_storage import (
    DiskTemperatureReader, LinuxSource, classify_disk_health,
    local_filesystems, zfs_health,
)

LOG = logging.getLogger(__name__)
TEMPERATURE_SECONDS = 60
SMART_SECONDS = 3600
CAPACITY_SECONDS = 900


def _normalize(value: str) -> str:
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_"))


def stable_disk_id(*, wwn, serial, path, model, size_bytes):
    # Same identity precedence as PVE Agent; MQTT namespace belongs to PBS.
    if wwn and wwn.strip():
        return "wwn_" + _normalize(wwn)
    if serial and serial.strip():
        return "serial_" + _normalize(serial)
    seed = f"{model or ''}|{size_bytes or ''}|{path}"
    return "fallback_" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]


def _unknown_disk(row):
    return {
        **{key: row.get(key) for key in ("id", "device_path", "model", "disk_type", "capacity_bytes")},
        "smart_passed": None, "smart_available": False, "health": "UNKNOWN",
        "temperature_c": None, "temperature_source": "unavailable",
    }


class StoragePoll:
    """Called synchronously by main.run only; never starts a worker or timer."""
    def __init__(self):
        self.source = LinuxSource(expected_mounts={"/": {"writable": True}}, journal_fallback=False)
        self.temperature_reader = DiskTemperatureReader()
        self.next_smart = self.next_temperature = self.next_capacity = 0.0
        self.disks = {}
        self.smart_facts = {}
        self.scan_status = "UNKNOWN"
        self.datastore_config = {}
        self.datastores = []
        self.root_fs = {"mountpoint": "/", "status": "UNAVAILABLE"}
        self.filesystems = []
        self.zfs = {"status": "UNKNOWN", "pools": []}
        self.diagnostics = {}

    def due(self, now):
        return min(self.next_smart, self.next_temperature, self.next_capacity) <= now

    def refresh_disks(self, now, force=False):
        reports = {}
        if force or now >= self.next_smart:
            self.next_smart = now + SMART_SECONDS
            entries = self.source.scan_smart()
            if entries is None:
                self.scan_status = "UNKNOWN"
                self.disks = {entry: _unknown_disk(row) for entry, row in self.disks.items()}
                self.smart_facts = {}
            else:
                self.scan_status = "AVAILABLE"
                rows, observed, smart_facts = {}, {}, {}
                entries = tuple(dict.fromkeys(entries))
                basenames = Counter(Path(entry[0]).name for entry in entries)
                for entry in entries:
                    observation = self.source.observe_smart(entry)
                    facts = observation.get("facts") or {}
                    projection = facts.get("projection") or {}
                    path = entry[0]
                    previous = self.disks.get(entry, {})
                    if projection:
                        ident = stable_disk_id(
                            wwn=projection.get("wwn"), serial=projection.get("serial"),
                            path=path, model=projection.get("model"),
                            size_bytes=projection.get("capacity_bytes"),
                        )
                        baseline = previous if previous.get("id") == ident else None
                        health = self._health(facts, baseline, projection.get("temperature_c"))
                        smart_facts[entry] = (facts, baseline)
                        row = {**projection, "id": ident, "device_path": path,
                               "health": health["state"], "health_reasons": list(health["reasons"]),
                               "temperature_source": "smartctl" if projection.get("temperature_c") is not None else "unavailable"}
                        # Serial/WWN are used only for the local identity; omit raw fields.
                        row.pop("serial", None)
                        row.pop("wwn", None)
                    else:
                        ident = previous.get("id") or stable_disk_id(
                            wwn=None, serial=None, path=path, model=None, size_bytes=None)
                        row = _unknown_disk({**previous, "id": ident, "device_path": path})
                    rows[entry] = row
                    if basenames[Path(path).name] == 1:
                        observed[Path(path).name] = observation
                duplicates = Counter(row["id"] for row in rows.values())
                for entry, row in rows.items():
                    if duplicates[row["id"]] > 1:
                        row["id"] += "_" + hashlib.sha256(repr(entry).encode()).hexdigest()[:8]
                self.disks = rows
                self.smart_facts = smart_facts
                reports = observed
            # A full SMART read already returns temperature; do not run a second temperature read.
            self.next_temperature = time.monotonic() + TEMPERATURE_SECONDS
        elif now >= self.next_temperature:
            self.next_temperature = now + TEMPERATURE_SECONDS
            if self.scan_status == "AVAILABLE":
                temperatures = {}
                for entry, row in self.disks.items():
                    path = row["device_path"]
                    if path not in temperatures:
                        temperatures[path] = self.temperature_reader.read(path)
                    sample = temperatures[path]
                    row["temperature_c"] = sample.temperature_c
                    row["temperature_source"] = sample.source
                    if entry in self.smart_facts:
                        facts, baseline = self.smart_facts[entry]
                        health = self._health(facts, baseline, sample.temperature_c)
                        row["health"] = health["state"]
                        row["health_reasons"] = list(health["reasons"])
        return reports

    @staticmethod
    def _health(facts, baseline, temperature):
        projection = {**(facts.get("projection") or {}), "temperature_c": temperature}
        limits = {"HDD": (50, 60), "SSD": (70, 80), "NVME": (75, 85)}
        return classify_disk_health(
            {**facts, "projection": projection}, baseline,
            temperature_limits=limits.get(str(projection.get("disk_type") or "").upper()),
        )

    def disk_payload(self):
        return {"disks": [dict(row) for row in self.disks.values()],
                "disk_scan_status": self.scan_status, "storage_diagnostics": self.diagnostics}

    def refresh_capacity(self, now, config, pbs, reports, force=False):
        if not force and now < self.next_capacity:
            return False
        from .collector import SourceError, _datastore_backend, _store_status
        self.next_capacity = now + CAPACITY_SECONDS
        paths = ["/"]
        for name in config.datastores:
            row = self.datastore_config.get(name, {})
            path = row.get("path")
            if _datastore_backend(row) == "LOCAL" and isinstance(path, str) and Path(path).is_absolute():
                paths.append(path)
        by_path = local_filesystems(paths) or {}
        root = by_path.get("/")
        self.root_fs = dict(root) if root else {"mountpoint": "/", "status": "UNAVAILABLE"}
        by_device = {}
        for path, facts in by_path.items():
            if facts:
                by_device.setdefault(facts["device"], {**facts, "mountpoint": path})
        self.filesystems = list(by_device.values())
        mount_facts = {facts["mountpoint"]: facts for facts in by_path.values() if facts}
        try:
            # Same mount facts, no second statvfs or SMART read. No journal worker or new event stream.
            snapshot = self.source.collect(smart_reports=reports, capacity=mount_facts, journal=False)
            self.zfs = zfs_health(snapshot)
            self.diagnostics = {
                "capabilities": snapshot.get("capabilities", {}),
                "capability_details": snapshot.get("capability_details", {}),
                "ext4": snapshot.get("ext4", []),
                "lvm": snapshot.get("lvm", []),
            }
        except Exception:
            LOG.exception("Local storage diagnostics unavailable")
            self.zfs = {"status": "UNKNOWN", "pools": []}
            self.diagnostics = {}
        stores = []
        for name in config.datastores:
            backend = _datastore_backend(self.datastore_config.get(name, {}))
            try:
                info = _store_status(pbs, name, now)
                pct = info["used_percent"]
                info.update(backend=backend, health="CRITICAL" if pct >= config.critical_percent else
                            "DEGRADED" if pct >= config.warning_percent else "HEALTHY")
            except SourceError as exc:
                info = {"name": name, "status": "UNAVAILABLE", "health": "UNAVAILABLE",
                        "backend": backend, "error": str(exc)}
            stores.append(info)
        self.datastores = stores
        return True

    def apply(self, native, config):
        """Overlay fresh/cached storage onto the untouched PBS job sample."""
        result = dict(native)
        problems = list(native["problems"])
        errors = list(native["errors"])
        statuses = [native["status"]]
        for store in self.datastores:
            severity = store["health"]
            statuses.append(severity)
            if store.get("error"):
                errors.append(f"{store['name']}: {store['error']}")
            if severity in ("CRITICAL", "DEGRADED"):
                problems.append({"key": f"capacity:{store['name']}", "type": "disk_space_low",
                                 "category": "storage", "facts": {
                                     "datastore": store["name"], "used_percent": store["used_percent"],
                                     "available_bytes": store["available_bytes"],
                                     "threshold_percent": config.critical_percent if severity == "CRITICAL" else config.warning_percent}})
        if self.zfs["status"] == "DEGRADED":
            statuses.append("CRITICAL")
            for pool in self.zfs["pools"]:
                if pool["health"] != "ONLINE":
                    problems.append({"key": f"zfs:{pool['pool']}", "type": "zfs_pool_degraded",
                                     "category": "storage", "facts": {
                                         "pool": pool["pool"], "zpool_state": pool["health"]}})
        elif self.zfs["status"] == "UNKNOWN":
            statuses.append("UNKNOWN")
        result.update(
            datastores=[dict(store) for store in self.datastores], root_fs=self.root_fs,
            filesystems=self.filesystems, zfs=self.zfs,
            **self.disk_payload(), errors=errors, problems=problems,
            status=next((s for s in ("UNAVAILABLE", "UNKNOWN", "CRITICAL", "DEGRADED") if s in statuses), "HEALTHY"),
            summary={**native["summary"], "datastore_count": len(self.datastores), "active_problems": len(problems)},
        )
        return result
