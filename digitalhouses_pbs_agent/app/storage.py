"""Native PBS capacity and MQTT projection of read-only Storage snapshots."""
from __future__ import annotations

import os
import posixpath
import time
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path

from dh_lib_storage import LinuxSource, StorageMonitor, local_filesystems, mountinfo, zfs_health

CAPACITY_SECONDS = 900


def overall(statuses):
    return next((s for s in ("CRITICAL", "UNAVAILABLE", "UNKNOWN", "DEGRADED") if s in statuses), "HEALTHY")


def _as_mapping(value):
    return value if isinstance(value, Mapping) else {}


def project_pbs_storage_topology(
    snapshot, datastore_config, datastore_names, *, config_available, paths_available,
):
    """Join PBS datastore paths to verified Storage logical objects.

    Pure product projection over the existing PBS config and library snapshot.
    It performs no filesystem reads, commands, collection or cache updates.
    """
    from .collector import _datastore_backend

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
        or graph_status not in {"ok", "partial"}
    )
    partial = not stale and graph_status != "ok"
    inventory_available = bool(config_available and isinstance(datastore_config, Mapping))

    raw_mounts = snapshot.get("mounts")
    mounts = raw_mounts if isinstance(raw_mounts, list) else []
    smart_facts = snapshot.get("smart_facts")
    publishable_disk_ids = {
        fact.get("id") for fact in smart_facts
        if isinstance(fact, Mapping) and fact.get("disk_id") and isinstance(fact.get("id"), str)
    } if isinstance(smart_facts, list) else set()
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
                    if isinstance(value, str) and value.startswith("disk:") and value in publishable_disk_ids
                )
        return sorted(result)

    remote_mount_types = {
        "nfs", "nfs4", "cifs", "smb3", "fuse.sshfs",
        "fuse.glusterfs", "ceph", "cephfs", "glusterfs",
    }

    def lexical_mount_type(path):
        if snapshot.get("mount_status") != "ok":
            return None
        if not isinstance(path, str) or not path.startswith("/") or path.startswith("//"):
            return None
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
            return None
        longest = max(length for length, _ in candidates)
        best = [mount for length, mount in candidates if length == longest]
        return str(best[0].get("type") or "").lower() if len(best) == 1 else None

    def target_from_path_facts(name, raw):
        path = raw.get("path")
        if not isinstance(path, str) or not path.startswith("/") or path.startswith("//"):
            return None, "unmapped", "storage_path_unavailable", None
        if snapshot.get("mount_status") != "ok":
            return None, "unmapped", "mount_inventory_unavailable", None
        path_fact = raw.get("_dh_mount_facts")
        if not isinstance(path_fact, Mapping):
            fs_type = lexical_mount_type(path)
            if fs_type in remote_mount_types:
                return None, "remote", "remote_mount_no_local_physical_owner", fs_type
            return None, "unmapped", "local_path_not_resolved_by_capacity_inventory", fs_type
        if path_fact.get("path") != path:
            return None, "unmapped", "datastore_path_changed_since_capacity_sample", None

        fs_type = str(path_fact.get("fstype") or "").lower()
        if fs_type in remote_mount_types:
            return None, "remote", "remote_mount_no_local_physical_owner", fs_type
        if fs_type == "zfs":
            source = path_fact.get("source")
            pool = str(source).split("/", 1)[0] if source else ""
            if not pool:
                return None, "unmapped", "zfs_pool_identity_unavailable", fs_type
            target_id, error = diagnostic_target("zpool:" + pool, "zfs_pool")
            if error == "ambiguous":
                return None, "ambiguous", "zfs_pool_mapping_ambiguous", fs_type
            if error:
                return None, "unmapped", "zfs_pool_not_observed", fs_type
            return target_id, "mapped", None, fs_type

        major_minor = path_fact.get("major_minor")
        if not isinstance(major_minor, str) or not major_minor:
            return None, "unmapped", "filesystem_device_identity_unavailable", fs_type
        matches = filesystems_by_mm.get(major_minor, [])
        if len(matches) == 1:
            return matches[0], "mapped", None, fs_type
        if len(matches) > 1:
            return None, "ambiguous", "filesystem_mapping_ambiguous", fs_type
        return None, "unmapped", "filesystem_not_backed_by_verified_physical_disk", fs_type

    def attach_target(item, target_id):
        disk_ids = disk_ids_for_target(target_id)
        if not disk_ids:
            item.update(status="unmapped", reason="physical_backing_not_verified")
            return
        item.update(status="mapped", target_id=target_id, disk_diagnostic_ids=disk_ids)

    items = {}
    names = tuple(dict.fromkeys(
        name for name in datastore_names
        if isinstance(name, str) and name
    ))
    storage_data = _as_mapping(datastore_config)
    for name in names:
        item = {
            "datastore": name,
            "backend": "UNKNOWN",
            "status": "unknown",
            "target_id": None,
        }
        if not inventory_available:
            item["reason"] = "datastore_config_unavailable"
            items[name] = item
            continue

        raw = storage_data.get(name)
        if not isinstance(raw, Mapping):
            item.update(status="unmapped", reason="datastore_not_found_in_pbs_config")
            items[name] = item
            continue

        backend = _datastore_backend(raw)
        item["backend"] = backend
        if backend == "S3":
            item.update(status="remote", reason="s3_backend_no_local_physical_owner")
        elif stale:
            item.update(status="stale", reason="topology_stale_or_unavailable")
        elif not paths_available:
            item.update(status="unknown", reason="datastore_path_inventory_unavailable")
        else:
            target_id, mapping_status, reason, filesystem_type = target_from_path_facts(name, raw)
            if mapping_status == "remote":
                item.update(status="remote", reason=reason)
            elif mapping_status != "mapped":
                item.update(status=mapping_status, reason=reason)
            else:
                attach_target(item, target_id)
                item["filesystem_type"] = filesystem_type
        items[name] = item

    counts = {
        "mapped": sum(item.get("status") == "mapped" for item in items.values()),
        "remote": sum(item.get("status") == "remote" for item in items.values()),
        "unverified": sum(item.get("status") in {"unmapped", "ambiguous", "partial", "stale", "unknown"}
                          for item in items.values()),
    }
    status = (
        "unknown" if not inventory_available or not paths_available or graph_status == "unknown" else
        "stale" if stale else
        "partial" if partial or counts["unverified"] else
        "ok"
    )
    return {
        "status": status,
        "stale": stale,
        "inventory_available": inventory_available,
        "paths_available": bool(paths_available),
        "topology_status": graph_status,
        "collected_at": topology.get("collected_at"),
        "zfs_collected_at": topology.get("zfs_collected_at"),
        "gaps": topology.get("gaps", []),
        "counts": counts,
        "items": items,
    }


