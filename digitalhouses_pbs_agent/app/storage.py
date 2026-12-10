"""PBS scheduling, native capacity and projection of library-owned diagnostics."""
from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path

from dh_lib_storage import LinuxSource, StorageMonitor, local_filesystems, mountinfo, zfs_health

TEMPERATURE_SECONDS = 60
SMART_SECONDS = 3600
CAPACITY_SECONDS = 900


def overall(statuses):
    return next((s for s in ("CRITICAL", "UNAVAILABLE", "UNKNOWN", "DEGRADED") if s in statuses), "HEALTHY")


class StoragePoll:
    def __init__(self, state_dir):
        self.source = LinuxSource(expected_mounts={"/": {"writable": True}})
        self.monitor = StorageMonitor(state_dir / "storage-state.json", normal_interval=SMART_SECONDS)
        self.next_smart = self.next_temperature = self.next_capacity = 0.0
        self.snapshot = {}
        self.disks = []
        self.active = []
        self.datastore_config = {}
        self.datastores = []
        self.root_fs = {}
        self.filesystems = []

    def due(self, now):
        return min(self.next_smart, self.next_temperature, self.next_capacity) <= now

    def refresh(self, now, config, pbs, force=False):
        smart = now >= self.next_smart
        temperature = force or smart or now >= self.next_temperature
        capacity = force or now >= self.next_capacity
        if smart:
            self.next_smart = now + SMART_SECONDS
        if temperature:
            self.next_temperature = now + TEMPERATURE_SECONDS
        if capacity:
            self.next_capacity = now + CAPACITY_SECONDS
        # No blind full SMART on manual refresh. One library call; its cache
        # serves coincident acquisitions and already-due targeted work.
        self.snapshot = self.monitor.update(self.source, smart=smart, temperature=temperature,
                                            zfs=capacity) or {}
        if smart and self.snapshot.get("status") != "ok":
            self.next_smart = max(time.monotonic() + 30, self.monitor.next_due)
        self.active = self.monitor.active_events()
        if capacity:
            self._capacity(config, pbs, self.snapshot.get("mounts") if smart
                           and self.snapshot.get("status") == "ok"
                           and self.snapshot.get("mount_status") == "ok" else None)
        # Only the library-provided legacy disk ID is used for MQTT.
        rows = []
        for fact in self.snapshot.get("smart_facts", []):
            if not fact.get("disk_id"):
                continue
            projection = dict(fact.get("projection") or {})
            projection.pop("serial", None)
            projection.pop("wwn", None)
            health = fact.get("health") or {}
            stale = bool(fact.get("stale"))
            rows.append({**projection, "id": fact["disk_id"], "diagnostic_id": fact.get("id"),
                         "health": health.get("state", "UNKNOWN"),
                         "health_reasons": health.get("reasons") or ([fact["reason"]] if fact.get("reason") else []),
                         "stale": stale, "deltas": fact.get("deltas", {}),
                         "conditions": fact.get("conditions", {}),
                         "smart_collected_at": fact.get("smart_collected_at"),
                         "temperature_collected_at": fact.get("temperature_collected_at"),
                         "temperature_source": fact.get("temperature_source", "unavailable")})
        # An unavailable snapshot does not retire existing entities.
        if self.snapshot.get("status") == "ok":
            self.disks = rows
        else:
            self.disks = [{**r, "health": "UNKNOWN", "stale": True, "temperature_c": None,
                           "wear_used_percent": None, "health_reasons": [self.snapshot.get("reason") or "storage_unavailable"]}
                          for r in self.disks]
        return capacity

    def _capacity(self, config, pbs, mounts):
        from .collector import SourceError, _datastore_backend, _store_status
        paths = ["/"]
        for name in config.datastores:
            row = self.datastore_config.get(name, {})
            path = row.get("path")
            if _datastore_backend(row) == "LOCAL" and isinstance(path, str) and Path(path).is_absolute():
                paths.append(path)
        if mounts is None:
            try:
                mounts = mountinfo(Path("/proc/self/mountinfo").read_text())
            except OSError:
                mounts = []
        by_path = local_filesystems(paths, mounts=mounts) or {}
        by_mount = {m["mountpoint"]: m for m in mounts}
        for facts in by_path.values():
            if facts:
                m = by_mount.get(facts["mountpoint"], {})
                facts.update(fstype=m.get("type"), source=m.get("source"), read_only=m.get("read_only"))
        self.root_fs = by_path.get("/") or {"mountpoint": "/", "status": "UNAVAILABLE"}
        self.filesystems = list({f["device"]: f for f in by_path.values() if f}.values())
        self.datastores = []
        for name in config.datastores:
            backend = _datastore_backend(self.datastore_config.get(name, {}))
            try:
                info = _store_status(pbs, name, time.time())
                pct = info["used_percent"]
                info.update(backend=backend, health="CRITICAL" if pct >= config.critical_percent else
                            "DEGRADED" if pct >= config.warning_percent else "HEALTHY")
            except SourceError as exc:
                info = {"name": name, "status": "UNAVAILABLE", "health": "UNAVAILABLE",
                        "backend": backend, "error": str(exc)}
            self.datastores.append(info)

    def disk_payload(self):
        capabilities = self.snapshot.get("capabilities", {})
        smart = capabilities.get("smart")
        scan = {"ok": "AVAILABLE", "not_applicable": "NOT_APPLICABLE"}.get(smart, "UNKNOWN")
        return {"disks": self.disks, "disk_scan_status": scan,
                "storage_diagnostics": {k: self.snapshot.get(k) for k in
                 ("status", "reason", "capabilities", "capability_details", "smart_inventory",
                  "zfs_collected_at", "collected_at", "lvm", "ext4")}}

    def apply(self, native, config):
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
                                 "category": "storage", "severity": severity, "facts": {
                                     "datastore": store["name"], "used_percent": store["used_percent"],
                                     "available_bytes": store["available_bytes"],
                                     "threshold_percent": config.critical_percent if severity == "CRITICAL" else config.warning_percent}})
        zfs = zfs_health(self.snapshot)
        if zfs["status"] == "UNKNOWN" or self.snapshot.get("status") != "ok":
            statuses.append("UNKNOWN")
        # Aggregate product status only; never recalculate library Health or
        # generate common diagnostic incidents here.
        for event in self.active:
            severity = {"critical": "CRITICAL", "warning": "DEGRADED"}.get(event["severity"])
            if severity:
                statuses.append(severity)
                problems.append({"key": event["object_id"] + "|" + event["code"],
                                 "type": event["code"], "category": "storage",
                                 "severity": severity, "library": True, "facts": event})
        for disk in self.disks:
            severity = {"CRITICAL": "CRITICAL", "WARNING": "DEGRADED", "UNKNOWN": "UNKNOWN"}.get(disk["health"])
            if severity:
                statuses.append(severity)
                if severity != "UNKNOWN" and ("temperature" in disk["health_reasons"] or not any(e["object_id"] == disk.get("diagnostic_id") for e in self.active)):
                    problems.append({"key": disk["id"], "type": "disk_health", "category": "storage",
                                     "severity": severity, "library": True,
                                     "facts": {"disk": disk.get("device_path"), "model": disk.get("model"),
                                               "reasons": disk["health_reasons"]}})
        if self.disk_payload()["disk_scan_status"] == "UNKNOWN":
            statuses.append("UNKNOWN")
        return {**native, "datastores": [dict(s) for s in self.datastores],
                "root_fs": self.root_fs, "filesystems": self.filesystems, "zfs": zfs,
                **self.disk_payload(), "errors": errors, "problems": problems, "status": overall(statuses),
                "summary": {**native["summary"], "datastore_count": len(self.datastores),
                            "active_problems": len(problems)}}

    def deliver(self, publisher):
        # The library outbox is authoritative. Existing MQTT QoS1 acceptance
        # is the handoff boundary; never acknowledge unsuccessful publishes.
        if not publisher.connected:
            return
        pending = self.monitor.pending_events()
        for event in pending:
            # A threshold crossing and growth from the same SMART observation
            # share one notification, but both original event IDs are retained.
            if event["code"] == "wearout_growth" and any(
                e["code"] == "storage_wearout" and e["object_id"] == event["object_id"]
                and e["timestamp"] == event["timestamp"] for e in pending):
                continue
            ids = [event["event_id"]]
            payload = {**event, "schema_version": 1, "event_type": "storage_diagnostic",
                       "observed_at": datetime.fromtimestamp(event["timestamp"], timezone.utc).isoformat()}
            if event["code"] == "storage_wearout":
                growth = next((e for e in pending if e["code"] == "wearout_growth"
                               and e["object_id"] == event["object_id"]
                               and e["timestamp"] == event["timestamp"]), None)
                if growth:
                    ids.append(growth["event_id"])
                    payload["growth"] = growth
            if event["code"] == "zfs_degraded":
                payload.update(event_type="zfs_pool_recovered" if event["lifecycle"] == "recovered" else "zfs_pool_degraded",
                               pool=event["facts"].get("name"), zpool_state=event["facts"].get("health"))
            if not publisher.event("storage", payload):
                break
            if not self.monitor.acknowledge(ids):
                break
