"""Single-consumer, cache-first storage incident classification."""
from __future__ import annotations
import time
from .smart import parse_smart
from .parsers import kernel_fact, zfs_data_error_state
from .state import State, StateLimitError
from copy import deepcopy
from functools import wraps
from itertools import islice
import uuid

def isolated(method):
    """Public worker boundary: roll back uncommitted state on failure.
    Source I/O cannot be rolled back; never commit a cursor without its events.
    """
    @wraps(method)
    def run(self, *args, **kwargs):
        backup = (deepcopy(self.state.data), self.dirty, deepcopy(self.events),
                  deepcopy(self.target_due), self.cached)
        try:
            if self.state.load_status == "unknown":
                raise RuntimeError("storage state unavailable")
            result = method(self, *args, **kwargs)
            if method.__name__ == "_tick":
                self.last_error = None
                self.collection_error = None
            elif method.__name__ == "acknowledge" and self.collection_error:
                # Retry the same journal cursor promptly after queue pressure clears.
                self.next_due = 0
            return result
        except Exception as exc:
            self.state.data, self.dirty, self.events, self.target_due, self.cached = backup
            self.last_error = type(exc).__name__
            if method.__name__ == "_tick":
                self.collection_error = self.last_error
                self.next_due = self.clock() + min(30, self.interval)
                return self._unavailable_snapshot()
            return False
    return run

