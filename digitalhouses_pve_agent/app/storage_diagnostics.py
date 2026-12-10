"""PVE projection and durable MQTT handoff; acquisition and diagnosis belong to Storage."""
from dataclasses import asdict
from datetime import datetime, timezone
import logging

from dh_lib_storage import LinuxSource, StorageMonitor
from dh_lib_storage.smart import SmartSnapshot
from .app import CollectorSample
from .daily_disk_stats import DailyDiskStats, update_daily_stats
from .publish_policy import MetricValue

_LOG = logging.getLogger(__name__)
PENDING_DISK_EVENTS_KEY = "pending_unsafe_shutdown_events"
_ACCEPTED_KEY = "storage_accepted_event_ids"


def _iso(stamp):
    return datetime.fromtimestamp(stamp, timezone.utc).isoformat() if stamp is not None else None


def _event_summary(event):
    return {k: event[k] for k in (
        "event_id", "object_id", "layer", "code", "severity", "confidence",
        "impact", "action", "condition", "lifecycle", "sources",
        "timestamp", "last_seen", "last_occurrence", "related_event_ids",
    ) if k in event}


def _local_history(persisted):
    """Do not migrate guest facts or guest counter baselines."""
    inventory = persisted.get("inventory", {})
    return {k: v for k, v in persisted.get("last_data", {}).items()
            if isinstance(v, dict) and v.get("source_type") != "guest"
            and inventory.get(k, {}).get("source_type") != "guest"
            and not str(inventory.get(k, {}).get("path", "")).startswith("guest:")}


def _recommendation(health):
    """Translate library assessment for the existing PVE UI."""
    reasons = health.get("reasons", ())
    if health["state"] == "CRITICAL":
        if tuple(reasons) == ("temperature",):
            return "Проверить охлаждение диска"
        if tuple(reasons) == ("wearout",):
            return "Подготовить замену диска"
        return "Срочно проверить резервную копию и подготовить замену диска"
    if health["state"] == "WARNING":
        if "wearout" in reasons:
            return "Запланировать замену диска"
        if "unsafe_shutdown_growth" in reasons:
            return "Проверить питание сервера и корректность выключения"
        if tuple(reasons) == ("temperature",):
            return "Проверить охлаждение диска"
        return "Проверить SMART и наблюдать динамику показателей"
    return None


def _event_payload(event, disk_id, disk):
    """Map library events, not raw counters, to the existing product contract."""
    code = event["code"]
    facts = event.get("facts", {})
    result = {
        "schema_version": 2, "event_type": "storage_diagnostic",
        "event_id": event["event_id"], "observed_at": _iso(event["timestamp"]),
        "category": "storage", "severity": event["severity"],
        "object_id": disk_id or event["object_id"],
        "object_name": disk.get("model") or disk_id or event["object_id"],
        "storage": {**_event_summary(event), "facts": facts},
    }
    if code == "smart_failed":
        active = event["lifecycle"] != "recovered"
        result.update(event_type="disk_smart_failed" if active else "disk_smart_restored",
                      category="disk", metric="smart_passed", value=not active,
                      problem_id=f"disk_{result['object_id']}_smart",
                      current={"active": active, "value": not active,
                               "average": None, "threshold": None})
    elif code in ("unsafe_shutdown_growth", "wearout_growth"):
        wear = code == "wearout_growth"
        result.update(event_type="disk_wearout_increased" if wear else "disk_unsafe_shutdowns_increased",
                      category="disk", metric="wear_used_percent" if wear else "unsafe_shutdowns",
                      previous_value=facts.get("previous"), current_value=facts.get("current"),
                      delta=facts.get("delta"))
        if wear:
            result.update(crossed_thresholds=facts.get("thresholds_crossed", []),
                          detection_source=facts.get("source"))
        else:
            result["cause"] = "unknown"
    # Threshold wear incidents remain diagnostic facts; growth produces the
    # existing user notification, not a second notification for the same sample.
    if result["category"] == "disk":
        for key in ("disk_type", "device_path", "source_type", "health_reasons",
                    "temperature_c", "wear_used_percent", "media_errors",
                    "unsafe_shutdowns", "crc_errors"):
            if disk.get(key) is not None:
                result[key] = disk[key]
    return result


