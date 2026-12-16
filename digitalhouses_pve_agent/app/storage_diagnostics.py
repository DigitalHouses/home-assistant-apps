"""PVE projection and durable MQTT handoff; acquisition and diagnosis belong to Storage."""
from collections.abc import Mapping
from dataclasses import asdict
from datetime import datetime, timezone
import logging
import posixpath

from dh_lib_storage import LinuxSource, StorageMonitor
from dh_lib_storage.smart import SmartSnapshot
from .app import CollectorSample
from .daily_disk_stats import DailyDiskStats, update_daily_stats

_LOG = logging.getLogger(__name__)
PENDING_DISK_EVENTS_KEY = "pending_unsafe_shutdown_events"
_ACCEPTED_KEY = "storage_accepted_event_ids"


def _iso(stamp):
    return datetime.fromtimestamp(stamp, timezone.utc).isoformat() if stamp is not None else None


def _as_mapping(value):
    return value if isinstance(value, Mapping) else {}


def project_pve_storage_topology(snapshot, storages):
    """Join PVE storage IDs to verified Storage 0.7.0 logical objects.

    The full library snapshot is supplied by the existing Storage owner.
    This is a pure projection: no filesystem reads, commands or collection.
    """
    snapshot_available = isinstance(snapshot, Mapping)
    snapshot = _as_mapping(snapshot)
    topology = _as_mapping(snapshot.get("topology"))
    nodes = _as_mapping(topology.get("nodes"))
    raw_links = topology.get("links")
    links = raw_links if isinstance(raw_links, list) else []
    graph_status = str(topology.get("status") or "unknown")
    observation_status = str(snapshot.get("status") or "unknown")
    stale = (
        not snapshot_available
        or observation_status != "ok"
        or bool(topology.get("stale"))
        or graph_status in {"unknown", "stale"}
    )
    partial = not stale and graph_status != "ok"
    if graph_status == "unknown":
        projection_status = "unknown"
    elif stale:
        projection_status = "stale"
    elif partial:
        projection_status = "partial"
    else:
        projection_status = "ok"

    inventory_available = isinstance(storages, Mapping)
    storage_data = _as_mapping(storages)
    raw_mounts = snapshot.get("mounts")
    mounts = raw_mounts if isinstance(raw_mounts, list) else []
    raw_lvm = snapshot.get("lvm")
    lvm_facts = raw_lvm if isinstance(raw_lvm, list) else []

    diagnostic_nodes = {}
    filesystems_by_mm = {}
    for node_id, node in nodes.items():
        if not isinstance(node, Mapping):
            continue
        diagnostic_ids = node.get("diagnostic_ids")
        if isinstance(diagnostic_ids, (list, tuple, set)):
            for diagnostic_id in diagnostic_ids:
                if isinstance(diagnostic_id, str) and diagnostic_id:
                    diagnostic_nodes.setdefault(diagnostic_id, []).append((str(node_id), node))
        if node.get("kind") == "filesystem":
            major_minor = node.get("major_minor")
            if isinstance(major_minor, str) and major_minor:
                filesystems_by_mm.setdefault(major_minor, []).append(str(node_id))

    def diagnostic_target(diagnostic_id, kind):
        matches = [
            node_id for node_id, node in diagnostic_nodes.get(diagnostic_id, [])
            if node.get("kind") == kind
        ]
        if len(matches) == 1:
            return matches[0], None
        if len(matches) > 1:
            return None, "ambiguous"
        return None, "not_observed"

    def disk_ids_for_target(target_id):
        result = set()
        for link in links:
            if not isinstance(link, Mapping):
                continue
            if link.get("relation") != "backs" or link.get("to") != target_id:
                continue
            physical = nodes.get(link.get("from"))
            if not isinstance(physical, Mapping) or physical.get("kind") != "physical":
                continue
            diagnostic_ids = physical.get("diagnostic_ids")
            if isinstance(diagnostic_ids, (list, tuple, set)):
                result.update(
                    value for value in diagnostic_ids
                    if isinstance(value, str) and value.startswith("disk:")
                )
        return sorted(result)

    def mount_target(path):
        if not isinstance(path, str) or not path.startswith("/"):
            return None, "unmapped", "storage_path_unavailable", None
        target = posixpath.normpath(path)
        candidates = []
        for mount in mounts:
            if not isinstance(mount, Mapping):
                continue
            mountpoint = mount.get("mountpoint")
            if not isinstance(mountpoint, str) or not mountpoint.startswith("/"):
                continue
            mountpoint = posixpath.normpath(mountpoint)
            if (
                target == mountpoint
                or mountpoint == "/"
                or target.startswith(mountpoint.rstrip("/") + "/")
            ):
                candidates.append((len(mountpoint), mount))
        if not candidates:
            return None, "unmapped", "mount_not_observed", None
        longest = max(length for length, _ in candidates)
        best = [mount for length, mount in candidates if length == longest]
        if len(best) != 1:
            return None, "ambiguous", "mount_mapping_ambiguous", None

        mount = best[0]
        fs_type = str(mount.get("type") or "").lower()
        remote_mount_types = {
            "nfs", "nfs4", "cifs", "smb3", "fuse.sshfs",
            "fuse.glusterfs", "ceph", "cephfs", "glusterfs",
        }
        if fs_type in remote_mount_types:
            return None, "remote", "remote_mount_no_local_physical_owner", fs_type

        if fs_type == "zfs":
            source = mount.get("source")
            pool = str(source).split("/", 1)[0] if source else ""
            if not pool:
                return None, "unmapped", "zfs_pool_identity_unavailable", fs_type
            target_id, error = diagnostic_target("zpool:" + pool, "zfs_pool")
            if error == "ambiguous":
                return None, "ambiguous", "zfs_pool_mapping_ambiguous", fs_type
            if error:
                return None, "unmapped", "zfs_pool_not_observed", fs_type
            return target_id, "mapped", None, fs_type

        if fs_type in {"ext4", "xfs", "btrfs", "f2fs"}:
            major_minor = mount.get("major_minor")
            if not isinstance(major_minor, str) or not major_minor:
                return None, "unmapped", "filesystem_device_identity_unavailable", fs_type
            matches = filesystems_by_mm.get(major_minor, [])
            if len(matches) == 1:
                return matches[0], "mapped", None, fs_type
            if len(matches) > 1:
                return None, "ambiguous", "filesystem_mapping_ambiguous", fs_type
            return None, "unmapped", "filesystem_not_backed_by_verified_physical_disk", fs_type

        return None, "unmapped", "filesystem_type_not_in_compact_topology", fs_type

    def attach_target(item, target_id):
        disk_ids = disk_ids_for_target(target_id)
        if not disk_ids:
            item["reason"] = "physical_backing_not_verified"
            return
        item.update(
            status="mapped",
            target_id=target_id,
            disk_diagnostic_ids=disk_ids,
        )

    items = {}
    remote_storage_types = {
        "nfs", "nfs4", "cifs", "smb3", "pbs", "cephfs", "rbd",
        "iscsi", "iscsidirect", "glusterfs", "esxi",
    }
    for storage_id, raw in storage_data.items():
        if not isinstance(raw, Mapping):
            continue
        storage_type = str(raw.get("storage_type") or "unknown").lower()
        backing = _as_mapping(raw.get("backing"))
        item = {
            "storage_id": str(storage_id),
            "storage_type": storage_type,
            "active": raw.get("active"),
            "status": "unmapped",
            "target_id": None,
        }

        if storage_type in remote_storage_types:
            item.update(
                status="remote",
                reason="remote_storage_no_local_physical_owner",
            )
        elif stale:
            item.update(status="stale", reason="topology_stale_or_unavailable")
        elif storage_type == "dir":
            if snapshot.get("mount_status") != "ok":
                item["reason"] = "mount_inventory_unavailable"
            else:
                target_id, mapping_status, reason, filesystem_type = mount_target(backing.get("path"))
                if mapping_status == "remote":
                    item.update(status="remote", reason=reason)
                elif mapping_status != "mapped":
                    item.update(status=mapping_status, reason=reason)
                else:
                    attach_target(item, target_id)
                    item["filesystem_type"] = filesystem_type
        elif storage_type == "lvmthin":
            vgname = backing.get("vgname")
            thinpool = backing.get("thinpool")
            if not isinstance(vgname, str) or not isinstance(thinpool, str):
                item["reason"] = "lvm_thinpool_config_incomplete"
            else:
                matches = [
                    row for row in lvm_facts
                    if isinstance(row, Mapping)
                    and row.get("vg") == vgname
                    and row.get("name") == thinpool
                    and isinstance(row.get("id"), str)
                    and row.get("id")
                ]
                if len(matches) > 1:
                    item.update(status="ambiguous", reason="lvm_thinpool_mapping_ambiguous")
                elif not matches:
                    item["reason"] = "lvm_thinpool_not_observed"
                else:
                    target_id, error = diagnostic_target("lv:" + matches[0]["id"], "lvm_thin_pool")
                    if error == "ambiguous":
                        item.update(status="ambiguous", reason="lvm_thinpool_mapping_ambiguous")
                    elif error:
                        item["reason"] = "lvm_thinpool_not_in_compact_topology"
                    else:
                        attach_target(item, target_id)
        elif storage_type == "zfspool":
            pool = backing.get("pool")
            pool_name = str(pool).split("/", 1)[0] if pool else ""
            if not pool_name:
                item["reason"] = "zfs_pool_config_incomplete"
            else:
                target_id, error = diagnostic_target("zpool:" + pool_name, "zfs_pool")
                if error == "ambiguous":
                    item.update(status="ambiguous", reason="zfs_pool_mapping_ambiguous")
                elif error:
                    item["reason"] = "zfs_pool_not_observed"
                else:
                    attach_target(item, target_id)
        elif storage_type == "lvm":
            item["reason"] = "lvm_volume_group_not_exposed_in_compact_topology"
        else:
            item["reason"] = "storage_type_or_backing_not_supported"

        items[str(storage_id)] = item

    return {
        "status": projection_status,
        "stale": stale,
        "collected_at": topology.get("collected_at"),
        "zfs_collected_at": topology.get("zfs_collected_at"),
        "inventory_available": inventory_available,
        "gaps": topology.get("gaps", []),
        "items": items,
    }