class StorageMonitor:
    def __init__(self, state_file, *, normal_interval=300, clock=time.monotonic):
        if normal_interval <= 0:
            raise ValueError("normal_interval")
        self.state = State(state_file)
        self.interval = normal_interval
        self.clock = clock
        self.cached = None
        self.next_due = 0
        self.dirty = False
        self.events = []
        self.target_due = {}
        self.last_error = None
        self.collection_error = None
        self.occurrence_interval = 60

    def _unavailable_snapshot(self):
        # Do not pass stale facts as a fresh observation.
        return {"status": "unknown", "reason": self.collection_error or self.last_error, "stale": self.cached is not None,
                "collected_at": self.cached.get("collected_at") if self.cached else None,
                "capabilities": {"storage": "unknown"}}

    def _event(self, object_id, layer, code, severity, confidence, impact, action, facts, source, at, lifecycle="active", occurrence=False, condition="observed"):
        key = object_id + "|" + code
        active = self.state.data["active"]
        previous = active.get(key)
        signature = [severity, confidence, lifecycle]
        pending = self.state.data["pending"]
        repeat = (previous and occurrence and previous["signature"] == signature
                  and at - previous["event"].get("last_occurrence", previous["event"]["timestamp"]) >= self.occurrence_interval
                  and not any(e["event_id"] == previous["event"]["event_id"] for e in pending))
        if previous and previous["signature"] == signature and not repeat:
            event = previous["event"]
            if source not in event["sources"]:
                event["sources"].append(source)
            event.setdefault("evidence", {})[source] = facts
            event["facts"] = facts
            if not occurrence:
                event["condition"] = condition
            event["last_seen"] = max(event.get("last_seen", at), at)
            if occurrence:
                event["last_occurrence"] = max(event.get("last_occurrence", event["timestamp"]), at)
                event["occurrences"] = min(event.get("occurrences", 1)+1, 2**63-1)
                event["condition"] = condition
            for pending in self.state.data["pending"]:
                if pending["event_id"] == event["event_id"]:
                    pending.update(event)
                    break
            self.dirty = True
            return
        if lifecycle == "recovered" and not previous:
            return
        if len(pending) >= self.state.max_pending:
            raise StateLimitError("pending event limit; acknowledge durable deliveries before resuming")
        if not previous and len(active) >= self.state.max_objects:
            self.state.compact(at)
            if len(active) >= self.state.max_objects:
                raise StateLimitError("active incident limit")
        generation = (previous or {}).get("generation", 0) + 1
        event_id = uuid.uuid4().hex
        event = {"schema": 1, "event_id": event_id, "object_id": object_id,
                 "layer": layer, "code": code, "severity": severity, "confidence": confidence,
                 "impact": impact, "action": action, "facts": facts, "sources": [source],
                 "timestamp": at, "last_seen": at, "lifecycle": lifecycle, "evidence": {source: facts},
                 "last_occurrence": at, "occurrences": 1, "condition": condition}
        active[key] = {"signature": signature, "generation": generation, "event": event}
        self.events.append(event)
        self.events = self.events[-self.state.max_pending:]
        self.state.data["pending"].append(event)
        self.dirty = True
    def _recover(self, obj, layer, code, facts, source, at):
        old = self.state.data["active"].get(obj+"|"+code)
        if old and old["signature"][2] != "recovered":
            self._event(obj, layer, code, "info", "high", "condition_cleared", "observe", facts, source, at, "recovered")
    def ingest_kernel(self, records, *, owned_locators, boot, at):
        """Input journal records, explicitly scoped to OS-owned locators.

        owned_locators maps a kernel name or ATA port to a stable object ID.
        Unknown attribution is not diagnosed as a specific disk.
        Caller must supply ordered records from the local boot and handle gaps.
        """
        records = list(islice(records, 4097))
        if len(records) > 4096:
            raise StateLimitError("kernel batch limit; retry in ordered batches of at most 4096")
        seen = self.state.data["seen"]
        seen_set = set(seen)
        if not boot:
            return
        if boot != self.state.data["boot"]:
            if self.state.data["boot"] is not None:
                for row in self.state.data["active"].values():
                    event = row["event"]
                    if row["signature"][2] != "recovered" and event.get("sources") == ["kernel"]:
                        event["condition"] = "historical"
            self.state.data["boot"] = boot
            self.state.data["cursor"] = None
            self.state.data["journal_watermark"] = None
            self.state.data["mount_baselines"] = {}
            self.dirty = True
        # Correlate within a short burst, not unrelated historical messages
        # on the same port in a long journal page.
        transport = {}
        for row in records:
            if row.get("_BOOT_ID", "").replace("-", "") != boot.replace("-", ""):
                continue
            f = kernel_fact(str(row.get("MESSAGE", "")))
            if f and f["code"] == "ata_transport_error" and row.get("__CURSOR") not in seen_set:
                try:
                    ts = int(row["__REALTIME_TIMESTAMP"])/1_000_000
                except (KeyError, ValueError, TypeError):
                    ts = at
                transport.setdefault(f["locator"], []).append(ts)
        for row in records:
            cursor = row.get("__CURSOR")
            if not cursor or row.get("_BOOT_ID", "").replace("-", "") != boot.replace("-", ""):
                continue
            if cursor in seen_set:
                continue
            try:
                mono = int(row["__MONOTONIC_TIMESTAMP"])
            except (KeyError, ValueError, TypeError):
                mono = None
            watermark = self.state.data.get("journal_watermark")
            if mono is not None and watermark is not None and mono < watermark:
                continue
            fact = kernel_fact(str(row.get("MESSAGE", "")))
            timestamp = at
            try:
                timestamp = int(row["__REALTIME_TIMESTAMP"]) / 1_000_000
            except (KeyError, ValueError, TypeError):
                pass
            if fact and fact["locator"] in owned_locators and (
                fact["layer"] != "controller" or owned_locators[fact["locator"]].startswith("nvme-controller:")):
                fact["message"] = str(row.get("MESSAGE", ""))[:1024]
                obj = owned_locators[fact["locator"]]
                code, layer = fact["code"], fact["layer"]
                nearby_transport = any(abs(timestamp-ts) <= self.occurrence_interval for ts in transport.get(fact["locator"], []))
                # Controller evidence is explicitly scope-limited; no disk action.
                if code == "nvme_controller_recovered":
                    self._recover(obj, layer, "nvme_controller_fault", fact, "kernel", timestamp)
                elif code == "nvme_controller_fault":
                    self._event(obj, layer, code, "warning", "high", "controller_io_interruption",
                                "investigate_controller", fact, "kernel", timestamp, occurrence=True)
                elif code == "ata_link_up":
                    self._recover(obj, "interface", "ata_link_unavailable", fact, "kernel", timestamp)
                elif code == "ata_link_down":
                    self._event(obj, "interface", "ata_link_unavailable", "warning", "high",
                                "link_interruption", "inspect_interface", fact, "kernel", timestamp, occurrence=True)
                elif code == "ata_link_reset":
                    known = self.state.data["active"].get(obj+"|storage_interface_fault")
                    command = self.state.data["active"].get(obj+"|ata_command_failure")
                    recent = any(x and abs(timestamp-x["event"].get("last_occurrence", x["event"]["timestamp"])) <= self.occurrence_interval for x in (known, command))
                    if nearby_transport or recent:
                        self._event(obj, "interface", "ata_link_unavailable", "warning", "high",
                                    "link_interruption", "inspect_interface", fact, "kernel", timestamp)
                elif code in ("ata_transport_error", "ata_ncq_error"):
                    # NCQ failure alone is not proof of transport failure.
                    if code == "ata_transport_error":
                        self._event(obj, layer, "storage_interface_fault", "warning", "high",
                                    "io_interruption", "inspect_interface", fact, "kernel", timestamp, occurrence=True)
                    else:
                        known = self.state.data["active"].get(obj+"|storage_interface_fault")
                        if not nearby_transport and (not known or known["signature"][2] == "recovered" or timestamp - known["event"].get("last_occurrence", known["event"]["timestamp"]) >= self.occurrence_interval):
                            self._event(obj, "block", "ata_command_failure", "warning", "medium",
                                        "io_interruption", "investigate_io", fact, "kernel", timestamp, occurrence=True)
                else:
                    critical = code == "ext4_read_only"
                    self._event(obj, layer, code, "critical" if critical else "warning", "high",
                                "write_unavailable" if critical else "io_risk", "investigate_storage", fact, "kernel", timestamp, occurrence=True)
            elif fact:
                # Record coverage loss, not a diagnostic about an unowned device.
                gap = self.state.data.get("unattributed_kernel", {"count": 0})
                self.state.data["unattributed_kernel"] = {"count": min(gap["count"]+1, 2**63-1),
                                                          "last_code": fact["code"], "last_seen": timestamp}
            seen.append(cursor); seen_set.add(cursor)
            self.state.data["cursor"] = cursor
            if mono is not None:
                self.state.data["journal_watermark"] = mono
            self.dirty = True
        self.state.data["seen"] = seen[-4096:]
    def evaluate(self, snapshot, *, at=None):
        at = time.time() if at is None else at
        supplied = snapshot.pop("_parsed_smart", [])
        snapshot["smart_facts"] = []
        for i, raw in enumerate(snapshot.get("smart", [])):
            try:
                # Shallow copy keeps caller facts independent of added deltas.
                data = dict(supplied[i]) if i < len(supplied) and supplied[i] is not None else parse_smart(raw)
            except (TypeError, AttributeError, ValueError, KeyError):
                data = {"status": "unknown", "reason": "malformed_smart_report"}
            obj = data.get("id")
            snapshot["smart_facts"].append(data)
            if not obj or data["status"] != "ok":
                capabilities = snapshot.get("capabilities")
                if capabilities is not None:
                    capabilities["smart"] = "unknown"
                    detail = snapshot.setdefault("capability_details", {}).setdefault("smart", {"reason": "incomplete_local_coverage"})
                    device_info = raw.get("device") if isinstance(raw, dict) else None
                    device = device_info.get("name") if isinstance(device_info, dict) else None
                    detail.setdefault("devices", {})[device or obj or "unknown"] = data.get("reason", "insufficient_smart_evidence")
                continue
            seen_before = self.state.data["baseline_seen"].get(obj)
            delta = self.state.delta(obj, data["counters"], data["counter_sources"], at=at)
            if seen_before != self.state.data["baseline_seen"].get(obj) or any(v["status"] != "unchanged" for v in delta.values()):
                self.dirty = True
            data["deltas"] = delta
            crc = delta.get("interface.crc_errors")
            active_interface = self.state.data["active"].get(obj+"|storage_interface_fault")
            if crc and (crc["status"] == "increase" or (crc["current"] > 0 and active_interface
                       and active_interface["signature"][2] != "recovered")):
                self._event(obj, "interface", "storage_interface_fault", "warning", "high",
                            "io_risk", "inspect_interface", {"crc": crc, "passed": data["passed"], "counters": data["counters"]}, "smart", at, occurrence=crc["status"] == "increase",
                            condition="observed" if crc["status"] == "increase" else "historical")
            media = {k: v for k,v in delta.items() if k.startswith("media.") and v["current"] > 0}
            if media:
                growing = any(v["status"] == "increase" for v in media.values())
                old = self.state.data["active"].get(obj+"|storage_media_errors")
                severity = "critical" if growing or (old and old["signature"][0] == "critical") else "warning"
                self._event(obj, "media", "storage_media_errors", severity,
                            "high", "data_integrity_risk", "verify_backup_and_assess_media", media, "smart", at, occurrence=growing,
                            condition="observed" if growing else "historical")
            if data["passed"] is False:
                self._event(obj, "device", "smart_failed", "critical", "high",
                            "device_health_risk", "verify_backup_and_assess_device", {}, "smart", at)
            elif data["passed"] is True:
                self._recover(obj, "device", "smart_failed", {}, "smart", at)
            unsafe = delta.get("power.unsafe_shutdowns")
            if unsafe and unsafe["status"] == "increase":
                self._event(obj, "power", "unsafe_shutdown_growth", "warning", "high",
                            "unclean_shutdown", "inspect_power", unsafe, "smart", at, occurrence=True)
            wear = data["wear_used_percent"]
            if wear is not None and wear >= 70:
                self._event(obj, "wear", "storage_wearout", "critical" if wear >= 90 else "warning", "high",
                            "endurance_consumed", "assess_endurance", {"used_percent": wear, "source": data["wear_source"]}, "smart", at)
            if data["critical_warning"]:
                self._event(obj, "device", "nvme_critical_warning", "critical", "high", "device_health_risk",
                            "investigate_device", {"bitmask": data["critical_warning"]}, "smart", at)
            elif data["critical_warning"] == 0:
                self._recover(obj, "device", "nvme_critical_warning", {"bitmask": 0}, "smart", at)
        for pool in snapshot.get("zfs", []):
            obj = "zpool:" + pool["name"]
            health = pool.get("health")
            if health in ("DEGRADED", "FAULTED", "UNAVAIL", "SUSPENDED", "OFFLINE", "REMOVED"):
                self._event(obj, "pool", "zfs_degraded", "critical", "high", "pool_availability_risk",
                            "inspect_pool_and_verify_backup", pool, "zpool", at)
            elif health == "ONLINE":
                self._recover(obj, "pool", "zfs_degraded", pool, "zpool", at)
            # The link and the pool are separate lifecycle domains. Correlation
            # requires explicit verified membership supplied by the collector.
            for member in pool.get("member_ids", []):
                related = self.state.data["active"].get(member+"|storage_interface_fault")
                current = self.state.data["active"].get(obj+"|zfs_degraded")
                if related and current and current["signature"][2] != "recovered":
                    current["event"].setdefault("related_event_ids", [])
                    rid = related["event"]["event_id"]
                    if rid not in current["event"]["related_event_ids"]:
                        current["event"]["related_event_ids"] = (current["event"]["related_event_ids"] + [rid])[-32:]
                        self.dirty = True
            error_state, count = zfs_data_error_state(pool.get("data_errors"))
            if error_state == "present":
                old = self.state.data["active"].get(obj+"|zfs_data_errors")
                prior_count = (old or {}).get("event", {}).get("facts", {}).get("data_error_count")
                growth = type(count) is int and type(prior_count) is int and count > prior_count
                pool["data_error_state"], pool["data_error_count"] = error_state, count
                self._event(obj, "pool", "zfs_data_errors", "critical", "high", "data_integrity_loss",
                            "verify_backup_and_investigate", pool, "zpool", at, occurrence=growth,
                            condition="recorded_data_errors")
            elif error_state == "clear":
                self._recover(obj, "pool", "zfs_data_errors", pool, "zpool", at)
        for lv in snapshot.get("lvm", []):
            if not lv.get("id"):
                continue
            obj = "lv:" + lv["id"]
            for key in ("data_percent", "metadata_percent"):
                pct = lv.get(key)
                code = "thin_" + key
                if pct is not None and pct >= 80:
                    self._event(obj, "logical", code, "critical" if pct >= 95 else "warning", "high",
                                "thin_pool_exhaustion_risk", "inspect_thin_capacity", {key: pct}, "lvs", at)
                elif pct is not None and pct < 75:
                    self._recover(obj, "logical", code, {key: pct}, "lvs", at)
            health = str(lv.get("health") or "").strip()
            if health and health.lower() not in ("ok", "healthy"):
                self._event(obj, "logical", "thin_pool_health", "critical", "medium", "thin_pool_risk",
                            "inspect_thin_pool", lv, "lvs", at)
        # Expected mounts are explicit, never infer from absence of an arbitrary mount.
        mounts = {x["mountpoint"]: x for x in snapshot.get("mounts", [])}
        if snapshot.get("mount_status") == "ok":
            for path, expected in snapshot.get("expected_mounts", {}).items():
                obj = "mount:" + path
                actual = mounts.get(path)
                if actual is None or (expected.get("source") and actual["source"] != expected["source"]):
                    self._event(obj, "mount", "mount_missing", "warning", "high", "logical_unavailable",
                                "inspect_mount", {"expected": expected}, "mountinfo", at)
                    continue
                self._recover(obj, "mount", "mount_missing", actual, "mountinfo", at)
                if expected.get("writable") is True:
                    if actual["read_only"]:
                        self._event(obj, "filesystem", "mount_read_only", "critical", "high", "write_unavailable",
                                    "inspect_filesystem", actual, "mountinfo", at)
                    else:
                        self._recover(obj, "filesystem", "mount_read_only", actual, "mountinfo", at)
        if snapshot.get("mount_status") == "ok":
            old_mounts = self.state.data.get("mount_baselines", {})
            new_mounts = {}
            for path, mount in mounts.items():
                if mount["type"] not in ("ext4", "xfs", "btrfs", "zfs"):
                    continue
                if (old_mounts.get(path) == [mount["source"], False] and mount["read_only"]
                    and not snapshot.get("expected_mounts", {}).get(path, {}).get("writable")):
                    self._event("mount:"+path, "filesystem", "mount_read_only", "critical", "medium",
                                "write_unavailable", "inspect_filesystem", mount, "mountinfo", at)
                if not mount["read_only"] and not snapshot.get("expected_mounts", {}).get(path, {}).get("writable"):
                    self._recover("mount:"+path, "filesystem", "mount_read_only", mount, "mountinfo", at)
                new_mounts[path] = [mount["source"], mount["read_only"]]
            if old_mounts != new_mounts:
                self.state.data["mount_baselines"] = new_mounts
                self.dirty = True
        for mount in mounts.values():
            capacity = mount.get("capacity")
            if not capacity:
                continue
            for code, total, free in (("mount_capacity", capacity["total_bytes"], capacity["available_bytes"]),
                                      ("mount_inodes", capacity.get("inodes_total"), capacity.get("inodes_free"))):
                if not total or free is None:
                    continue
                used = 100 * (total-free)/total
                obj = "mount:"+mount["mountpoint"]
                if used >= 90:
                    self._event(obj, "mount", code, "critical" if used >= 98 else "warning", "high",
                                "capacity_exhaustion_risk", "inspect_capacity", {"used_percent": used}, "statvfs", at)
                elif used < 85:
                    self._recover(obj, "mount", code, {"used_percent": used}, "statvfs", at)
        for fs in snapshot.get("ext4", []):
            count = fs.get("errors_count")
            if type(count) is not int or count < 0:
                continue
            obj = "fs:"+fs["device"]
            generation = fs.get("generation")
            growing = False
            if generation is not None:
                # Source token includes the current device generation; old
                # counters on a reused dm/block name cannot yield a delta.
                token = "ext4:"+":".join(str(x) for x in generation)
                seen_before = self.state.data["baseline_seen"].get(obj)
                delta = self.state.delta(obj, {"errors_count":count}, {"errors_count":token}, at=at)
                fs["delta"] = delta["errors_count"]
                growing = fs["delta"]["status"] == "increase"
                if fs["delta"]["status"] != "unchanged" or seen_before != self.state.data["baseline_seen"].get(obj):
                    self.dirty = True
            if count > 0:
                self._event(obj, "filesystem", "ext4_error", "warning", "high",
                            "filesystem_integrity_risk", "inspect_filesystem", fs, "sysfs", at,
                            occurrence=growing, condition="observed" if growing else "recorded_filesystem_errors")
    def tick(self, source, *, force=False, **collect_options):
        # Avoid even a deep copy on fast cache hits.
        if self.clock() < self.next_due and not force:
            return self._unavailable_snapshot() if self.collection_error else self.cached
        return self._tick(source, **collect_options)

    @isolated
    def _tick(self, source, **collect_options):
        """Consumer calls its existing normal loop. Cache hit does no I/O."""
        now = self.clock()
        snapshot = source.collect(cursor=self.state.data["cursor"], boot=self.state.data["boot"], **collect_options)
        at = time.time()
        snapshot["collected_at"] = at
        self.ingest_kernel(snapshot.get("kernel", []), owned_locators=snapshot.get("journal_locators", snapshot.get("owned_locators", {})),
                           boot=snapshot.get("boot") or "", at=at)
        self.evaluate(snapshot, at=at)
        if snapshot.get("unattributed_kernel_count") or snapshot.get("capabilities", {}).get("kernel") == "gap_possible":
            self.state.data["last_kernel_gap"] = {"timestamp": at,
                "status": snapshot.get("capabilities", {}).get("kernel"),
                "unattributed_count": snapshot.get("unattributed_kernel_count", 0)}
            self.dirty = True
        self.checkpoint()
        snapshot["status"] = "ok"
        self.cached = snapshot
        self.next_due = now + self.interval
        return snapshot
    @isolated
    def on_kernel(self, records, *, owned_locators, boot, at=None):
        """Event-driven entry point for a consumer's existing journal stream."""
        records = list(islice(records, 4097))
        if len(records) > 4096:
            raise StateLimitError("kernel batch limit; retry in ordered batches of at most 4096")
        previous_seen = set(self.state.data["seen"])
        self.ingest_kernel(records, owned_locators=owned_locators, boot=boot,
                           at=time.time() if at is None else at)
        for row in records:
            if row.get("__CURSOR") in previous_seen or row.get("_BOOT_ID", "").replace("-", "") != boot.replace("-", ""):
                continue
            fact = kernel_fact(str(row.get("MESSAGE", "")))
            if fact and fact["layer"] in ("interface", "block", "controller") and fact["locator"] in owned_locators and (
                fact["layer"] != "controller" or owned_locators[fact["locator"]].startswith("nvme-controller:")):
                if len(self.target_due) >= self.state.max_objects and fact["locator"] not in self.target_due:
                    raise StateLimitError("target queue limit")
                current = self.target_due.get(fact["locator"])
                obj = owned_locators[fact["locator"]]
                if current is None or current[1] != obj:
                    self.target_due[fact["locator"]] = (self.clock()+15, obj)
        self.checkpoint()
        return True

    def refresh_due(self, source):
        if not any(self.clock() >= due for due, _ in self.target_due.values()):
            return True
        return self._refresh_due(source)

    @isolated
    def _refresh_due(self, source):
        """Debounced targeted reads, no full inventory scan; consumer loop owns timing."""
        self.cached = deepcopy(self.cached)
        for locator, (due, expected_id) in list(self.target_due.items()):
            if self.clock() >= due:
                del self.target_due[locator]
                raw = source.refresh_device(locator, expected_id=expected_id)
                if raw is not None:
                    partial = {"smart": [raw]}
                    self.evaluate(partial)
                    if self.cached is not None:
                        obj = partial["smart_facts"][0].get("id")
                        self.cached.setdefault("target_refresh", {})[locator] = "ok" if obj else "unknown"
                        if obj:
                            self.cached["smart_facts"] = [x for x in self.cached.get("smart_facts", []) if x.get("id") != obj] + partial["smart_facts"]
                elif self.cached is not None:
                    self.cached.setdefault("target_refresh", {})[locator] = "unknown"
        self.checkpoint()
        return True

    @isolated
    def on_topology_change(self, source):
        """Invalidate current bindings before processing subsequent hotplug events.
        Next normal tick rebuilds topology; do not target a recycled locator.
        """
        source.invalidate_topology()
        self.target_due.clear()
        self.next_due = 0
        return True

    def pending_events(self):
        """Durable at-least-once handoff; consumer ACKs after durable delivery/queueing."""
        return [] if self.state.load_status == "unknown" else deepcopy(self.state.data["pending"])

    @isolated
    def acknowledge(self, event_ids):
        ids = set(event_ids)
        pending = self.state.data["pending"]
        remaining = [e for e in pending if e["event_id"] not in ids]
        if len(remaining) != len(pending):
            self.state.data["pending"] = remaining
            self.dirty = True
        self.checkpoint()
        return True

    def checkpoint(self):
        if self.dirty:
            self.state.compact(time.time())
            self.state.save()
            self.dirty = False
    def drain_events(self):
        """New transitions for current process. Persisted active facts are separately readable."""
        out, self.events = self.events, []
        return out
    def active_events(self):
        return [] if self.state.load_status == "unknown" else deepcopy([x["event"] for x in self.state.data["active"].values() if x["signature"][2] != "recovered"])