class StorageDiagnostics:
    def __init__(self, store):
        self.store = store
        self.source = LinuxSource(expected_mounts={"/": {"writable": True}})
        self.monitor = StorageMonitor(store.path.with_name("storage-diagnostics.json"),
                                      normal_interval=3600)
        self.payload = {"status": "UNKNOWN", "active": [], "collected_at": None}
        self.disks = {}
        self.facts = []
        self.snapshot = None
        self._migration_pending = True

    def _unavailable(self, reason):
        self.payload = {**self.payload, "status": "UNKNOWN", "reason": reason}
        self.disks = {k: {**v, "available": False, "error": reason,
                         "health_state": "UNKNOWN", "smart_problem": True if v.get("smart_problem") is True else None}
                      for k, v in self.disks.items()}

    def _project_disks(self, snapshot, persisted, smart, active):
        previous = self.disks
        output = {}
        by_id = {e["object_id"] for e in active if e["code"] == "smart_failed"}
        daily = persisted.get("daily", {}) if persisted is not None else {}
        for fact in snapshot.get("smart_facts", []):
            disk_id, projection = fact.get("disk_id"), fact.get("projection")
            if not disk_id or not projection:
                continue
            old = previous.get(disk_id, {})
            health = fact.get("health", {"state": "UNKNOWN", "reasons": [fact.get("reason", "smart_unavailable")]})
            valid = fact.get("status") == "ok" and bool(fact.get("id")) and not fact.get("stale")
            item = {**projection, "disk_id": disk_id, "source_type": "host",
                    "available": valid, "error": None if valid else fact.get("reason", "SMART unavailable"),
                    "health_state": health["state"], "health_reasons": list(health["reasons"]),
                    "storage_object_id": fact.get("id"),
                    "last_known_health": health["state"] if valid else old.get("last_known_health", old.get("health_state")),
                    "recommendation": _recommendation(health),
                    "last_success_at": _iso(fact.get("smart_collected_at")) if valid else old.get("last_success_at"),
                    "smart_problem": True if fact.get("id") in by_id else
                    ("smart_failed" in fact.get("conditions", {}) if valid and isinstance(fact.get("passed"), bool) else None)}
            item.pop("wear_event_source", None)
            if smart and valid:
                raw_daily = daily.get(disk_id)
                try:
                    current = DailyDiskStats(**raw_daily) if isinstance(raw_daily, dict) else None
                except (TypeError, ValueError):
                    current = None
                stats, _ = update_daily_stats(current, SmartSnapshot(**projection),
                                               datetime.fromtimestamp(fact["smart_collected_at"]).astimezone())
                daily[disk_id] = asdict(stats)
            item["daily"] = daily.get(disk_id, old.get("daily"))
            output[disk_id] = item
        # Preserve existing entities as unavailable when a scan/read fails,
        # never use their old readings as fresh evidence or recover a fault.
        failed_paths = {row["entry"][0] for row in snapshot.get("smart_inventory", [])
                        if row.get("entry") and row.get("status") != "ok"}
        for disk_id, old in previous.items():
            if disk_id not in output and (snapshot.get("smart_scan_failed")
                                          or old.get("device_path") in failed_paths):
                output[disk_id] = {**old, "available": False, "error": "SMART unavailable",
                                   "health_state": "UNKNOWN",
                                   "smart_problem": True if old.get("smart_problem") is True else None}
        if persisted is not None and smart:
            persisted["daily"] = daily
            # Keep history and legacy migration evidence; no new counter baseline.
            persisted.setdefault("last_data", {}).update(output)
        self.disks = output

    def _project_diagnostics(self, snap, active):
        if not snap or snap.get("status") != "ok":
            self.payload = {**self.payload, "status": "UNKNOWN",
                            "reason": (snap or {}).get("reason") or "Storage observation unavailable"}
            return
        capabilities = snap.get("capabilities", {})
        gaps = any(v not in ("ok", "not_applicable") for v in capabilities.values())
        self.payload = {
            "status": ("CRITICAL" if any(e["severity"] == "critical" for e in active)
                       else "WARNING" if active else "UNKNOWN" if gaps else "OK"),
            "collected_at": _iso(snap.get("collected_at")),
            "zfs_collected_at": _iso(snap.get("zfs_collected_at")),
            "capabilities": capabilities, "capability_details": snap.get("capability_details", {}),
            "technologies": snap.get("technologies", []),
            "unattributed_kernel_count": snap.get("unattributed_kernel_count", 0),
            "active": [_event_summary(e) for e in active],
            "smart": {f["disk_id"]: {k: f[k] for k in ("status", "counters", "deltas",
                       "wear_used_percent", "wear_source", "health", "stale") if k in f}
                      for f in snap.get("smart_facts", []) if f.get("disk_id")},
            "zfs": [{k: p.get(k) for k in ("name", "health", "redundancy", "data_error_state",
                     "data_error_count", "scrub_clean", "vdevs")} for p in snap.get("zfs", [])],
            "lvm": [{k: p.get(k) for k in ("vg", "name", "data_percent", "metadata_percent", "health")}
                    for p in snap.get("lvm", [])],
            "ext4": [{k: p.get(k) for k in ("device", "errors_count", "last_error", "delta")}
                     for p in snap.get("ext4", [])],
            "read_only_mounts": [m["mountpoint"] for m in snap.get("mounts", [])
                                 if m["type"] in ("ext4", "xfs", "btrfs", "zfs") and m["read_only"]],
        }

    def _handoff(self, events, persisted, smart):
        pending = persisted.get(PENDING_DISK_EVENTS_KEY, [])
        if not isinstance(pending, list):
            raise ValueError("invalid existing disk event queue")
        current = {e["event_id"] for e in events}
        accepted = set(persisted.get(_ACCEPTED_KEY, [])) & current
        queued = {e.get("event_id") for e in pending if isinstance(e, dict)}
        history = _local_history(persisted)
        by_id = {v["storage_object_id"]: k for k, v in history.items() if v.get("storage_object_id")}
        by_id.update({f["id"]: f["disk_id"] for f in self.facts if f.get("id") and f.get("disk_id")})
        added = False
        for event in events:
            event_id = event["event_id"]
            if event_id not in accepted and event_id not in queued:
                disk_id = by_id.get(event["object_id"])
                pending.append(_event_payload(event, disk_id, self.disks.get(disk_id, history.get(disk_id, {}))))
                added = True
            accepted.add(event_id)
        if smart or added or accepted != set(persisted.get(_ACCEPTED_KEY, [])):
            persisted[PENDING_DISK_EVENTS_KEY] = pending
            if accepted:
                persisted[_ACCEPTED_KEY] = sorted(accepted)
            else:
                persisted.pop(_ACCEPTED_KEY, None)
            self.store.save(persisted)
        if accepted and not self.monitor.acknowledge(accepted):
            self.payload = {**self.payload, "status": "UNKNOWN",
                            "reason": "Storage event checkpoint acknowledgement failed"}
        return bool(pending)

    def update(self, *, smart, temperature, zfs):
        """One call per existing due cycle. Returns projection/diagnostics/queue changes."""
        before = self.disks
        previous_payload = self.payload
        queued = False
        try:
            persisted = self.store.load() if smart else None
            legacy = None
            if smart and self._migration_pending:
                local = _local_history(persisted)
                if not self.disks:
                    self.disks = local
                legacy = {k: v for k, v in persisted.get("checkpoints", {}).items() if k in local}
            snap = self.monitor.update(self.source, smart=smart, temperature=temperature,
                                       zfs=zfs, legacy_checkpoints=legacy)
            events = self.monitor.pending_events()
            if snap and snap.get("status") == "ok":
                new_facts = snap.get("smart_facts", [])
                project = smart or new_facts is not self.facts or self.snapshot is None
                diagnostics = smart or zfs or bool(events) or self.payload.get("status") == "UNKNOWN"
                active = self.monitor.active_events() if project or diagnostics else []
                if project:
                    self._project_disks(snap, persisted, smart, active)
                self.facts = new_facts
                self.snapshot = snap
                if smart and not snap.get("smart_scan_failed"):
                    self._migration_pending = False
                if diagnostics:
                    self._project_diagnostics(snap, active)
            else:
                self._unavailable((snap or {}).get("reason") or "Storage observation unavailable")
                self.snapshot = None
            if events or smart:
                if persisted is None:
                    persisted = self.store.load()
                queued = self._handoff(events, persisted, smart)
        except Exception:
            _LOG.exception("Storage projection or durable handoff failed")
            self._unavailable("Storage projection or durable handoff failed")
            self.snapshot = None
        # A temperature-only change belongs to the existing telemetry route.
        # Publish the cached SMART status only when health/availability changes
        # or Storage reports a new full/targeted observation.
        status_keys = ("health_state", "health_reasons", "available", "error",
                       "last_success_at", "smart_problem")
        changed = before.keys() != self.disks.keys() or any(
            any(before[k].get(n) != v.get(n) for n in status_keys)
            for k, v in self.disks.items() if k in before)
        return changed, previous_payload != self.payload, queued

    def smart_sample(self):
        if self.snapshot is None and not self.disks:
            raise RuntimeError("Storage observation unavailable")
        metrics = {}
        for disk_id, item in self.disks.items():
            metrics[f"{disk_id}.available"] = MetricValue(bool(item.get("available")), "discrete")
            if not item.get("available"):
                continue
            metrics[f"{disk_id}.health"] = MetricValue(item["health_state"], "discrete")
            for key in ("media_errors", "reallocated_sectors", "pending_sectors",
                        "offline_uncorrectable", "uncorrectable_errors", "program_failures",
                        "erase_failures", "runtime_bad_blocks", "unsafe_shutdowns", "wear_used_percent"):
                if item.get(key) is not None:
                    metrics[f"{disk_id}.{key}"] = MetricValue(item[key], "discrete" if key == "wear_used_percent" else "counter")
        return CollectorSample(data=self.disks, metrics=metrics)

    def temperature_sample(self):
        if self.snapshot is None:
            raise RuntimeError("Storage observation unavailable")
        output, metrics = {}, {}
        for fact in self.facts:
            disk_id, projection = fact.get("disk_id"), fact.get("projection")
            if not disk_id or not projection:
                continue
            temperature = projection.get("temperature_c")
            output[disk_id] = {**{k: projection.get(k) for k in
                                 ("disk_type", "model", "serial", "device_path", "temperature_c")},
                               "disk_id": disk_id, "source_type": "host",
                               "source": fact.get("temperature_source"),
                               "temperature_collected_at": _iso(fact.get("temperature_collected_at")),
                               "available": temperature is not None,
                               "error": None if temperature is not None else "disk temperature unavailable"}
            if temperature is not None:
                metrics[f"{disk_id}.temperature_c"] = MetricValue(temperature, "temperature_c")
        return CollectorSample(data=output, metrics=metrics)
