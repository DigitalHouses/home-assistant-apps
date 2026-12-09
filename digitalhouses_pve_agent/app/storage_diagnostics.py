"""Product projection and delivery of shared, hourly Storage observations."""
from datetime import datetime, timezone
import logging

from .collectors.disks import stable_disk_id

_LOG = logging.getLogger(__name__)
# The existing per-disk health/SMART/legacy growth contracts own these
# observations. Thin data utilization stays in the existing PVE capacity UI;
# metadata and integrity events are new. Never send a second alarm for them.
_LEGACY_CODES = frozenset({
    "smart_failed", "unsafe_shutdown_growth", "storage_wearout",
    "storage_media_errors", "nvme_critical_warning", "thin_data_percent",
})
_ACCEPTED_KEY = "storage_accepted_event_ids"


def _event_summary(event):
    return {k: event[k] for k in (
        "event_id", "object_id", "layer", "code", "severity", "confidence",
        "impact", "action", "condition", "lifecycle", "sources",
        "timestamp", "last_seen", "last_occurrence", "related_event_ids",
    ) if k in event}


def _iso(stamp):
    return datetime.fromtimestamp(stamp, timezone.utc).isoformat() if stamp is not None else None


class StorageDiagnostics:
    """No scheduler, transport or second disk read. One owner: SMART cycle."""

    def __init__(self, monitor, source):
        self.monitor = monitor
        self.source = source
        self.payload = {"status": "UNKNOWN", "active": [], "collected_at": None}

    def unavailable(self, reason):
        # Keep last-known incident facts, explicitly not a fresh observation.
        self.payload = {**self.payload, "status": "UNKNOWN", "reason": reason}

    def collect(self, observations, persisted, pending, *, force=True, ambiguous_names=()):
        try:
            # Use the original PVE identity for display and keep the library's
            # controller identity distinct. Do not collapse namespace entities.
            by_id = {}
            for obs in observations.values():
                facts = obs.get("facts") or {}
                p = facts.get("projection") or {}
                obj = facts.get("id")
                if obj and p:
                    disk_id = stable_disk_id(wwn=p.get("wwn"), serial=p.get("serial"),
                                             path=p["device_path"], model=p.get("model"),
                                             size_bytes=p.get("capacity_bytes"))
                    by_id.setdefault(obj, set()).add(disk_id)
            # Normal PVE schedule remains authoritative. Manual refresh uses
            # Storage's existing cache rather than repeating logical/journal I/O.
            previous = self.monitor.cached
            snap = self.monitor.tick(self.source, force=force,
                                     smart_reports=observations, capacity=False)
            self.monitor.drain_events()  # durable pending_events is authoritative
            if not snap or snap.get("status") != "ok":
                self.unavailable((snap or {}).get("reason") or "Storage observation unavailable")
            elif snap is not previous:
                # Never mix a cached report with fresh device identity or
                # advertise cached evidence as a new collection.
                disks = {}
                for facts in snap.get("smart_facts", []):
                    for disk_id in sorted(by_id.get(facts.get("id"), ())):
                        disks[disk_id] = {k: facts[k] for k in (
                            "status", "counters", "deltas", "wear_used_percent", "wear_source",
                        ) if k in facts}
                active = [_event_summary(e) for e in self.monitor.active_events()
                          if e["code"] not in _LEGACY_CODES]
                capabilities = snap.get("capabilities", {})
                details = dict(snap.get("capability_details", {}))
                if ambiguous_names:
                    details["smart"] = {**details.get("smart", {}),
                                        "ambiguous_scan_basenames": list(ambiguous_names)}
                gaps = any(v not in ("ok", "not_applicable") for v in capabilities.values())
                status = ("CRITICAL" if any(e["severity"] == "critical" for e in active)
                          else "WARNING" if active else "UNKNOWN" if gaps else "OK")
                self.payload = {
                    "status": status, "collected_at": _iso(snap.get("collected_at")),
                    "capabilities": capabilities, "capability_details": details,
                    "technologies": snap.get("technologies", []),
                    "unattributed_kernel_count": snap.get("unattributed_kernel_count", 0),
                    "active": active, "smart": disks,
                    "zfs": [{k: p.get(k) for k in ("name", "health", "redundancy",
                                                   "data_error_state", "data_error_count", "scrub_clean",
                                                   "vdevs")} for p in snap.get("zfs", [])],
                    "lvm": [{k: p.get(k) for k in ("vg", "name", "data_percent", "metadata_percent", "health")}
                            for p in snap.get("lvm", [])],
                    "ext4": [{k: p.get(k) for k in ("device", "errors_count", "last_error", "delta")}
                             for p in snap.get("ext4", [])],
                    "read_only_mounts": [m["mountpoint"] for m in snap.get("mounts", [])
                                         if m["type"] in ("ext4", "xfs", "btrfs", "zfs") and m["read_only"]],
                }
            # Persist IDs only while the library still has the pending record:
            # if ACK fails after the product checkpoint, do not enqueue twice.
            events = self.monitor.pending_events()
            current = {e["event_id"] for e in events}
            accepted = (set(persisted.get(_ACCEPTED_KEY, [])) & current)
            queued = {e.get("event_id") for e in pending if isinstance(e, dict)}
            new_events = []
            for e in events:
                event_id = e["event_id"]
                if e["code"] not in _LEGACY_CODES and event_id not in accepted and event_id not in queued:
                    summary = _event_summary(e)
                    disk_ids = sorted(by_id.get(e["object_id"], ()))
                    new_events.append({
                        "schema_version": 2, "event_type": "storage_diagnostic",
                        "event_id": event_id, "observed_at": _iso(e["timestamp"]),
                        "category": "storage", "severity": e["severity"],
                        "object_id": disk_ids[0] if len(disk_ids) == 1 else e["object_id"],
                        "storage": summary,
                    })
                # Existing legacy event/metric owner or durable queued handoff.
                accepted.add(event_id)
            pending.extend(new_events)
            if accepted:
                persisted[_ACCEPTED_KEY] = sorted(accepted)
            else:
                persisted.pop(_ACCEPTED_KEY, None)
            return sorted(accepted)
        except Exception:
            _LOG.exception("Storage diagnostics unavailable; existing SMART monitoring continues")
            self.unavailable("Storage diagnostics unavailable")
            return []

    def acknowledge(self, accepted):
        if accepted and not self.monitor.acknowledge(accepted):
            self.unavailable("Storage event checkpoint acknowledgement failed")