def _event_summary(event):
    result = {k: event[k] for k in (
        "event_id", "object_id", "layer", "code", "severity", "confidence",
        "impact", "action", "condition", "lifecycle", "sources",
        "timestamp", "last_seen", "last_occurrence", "related_event_ids",
    ) if k in event}
    if event.get("code") in ("smart_counter_growth", "zfs_counter_growth"):
        result["facts"] = event.get("facts", {})
    return result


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
        self.monitor = StorageMonitor(
            store.path.with_name("storage-diagnostics.json"),
            source=LinuxSource(expected_mounts={"/": {"writable": True}}),
        )
        self.payload = {"status": "UNKNOWN", "active": [], "collected_at": None}
        self.disks = {}
        self.snapshot = None  # reference to the last projected library snapshot
        self._migration_pending = True

    def _unavailable(self, reason):
        self.payload = {**self.payload, "status": "UNKNOWN", "reason": reason}
        self.disks = {k: {**v, "available": False, "error": reason,
                         "health_state": "UNKNOWN", "smart_problem": True if v.get("smart_problem") is True else None}
                      for k, v in self.disks.items()}

    def _project_disks(self, snapshot, persisted, fresh_smart, active):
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
            if fresh_smart and valid and item["last_success_at"] != old.get("last_success_at"):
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
        if persisted is not None and fresh_smart:
            persisted["daily"] = daily
            # Keep history and legacy migration evidence; no new counter baseline.
            persisted.setdefault("last_data", {}).update(output)
        self.disks = output

    @staticmethod
    def _smart_summary(fact):
        result = {k: fact[k] for k in (
            "status", "counters", "deltas", "wear_used_percent", "wear_source",
            "health", "stale", "counter_warnings",
        ) if k in fact}
        if fact.get("id") is not None:
            result["storage_object_id"] = fact["id"]
        health = fact.get("health")
        if isinstance(health, Mapping):
            result["health_state"] = health.get("state")
        projection = fact.get("projection")
        if isinstance(projection, Mapping):
            for key in ("model", "device_path", "temperature_c"):
                if projection.get(key) is not None:
                    result[key] = projection[key]
        return result

    def _project_diagnostics(self, snap, active):
        if not snap or snap.get("status") != "ok":
            # Retain last-known values for inspection, but never present them
            # as current topology, health or active incidents after a failed read.
            topology = self.payload.get("topology")
            if isinstance(topology, Mapping):
                topology = {**topology, "status": "unknown", "stale": True}
            smart = self.payload.get("smart")
            if isinstance(smart, Mapping):
                smart = {
                    disk_id: {
                        **fact, "stale": True, "health_state": "UNKNOWN",
                        "health": {"state": "UNKNOWN", "reasons": ["storage_observation_unavailable"]},
                    }
                    for disk_id, fact in smart.items() if isinstance(fact, Mapping)
                }
            self.payload = {
                **self.payload, "status": "UNKNOWN", "topology": topology,
                "smart": smart if isinstance(smart, Mapping) else {},
                "active_stale": True,
                "reason": (snap or {}).get("reason") or "Storage observation unavailable",
            }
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
            "last_kernel_gap": snap.get("last_kernel_gap"),
            "active": [_event_summary(e) for e in active],
            "active_stale": False,
            "topology": snap.get("topology"),
            "smart": {f["disk_id"]: self._smart_summary(f)
                      for f in snap.get("smart_facts", []) if f.get("disk_id")},
            "zfs": [{k: p.get(k) for k in ("name", "health", "redundancy", "data_error_state",
                     "data_error_count", "scrub_clean", "vdevs", "capacity", "counter_warnings", "scan_details")} for p in snap.get("zfs", [])],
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
        by_id.update({f["id"]: f["disk_id"] for f in self.monitor.snapshot().get("smart_facts", []) if f.get("id") and f.get("disk_id")})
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

    def update(self):
        """Use the library-owned cadence; project only actual new evidence."""
        before = self.disks
        previous_payload = self.payload
        previous = self.snapshot
        queued = temperature_changed = False
        try:
            persisted = None
            legacy = None
            if self._migration_pending:
                persisted = self.store.load()
                local = _local_history(persisted)
                if not self.disks:
                    self.disks = local
                    before = local
                legacy = {k: v for k, v in persisted.get("checkpoints", {}).items() if k in local}
            self.monitor.update(legacy_checkpoints=legacy)
            snap = self.monitor.snapshot()
            events = self.monitor.pending_events()
            # Normal no-work calls return the exact same published object.
            if snap is previous and not events:
                return False, False, False, False
            fresh_smart = False
            if snap.get("status") == "ok":
                old_facts = (previous or {}).get("smart_facts", [])
                facts = snap.get("smart_facts", [])
                project = previous is None or previous.get("status") != "ok" or facts is not old_facts
                fresh_smart = project and any(
                    f.get("status") == "ok" and not f.get("stale")
                    and f.get("id") and f.get("projection")
                    and f.get("smart_collected_at") is not None
                    and _iso(f["smart_collected_at"]) != self.disks.get(f.get("disk_id"), {}).get("last_success_at")
                    for f in facts
                )
                if fresh_smart and persisted is None:
                    persisted = self.store.load()
                active = self.monitor.active_events()
                if project:
                    self._project_disks(snap, persisted, fresh_smart, active)
                    temperature_changed = True
                self._project_diagnostics(snap, active)
            else:
                self._unavailable(snap.get("reason") or "Storage observation unavailable")
                temperature_changed = previous is None or previous.get("status") == "ok"
            if events or fresh_smart:
                if persisted is None:
                    persisted = self.store.load()
                queued = self._handoff(events, persisted, fresh_smart)
            if snap.get("status") == "ok" and not snap.get("smart_scan_failed"):
                self._migration_pending = False
            self.snapshot = snap
        except Exception:
            _LOG.exception("Storage projection or durable handoff failed")
            # Retry the same new evidence if its product checkpoint failed.
            self.disks = before
            self._unavailable("Storage projection or durable handoff failed")
            self.snapshot = None
            temperature_changed = True
        # Preserve the established status/telemetry split. Temperature values
        # alone belong to telemetry, not the retained SMART status group.
        smart_changed = before.keys() != self.disks.keys() or any(
            {k: v for k, v in before[did].items() if k != "temperature_c"}
            != {k: v for k, v in disk.items() if k != "temperature_c"}
            for did, disk in self.disks.items() if did in before
        )
        return smart_changed, temperature_changed, previous_payload != self.payload, queued

    def diagnostics_payload(self, storages=None):
        """Return the Storage report with a pure PVE product-name projection."""
        data = dict(self.payload)
        data["pve_storages"] = project_pve_storage_topology(self.snapshot, storages)
        return data

    def smart_sample(self):
        if (self.snapshot is None or self.snapshot.get("status") != "ok") and not self.disks:
            raise RuntimeError("Storage observation unavailable")
        return CollectorSample(data=self.disks)

    def temperature_sample(self):
        snap = self.monitor.snapshot()
        if self.snapshot is None or snap.get("status") != "ok":
            raise RuntimeError("Storage observation unavailable")
        output = {}
        for fact in snap.get("smart_facts", []):
            disk_id, projection = fact.get("disk_id"), fact.get("projection")
            if not disk_id or not projection:
                continue
            temperature = None if fact.get("stale") else projection.get("temperature_c")
            output[disk_id] = {**{k: projection.get(k) for k in
                                 ("disk_type", "model", "serial", "device_path")},
                               "disk_id": disk_id, "source_type": "host",
                               "temperature_c": temperature,
                               "source": fact.get("temperature_source"),
                               "temperature_collected_at": _iso(fact.get("temperature_collected_at")),
                               "available": temperature is not None,
                               "error": None if temperature is not None else "disk temperature unavailable"}
        return CollectorSample(data=output)