class StoragePoll:
    def __init__(self, state_dir):
        self.monitor = StorageMonitor(
            state_dir / "storage-state.json",
            source=LinuxSource(expected_mounts={"/": {"writable": True}}),
        )
        # Native PBS capacity is product-owned. No SMART, temperature,
        # ZFS, journal or topology schedule/cache exists in the agent.
        self.next_capacity = 0.0
        self.datastore_config = {}
        self.datastore_config_available = False
        self.datastore_paths_available = False
        self.datastores = []
        self.root_fs = {}
        self.filesystems = []
        self.zfs_results = {}

    def zfs_summary(self, snapshot):
        """Product action policy; library remains owner of observations and execution."""
        summary = zfs_health(snapshot)
        available = (snapshot.get("status") == "ok" and not snapshot.get("stale")
                     and summary["status"] in ("HEALTHY", "DEGRADED")
                     and not self.monitor.source.container)
        facts = {p["name"]: p for p in snapshot.get("zfs", [])}
        for pool in summary["pools"]:
            raw = facts.get(pool["pool"], {})
            scan = pool.get("scan_details") or {}
            health = pool.get("health")
            warnings = pool.get("counter_warnings", [])
            confirmed_problem = (health not in ("ONLINE", "UNKNOWN", None)
                                 or any(not w.get("stale") for w in warnings)
                                 or raw.get("data_error_state") == "present"
                                 or (scan.get("state") == "completed" and (scan.get("errors") or 0) > 0))
            problem = confirmed_problem or bool(warnings)
            running = scan.get("kind") == "scrub" and scan.get("state") in ("running", "paused")
            actions = []
            if available and health in ("ONLINE", "DEGRADED"):
                if running:
                    actions = ["scrub_stop"]
                elif (confirmed_problem and scan.get("state") in ("none", "completed", "canceled")
                      and raw.get("data_error_state") in ("present", "clear")):
                    actions = ["scrub_start", "clear"]
            pool.update(problem=problem, data_error_state=raw.get("data_error_state"),
                        data_error_count=raw.get("data_error_count"), actions=actions,
                        action_result=self.zfs_results.get(pool["pool"]))
        return summary

    def zfs_action(self, pool, action, *, busy=False):
        """Called solely by the agent worker, never from the MQTT callback."""
        result = {"pool": pool, "action": action, "status": "rejected",
                  "exit_status": None, "message": "operation_busy" if busy else "action_not_available"}
        summary = self.zfs_summary(self.monitor.snapshot())
        target = next((p for p in summary["pools"] if p["pool"] == pool), None)
        if target is None:
            return {**result, "message": "pool_not_imported"}
        if not busy:
            if action in target["actions"]:
                try:
                    result = self.monitor.zfs_action(pool, action)
                except Exception as exc:
                    result = {**result, "status": "unknown",
                              "message": f"{type(exc).__name__}: {str(exc)[:160]}"}
        self.zfs_results[pool] = {**result, "observed_at": datetime.now(timezone.utc).isoformat()}
        return result

    def refresh_capacity(self, now, config, pbs, snapshot, *, fresh_mounts=False, force=False):
        if not force and now < self.next_capacity:
            return False
        self.next_capacity = now + CAPACITY_SECONDS
        mounts = snapshot.get("mounts") if fresh_mounts and snapshot.get("mount_status") == "ok" else None
        self._capacity(config, pbs, mounts, snapshot)
        return True

    def _capacity(self, config, pbs, mounts, snapshot):
        from .collector import SourceError, _datastore_backend, _store_status
        self.datastore_paths_available = False
        for row in self.datastore_config.values():
            if isinstance(row, dict):
                row.pop("_dh_mount_facts", None)
        paths = ["/"]
        # Reuse the existing local_filesystems capacity result; do not add a probe.
        for name in config.datastores:
            row = self.datastore_config.get(name, {})
            path = row.get("path")
            if (_datastore_backend(row) == "LOCAL" and isinstance(path, str)
                    and Path(path).is_absolute() and not path.startswith("//")):
                paths.append(path)
        if mounts is None:
            try:
                mounts = mountinfo(Path("/proc/self/mountinfo").read_text())
            except OSError:
                mounts = []
        # Include confirmed local filesystem volumes even without a PBS datastore.
        # Reuse this capacity cycle, its mount inventory and the library's
        # per-device deduplication; never query remote or unverified volumes.
        topology = _as_mapping(snapshot.get("topology"))
        nodes = _as_mapping(topology.get("nodes"))
        verified_filesystems = {
            link.get("to") for link in topology.get("links", [])
            if isinstance(link, Mapping) and link.get("relation") == "backs"
            and _as_mapping(nodes.get(link.get("from"))).get("kind") == "physical"
            and _as_mapping(nodes.get(link.get("to"))).get("kind") == "filesystem"
        } if (snapshot.get("status") == "ok" and snapshot.get("mount_status") == "ok"
              and topology.get("status") in {"ok", "partial"} and not topology.get("stale")) else set()
        filesystem_ids = {
            nodes[target].get("major_minor") for target in verified_filesystems
            if nodes[target].get("major_minor")
        }
        observed_mounts = {
            (m.get("mountpoint"), m.get("major_minor"), m.get("type"), m.get("source"))
            for m in (snapshot.get("mounts") or [])
            if isinstance(m, Mapping) and m.get("major_minor") in filesystem_ids
        }
        extra_paths = {}
        for mount in mounts:
            path = mount.get("mountpoint")
            mm = mount.get("major_minor")
            identity = (path, mm, mount.get("type"), mount.get("source"))
            if (identity in observed_mounts and mount.get("type") in {"ext4", "xfs", "btrfs", "f2fs"}
                    and isinstance(path, str) and path.startswith("/") and not path.startswith("//")
                    and path not in paths):
                extra_paths[path] = mm
        by_path = local_filesystems(paths + list(extra_paths), mounts=mounts) or {}
        # A mount may have changed between topology collection and statvfs.
        # Validate the actual device returned by the existing library call.
        for path, mm in extra_paths.items():
            facts = by_path.get(path)
            if facts and (facts.get("mountpoint") != path
                          or f"{os.major(facts['device'])}:{os.minor(facts['device'])}" != mm):
                by_path[path] = None
        mounts_by_point = {}
        for mount in mounts:
            mountpoint = mount.get("mountpoint")
            if isinstance(mountpoint, str):
                mounts_by_point.setdefault(mountpoint, []).append(mount)
        for facts in by_path.values():
            if facts:
                candidates = mounts_by_point.get(facts["mountpoint"], [])
                identities = {
                    (m.get("type"), m.get("source"), m.get("read_only"), m.get("major_minor"))
                    for m in candidates
                }
                mount = candidates[0] if candidates and len(identities) == 1 else {}
                facts.update(fstype=mount.get("type"), source=mount.get("source"),
                             read_only=mount.get("read_only"), major_minor=mount.get("major_minor"))
        self.root_fs = by_path.get("/") or {"mountpoint": "/", "status": "UNAVAILABLE"}
        by_device = {f["device"]: f for path, f in by_path.items() if f and path not in extra_paths}
        for path in extra_paths:
            facts = by_path.get(path)
            if facts and facts.get("major_minor") == extra_paths[path]:
                by_device.setdefault(facts["device"], facts)
        self.filesystems = list(by_device.values())
        for name in config.datastores:
            row = self.datastore_config.get(name, {})
            path = row.get("path")
            if (_datastore_backend(row) == "LOCAL" and isinstance(path, str)
                    and Path(path).is_absolute() and not path.startswith("//")):
                facts = by_path.get(path)
                if facts:
                    row["_dh_mount_facts"] = {
                        "path": path, "mountpoint": facts.get("mountpoint"),
                        "major_minor": facts.get("major_minor"), "fstype": facts.get("fstype"),
                        "source": facts.get("source"),
                    }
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
        self.datastore_paths_available = True

    @staticmethod
    def disk_payload(
        snapshot, datastore_config=None, datastore_names=(), *,
        datastore_config_available=False, datastore_paths_available=False,
    ):
        # Product serialization only: never mutate the library-owned facts.
        rows = []
        for fact in snapshot.get("smart_facts", []):
            if not fact.get("disk_id"):
                continue
            projection = {k: v for k, v in (fact.get("projection") or {}).items()
                          if k not in ("serial", "wwn")}
            health = fact.get("health") or {}
            rows.append({**projection, "id": fact["disk_id"], "diagnostic_id": fact.get("id"),
                         "smart_passed": fact.get("passed"),
                         "health": health.get("state", "UNKNOWN"),
                         "health_reasons": health.get("reasons") or ([fact["reason"]] if fact.get("reason") else []),
                         "stale": bool(fact.get("stale")), "deltas": fact.get("deltas", {}),
                         "conditions": fact.get("conditions", {}),
                         "counter_warnings": fact.get("counter_warnings", []),
                         "smart_collected_at": fact.get("smart_collected_at"),
                         "temperature_collected_at": fact.get("temperature_collected_at"),
                         "temperature_source": fact.get("temperature_source", "unavailable")})
        capabilities = snapshot.get("capabilities", {})
        smart = capabilities.get("smart")
        scan = {"ok": "AVAILABLE", "not_applicable": "NOT_APPLICABLE"}.get(smart, "UNKNOWN")
        diagnostics = {k: snapshot.get(k) for k in
                       ("status", "reason", "capabilities", "capability_details", "smart_inventory",
                        "zfs_collected_at", "collected_at", "lvm", "ext4",
                        "kernel_collected_at", "last_kernel_gap", "unattributed_kernel_count")}
        diagnostics["topology"] = snapshot.get("topology")
        # Reuse verified filesystem identities and already collected mount facts.
        # Include non-datastore filesystems without a new probe or capacity scan.
        topology = _as_mapping(snapshot.get("topology"))
        filesystem_ids = {
            node.get("major_minor") for node in _as_mapping(topology.get("nodes")).values()
            if isinstance(node, Mapping) and node.get("kind") == "filesystem" and node.get("major_minor")
        }
        diagnostics["filesystem_mounts"] = [
            {key: mount.get(key) for key in ("major_minor", "type", "source", "mountpoint", "read_only")}
            for mount in (snapshot.get("mounts") or [])
            if isinstance(mount, Mapping) and mount.get("major_minor") in filesystem_ids
        ] if (snapshot.get("status") == "ok" and snapshot.get("mount_status") == "ok"
              and topology.get("status") in {"ok", "partial"} and not topology.get("stale")) else []
        diagnostics["pbs_storage"] = project_pbs_storage_topology(
            snapshot, datastore_config, datastore_names,
            config_available=datastore_config_available,
            paths_available=datastore_paths_available,
        )
        return {"disks": rows, "disk_scan_status": scan, "storage_diagnostics": diagnostics}

    def apply(self, native, config, snapshot, disk_payload):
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
        zfs = self.zfs_summary(snapshot)
        if zfs["status"] in ("UNKNOWN", "DEGRADED"):
            statuses.append(zfs["status"])
        if snapshot.get("status") != "ok":
            statuses.append("UNKNOWN")
            errors.append("Storage: " + str(snapshot.get("reason") or "unavailable"))
        # Aggregate product status only; never recalculate library Health or
        # generate common diagnostic incidents here.
        active = self.monitor.active_events()
        for event in active:
            severity = {"critical": "CRITICAL", "warning": "DEGRADED"}.get(event["severity"])
            if severity:
                statuses.append(severity)
                key = event["object_id"] + "|" + event["code"]
                counter_id = event["facts"].get("counter_id")
                if counter_id is not None:
                    key += "|" + str(counter_id)
                problems.append({"key": key,
                                 "type": event["code"], "category": "storage",
                                 "severity": severity, "library": True, "facts": event})
        for disk in disk_payload["disks"]:
            severity = {"CRITICAL": "CRITICAL", "WARNING": "DEGRADED", "UNKNOWN": "UNKNOWN"}.get(disk["health"])
            if severity:
                statuses.append(severity)
                if severity != "UNKNOWN" and ("temperature" in disk["health_reasons"] or not any(e["object_id"] == disk.get("diagnostic_id") for e in active)):
                    problems.append({"key": disk["id"], "type": "disk_health", "category": "storage",
                                     "severity": severity, "library": True,
                                     "facts": {"disk": disk.get("device_path"), "model": disk.get("model"),
                                               "reasons": disk["health_reasons"]}})
        if disk_payload["disk_scan_status"] == "UNKNOWN":
            statuses.append("UNKNOWN")
        return {**native, "datastores": [dict(s) for s in self.datastores],
                "root_fs": self.root_fs, "filesystems": self.filesystems, "zfs": zfs,
                **disk_payload, "errors": errors, "problems": problems, "status": overall(statuses),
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
