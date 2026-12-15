"""Single-consumer, cache-first storage incident classification."""
from __future__ import annotations
import time
from .smart import parse_smart, smart_conditions, health_from_conditions, legacy_baseline, MEDIA_FIELDS, TEMPERATURE_LIMITS, stable_disk_id
from .temperature import DiskTemperatureReader
from .parsers import kernel_fact, zfs_data_error_state
from .state import State, StateLimitError
from .linux import with_zfs_topology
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
        # Public operations commit their changes before returning. Reload the
        # existing durable state only on failure, not copy up to 8 MiB on every
        # successful operation. Cache updates remain copy-on-write.
        old_cache = self.cached
        old_targets = self.target_due.copy()
        try:
            if self.state.load_status == "unknown":
                raise RuntimeError("storage state unavailable")
            result = method(self, *args, **kwargs)
            if method.__name__ == "_tick":
                self.last_error = None
                self.collection_error = None
            elif method.__name__ == "_acknowledge" and self.collection_error:
                self.next_due = 0
            return result
        except Exception as exc:
            if self.state.load_status != "unknown":
                self.state = State(self.state.path)
            self.dirty = False
            self.target_due, self.cached = old_targets, old_cache
            self.last_error = type(exc).__name__
            if method.__name__ == "_tick":
                if str(exc) in ("smart_scan_failed", "physical_inventory_unavailable", "physical_inventory_generation_unavailable"):
                    self.last_error = str(exc)
                self.collection_error = self.last_error
                self.next_due = self.clock() + min(30, self.interval)
                return self._unavailable_snapshot()
            return False
    return run

class StorageMonitor:
    def __init__(self, state_file, *, source=None, normal_interval=None, clock=time.monotonic):
        normal_interval = (3600 if source is not None else 300) if normal_interval is None else normal_interval
        if normal_interval <= 0:
            raise ValueError("normal_interval")
        self.state = State(state_file)
        self.source = source
        self._next_temperature = self._next_zfs = self._next_kernel = 0
        self.interval = normal_interval
        self.clock = clock
        self.cached = None
        self.next_due = 0
        self.dirty = False
        self.target_due = {}
        self.last_error = None
        self.collection_error = None
        self.occurrence_interval = 60
        self.temperature_reader = DiskTemperatureReader()
        self._published_snapshot = self._unavailable_snapshot()
        self._published_snapshot["reason"] = ("storage_state_unavailable" if self.state.load_status == "unknown"
                                              else "not_collected")

    def snapshot(self):
        """Last published update result; read-only by contract, no collection or copying."""
        return self._published_snapshot

    def _unavailable_snapshot(self):
        # Do not pass stale facts as a fresh observation.
        return {"status": "unknown", "reason": self.collection_error or self.last_error, "stale": self.cached is not None,
                "collected_at": self.cached.get("collected_at") if self.cached else None,
                "capabilities": {"storage": "unknown"}}

    def _event(self, object_id, layer, code, severity, confidence, impact, action, facts, source, at, lifecycle="active", occurrence=False, condition="observed", transient=False):
        key = object_id + "|" + code
        active = self.state.data["active"]
        previous = None if transient else active.get(key)
        signature = [severity, confidence, lifecycle]
        pending = self.state.data["pending"]
        repeat = (previous and occurrence and previous["signature"] == signature
                  and at - previous["event"].get("last_occurrence", previous["event"]["timestamp"]) >= self.occurrence_interval
                  and not any(e["event_id"] == previous["event"]["event_id"] for e in pending))
        if previous and previous["signature"] == signature and not repeat:
            event = previous["event"]
            if (not occurrence and source in event["sources"] and event.get("evidence", {}).get(source) == facts
                    and event.get("condition") == condition):
                event["last_seen"] = max(event.get("last_seen", at), at)
                return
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
        if not transient and not previous and len(active) >= self.state.max_objects:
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
        if not transient:
            active[key] = {"signature": signature, "generation": generation, "event": event}
        self.state.data["pending"].append(event)
        self.dirty = True
    def _recover(self, obj, layer, code, facts, source, at):
        old = self.state.data["active"].get(obj+"|"+code)
        if old and old["signature"][2] != "recovered":
            self._event(obj, layer, code, "info", "high", "condition_cleared", "observe", facts, source, at, "recovered")
    def ingest_kernel(self, records, *, owned_locators, boot, at, scoped=False):
        """Input journal records, explicitly scoped to OS-owned locators.

        owned_locators maps a kernel name or ATA port to a stable object ID.
        Unknown attribution is not diagnosed as a specific disk.
        Caller must supply ordered records from the local boot and handle gaps.
        """
        records = list(islice(records, 4097))
        if len(records) > 4096:
            raise StateLimitError("kernel batch limit; retry in ordered batches of at most 4096")
        accepted = []
        if not boot or (not records and boot == self.state.data["boot"]):
            return accepted
        seen = self.state.data["seen"]
        seen_set = set(seen)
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
        parsed = {}
        for row in records:
            if row.get("_BOOT_ID", "").replace("-", "") != boot.replace("-", ""):
                continue
            f = row.get("_storage_fact") if scoped else kernel_fact(str(row.get("MESSAGE", "")))
            parsed[id(row)] = f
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
            fact = parsed.get(id(row))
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
            accepted.append(row)
            seen.append(cursor); seen_set.add(cursor)
            self.state.data["cursor"] = cursor
            if mono is not None:
                self.state.data["journal_watermark"] = mono
            self.dirty = True
        self.state.data["seen"] = seen[-4096:]
        return accepted
    def evaluate(self, snapshot, *, at=None, legacy_checkpoints=None):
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
            data["smart_collected_at"] = at
            projection = data.get("projection")
            if projection:
                data["disk_id"] = stable_disk_id(wwn=projection.get("wwn"), serial=projection.get("serial"),
                                                 path=projection.get("device_path"), model=projection.get("model"),
                                                 size_bytes=projection.get("capacity_bytes"))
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
            counters = dict(data["counters"])
            sources = dict(data["counter_sources"])
            wear = data["wear_used_percent"]
            if wear is not None and data["wear_source"]:
                counters["wear.used_percent"] = wear
                sources["wear.used_percent"] = data["wear_source"]
            if legacy_checkpoints:
                baseline = legacy_baseline(data, legacy_checkpoints)
                existing = self.state.data["baselines"].get(obj, {})
                missing = {key: value for key, value in baseline.items() if key not in existing}
                if missing and (obj in self.state.data["baselines"] or len(self.state.data["baselines"]) < self.state.max_objects):
                    self.state.data["baselines"][obj] = {**existing, **missing}
                    self.dirty = True
            delta = self.state.delta(obj, counters, sources, at=at)
            if seen_before != self.state.data["baseline_seen"].get(obj) or any(v["status"] != "unchanged" for v in delta.values()):
                self.dirty = True
            data["deltas"] = delta
            conditions = data["conditions"] = smart_conditions(data, delta)
            data["health"] = health_from_conditions(data, conditions, (data.get("projection") or {}).get("temperature_c"), TEMPERATURE_LIMITS.get(data.get("kind")))
            data["temperature_source"] = "smartctl" if (data.get("projection") or {}).get("temperature_c") is not None else "unavailable"
            data["temperature_collected_at"] = at
            crc = delta.get("interface.crc_errors")
            active_interface = self.state.data["active"].get(obj+"|storage_interface_fault")
            if crc and (crc["status"] == "increase" or (crc["current"] > 0 and active_interface
                       and active_interface["signature"][2] != "recovered")):
                self._event(obj, "interface", "storage_interface_fault", "warning", "high",
                            "io_risk", "inspect_interface", {"crc": crc, "passed": data["passed"], "counters": data["counters"]}, "smart", at, occurrence=crc["status"] == "increase",
                            condition="observed" if crc["status"] == "increase" else "historical")
            media = {k: v for k,v in delta.items() if k.startswith("media.") and v["current"] > 0}
            if media:
                growing = any(conditions.get(field+"_growth") == "critical" for field in MEDIA_FIELDS.values())
                old = self.state.data["active"].get(obj+"|storage_media_errors")
                severity = "critical" if growing or (old and old["signature"][0] == "critical") else "warning"
                self._event(obj, "media", "storage_media_errors", severity,
                            "high", "data_integrity_risk", "verify_backup_and_assess_media", media, "smart", at, occurrence=growing,
                            condition="observed" if growing else "historical")
            if "smart_failed" in conditions:
                self._event(obj, "device", "smart_failed", "critical", "high",
                            "device_health_risk", "verify_backup_and_assess_device", {}, "smart", at)
            elif data["passed"] is True:
                self._recover(obj, "device", "smart_failed", {}, "smart", at)
            unsafe = delta.get("power.unsafe_shutdowns")
            if "unsafe_shutdown_growth" in conditions:
                self._event(obj, "power", "unsafe_shutdown_growth", "warning", "high",
                            "unclean_shutdown", "inspect_power", unsafe, "smart", at, occurrence=True, transient=True)
            if "wearout" in conditions:
                self._event(obj, "wear", "storage_wearout", conditions["wearout"], "high",
                            "endurance_consumed", "assess_endurance", {"used_percent": wear, "source": data["wear_source"]}, "smart", at)
            wear_delta = delta.get("wear.used_percent")
            if wear_delta and wear_delta["status"] == "increase":
                thresholds = [n for n in (70, 90) if wear_delta["previous"] < n <= wear_delta["current"]]
                self._event(obj, "wear", "wearout_growth", conditions.get("wearout", "info"), "high",
                            "endurance_consumed", "assess_endurance",
                            {**wear_delta, "source": data["wear_source"], "thresholds_crossed": thresholds},
                            "smart", at, occurrence=True, transient=True)
            if "nvme_critical_warning" in conditions:
                self._event(obj, "device", "nvme_critical_warning", "critical", "high", "device_health_risk",
                            "investigate_device", {"bitmask": data["critical_warning"]}, "smart", at)
            elif data["critical_warning"] == 0:
                self._recover(obj, "device", "nvme_critical_warning", {"bitmask": 0}, "smart", at)
        for pool in snapshot.get("zfs", []):
            obj = "zpool:" + pool["name"]
            # Capacity is telemetry, not evidence of a health transition.
            pool_facts = {key: value for key, value in pool.items() if key != "capacity"}
            health = pool.get("health")
            if health in ("DEGRADED", "FAULTED", "UNAVAIL", "SUSPENDED", "OFFLINE", "REMOVED"):
                self._event(obj, "pool", "zfs_degraded", "critical", "high", "pool_availability_risk",
                            "inspect_pool_and_verify_backup", pool_facts, "zpool", at)
            elif health == "ONLINE":
                self._recover(obj, "pool", "zfs_degraded", pool_facts, "zpool", at)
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
            error_state, count = (pool["data_error_state"], pool.get("data_error_count")) if "data_error_state" in pool else zfs_data_error_state(pool.get("data_errors"))
            if error_state == "present":
                old = self.state.data["active"].get(obj+"|zfs_data_errors")
                prior_count = (old or {}).get("event", {}).get("facts", {}).get("data_error_count")
                growth = type(count) is int and type(prior_count) is int and count > prior_count
                pool["data_error_state"], pool["data_error_count"] = error_state, count
                pool_facts.update(data_error_state=error_state, data_error_count=count)
                self._event(obj, "pool", "zfs_data_errors", "critical", "high", "data_integrity_loss",
                            "verify_backup_and_investigate", pool_facts, "zpool", at, occurrence=growth,
                            condition="recorded_data_errors")
            elif error_state == "clear":
                self._recover(obj, "pool", "zfs_data_errors", pool_facts, "zpool", at)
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
    def _tick(self, source, *, legacy_checkpoints=None, **collect_options):
        """Consumer calls its existing normal loop. Cache hit does no I/O."""
        now = self.clock()
        snapshot = source.collect(cursor=self.state.data["cursor"], boot=self.state.data["boot"], **collect_options)
        if snapshot.get("smart_scan_failed"):
            raise RuntimeError("smart_scan_failed")
        at = time.time()
        snapshot["collected_at"] = at
        self.ingest_kernel(snapshot.get("kernel", []), owned_locators=snapshot.get("journal_locators", snapshot.get("owned_locators", {})),
                           boot=snapshot.get("boot") or "", at=at, scoped="journal_locators" in snapshot)
        self.evaluate(snapshot, at=at, legacy_checkpoints=legacy_checkpoints)
        if collect_options.get("journal", True):
            self._record_kernel_coverage(snapshot, at)
        if self.cached is not None:
            previous = {tuple(f.get("entry") or ()): f for f in self.cached.get("smart_facts", []) if f.get("entry")}
            failed = {tuple(row["entry"]): row for row in snapshot.get("smart_inventory", []) if row["status"] != "ok"}
            fresh = {tuple(f.get("entry") or ()) for f in snapshot["smart_facts"] if f.get("status") == "ok"}
            # A successful scan may omit an accessible disk. Retain only
            # a verified same-generation identity, never a recycled name.
            if collect_options.get("smart_reports") is None:
                generations = dict(source._physical_inventory or {})
                generations.update((c["locator"], (c["locator"], c["id"]))
                                   for c in snapshot.get("nvme_controllers", []))
            else:
                generations = None
            for entry, old in previous.items():
                if entry in fresh:
                    continue
                row = failed.get(entry)
                generation = (generations.get(entry[0].rsplit("/", 1)[-1])
                              if generations is not None else row.get("generation") if row else None)
                if generation is not None and generation == old.get("generation"):
                    snapshot["smart_facts"] = [f for f in snapshot["smart_facts"] if tuple(f.get("entry") or ()) != entry]
                    snapshot["smart_facts"].append({**old, "stale": True,
                                                   "health": {"state": "UNKNOWN", "reasons": ("smart_unavailable",)}})
                    if row is None and not any(r["entry"][0] == entry[0] for r in snapshot["smart_inventory"]):
                        snapshot["smart_inventory"].append({"entry": entry, "generation": generation, "status": "unknown"})
        if collect_options.get("zfs") is False and self.cached is not None:
            snapshot["zfs"] = self.cached.get("zfs", [])
            if "zfs" in self.cached.get("capabilities", {}):
                snapshot["capabilities"]["zfs"] = self.cached["capabilities"]["zfs"]
            snapshot["capability_details"].pop("zfs", None)
            if "zfs" in self.cached.get("capability_details", {}):
                snapshot["capability_details"]["zfs"] = self.cached["capability_details"]["zfs"]
            snapshot["zfs_collected_at"] = self.cached.get("zfs_collected_at")
        elif collect_options.get("logical", True):
            snapshot["zfs_collected_at"] = at
        if snapshot.get("topology"):
            snapshot["topology"] = with_zfs_topology(snapshot["topology"], snapshot["zfs"],
                snapshot["capabilities"].get("zfs"), snapshot.get("zfs_collected_at"))
        snapshot["status"] = "ok"
        self.checkpoint()
        self.cached = snapshot
        if collect_options.get("smart_reports") is None and not snapshot.get("smart_scan_failed"):
            self.target_due.clear()
        self.next_due = now + self.interval
        return snapshot
    def update(self, source=None, *, smart=False, temperature=False, zfs=False, legacy_checkpoints=None):
        """Publish due work; return the same result for existing consumers.

        Call snapshot() to read the published result without triggering work.
        Bound-source scheduling and legacy explicit flags remain compatible.
        """
        if source is None:
            result = self._update_auto(legacy_checkpoints)
        else:
            result = self._update_explicit(source, smart=smart, temperature=temperature,
                                           zfs=zfs, legacy_checkpoints=legacy_checkpoints)
        if result is not None:
            self._published_snapshot = result
        return result

    def _update_explicit(self, source, *, smart=False, temperature=False, zfs=False, legacy_checkpoints=None):
        if self.state.load_status == "unknown":
            return self._unavailable_snapshot()
        started = time.time()
        if smart:
            result = self.tick(source, force=True, capacity=False, zfs=zfs, legacy_checkpoints=legacy_checkpoints)
            if not result or result.get("status") != "ok":
                return result
            if temperature:
                self.refresh_temperatures(source, fresh_since=started)
        else:
            if not self.refresh_due(source):
                return self._unavailable_snapshot()
            if zfs and self.refresh_zfs(source) is False:
                return self._unavailable_snapshot()
            if temperature:
                self.refresh_temperatures(source, fresh_since=started)
        return self._unavailable_snapshot() if self.collection_error else self.cached

    def _update_auto(self, legacy_checkpoints):
        if self.source is None:
            raise ValueError("bind a LinuxSource at construction or pass source")
        if self.state.load_status == "unknown":
            return self._unavailable_snapshot()
        now = self.clock()
        smart = now >= self.next_due
        temperature = smart or now >= self._next_temperature
        zfs = now >= self._next_zfs
        journal = self.source.journal_fallback and now >= self._next_kernel
        if smart:
            result = self._update_explicit(self.source, smart=True, temperature=temperature,
                                 zfs=zfs, legacy_checkpoints=legacy_checkpoints)
            if not result or result.get("status") != "ok":
                return result
            self._next_temperature = now + 60
            if zfs:
                self._next_zfs = now + 900
            self._next_kernel = now + 60
            return result
        if temperature:
            changed = self.source.physical_inventory_changed()
            if changed is None:
                # Keep last confirmed inventory, not a false empty scan.
                self.collection_error = "physical_inventory_unavailable"
                self._next_temperature = now + 60
                self.next_due = min(self.next_due, now + 60)
                return self._unavailable_snapshot()
            if changed:
                if not self.on_topology_change(self.source):
                    return self._unavailable_snapshot()
                self._next_zfs = 0
                return self.cached
        if journal:
            self._next_kernel = now + 60
            if self.refresh_kernel(self.source) is False:
                if self.state.load_status == "unknown":
                    return self._unavailable_snapshot()
                cached = self.cached or {}
                self.cached = {**cached, "capabilities": {**cached.get("capabilities", {}), "kernel": "unknown"},
                               "capability_details": {**cached.get("capability_details", {}),
                                                      "kernel": {"reason": self.last_error or "kernel_update_failed"}}}
                return self._unavailable_snapshot() if self.collection_error else self.cached
            if self.next_due == 0:
                # Topology changed; rebuild on the next existing caller cycle,
                # never sample temperatures against an invalidated mapping.
                return self.cached
        if not (temperature or zfs or any(now >= due for due, _ in self.target_due.values())):
            return self._unavailable_snapshot() if self.collection_error else self.cached
        result = self._update_explicit(self.source, temperature=temperature, zfs=zfs)
        if result and result.get("status") == "ok":
            if temperature:
                self._next_temperature = now + 60
            if zfs:
                self._next_zfs = now + 900
        return result

    def _record_kernel_coverage(self, snapshot, at):
        snapshot["kernel_collected_at"] = at
        status = snapshot["capabilities"].get("kernel")
        if status in ("gap_possible", "ownership_gap", "unknown"):
            detail = snapshot.get("capability_details", {}).get("kernel", {})
            gap = {"status": status, "reason": detail.get("reason"),
                   "unattributed_count": snapshot.get("unattributed_kernel_count", 0)}
            prior = self.state.data.get("last_kernel_gap", {})
            if snapshot.get("kernel") or any(prior.get(k) != v for k, v in gap.items()):
                self.state.data["last_kernel_gap"] = {**gap, "timestamp": at}
                self.dirty = True
        snapshot["last_kernel_gap"] = self.state.data.get("last_kernel_gap")

    @isolated
    def refresh_kernel(self, source):
        """Independent cursor read; one state transaction, no regular SMART."""
        snapshot = source.collect_kernel(cursor=self.state.data["cursor"], boot=self.state.data["boot"])
        at = time.time()
        accepted = self.ingest_kernel(snapshot["kernel"], owned_locators=snapshot["journal_locators"],
                                      boot=snapshot.get("boot") or "", at=at, scoped=True)
        self._queue_kernel_targets(accepted, snapshot["journal_locators"])
        self._record_kernel_coverage(snapshot, at)
        cached = self.cached or {}
        updated = {**cached, "kernel": snapshot["kernel"],
                   "capabilities": {**cached.get("capabilities", {}), **snapshot["capabilities"]},
                   "capability_details": {k: v for k,v in cached.get("capability_details", {}).items() if k != "kernel"} | snapshot["capability_details"],
                   "kernel_collected_at": at, "last_kernel_gap": snapshot["last_kernel_gap"],
                   "unattributed_kernel_count": snapshot.get("unattributed_kernel_count", 0),
                   "unattributed_kernel_facts": snapshot.get("unattributed_kernel_facts", [])}
        self.checkpoint()
        if snapshot.get("topology_changed"):
            source.invalidate_topology()
            self.target_due.clear()
            self.next_due = 0
            self._next_zfs = 0
            updated["owned_locators"] = {}
            if updated.get("topology"):
                updated["topology"] = {**updated["topology"], "status": "unknown", "stale": True}
            updated["smart_facts"] = [{**f, "stale": True,
                                       "health": {"state": "UNKNOWN", "reasons": ["topology_changed"]}}
                                      for f in cached.get("smart_facts", [])]
        self.cached = updated
        self.last_error = None
        return True

    def refresh_temperatures(self, source, *, fresh_since=None):
        """Use the cached physical inventory; no scan, delta, or state write."""
        if self.cached is None or self.state.load_status == "unknown":
            return None
        facts_list = []
        for original in self.cached.get("smart_facts", []):
            if fresh_since is not None and original.get("temperature_collected_at", 0) >= fresh_since and (original.get("projection") or {}).get("temperature_c") is not None:
                facts_list.append(original)
                continue
            facts = dict(original)
            projection = dict(facts.get("projection") or {})
            entry = tuple(facts.get("entry") or (projection.get("device_path"),))
            if not entry[0]:
                continue
            if source.physical_entry(entry):
                sample = self.temperature_reader.read(entry[0], device_args=entry[1:])
                temperature, sample_source = sample.temperature_c, sample.source
            else:
                temperature, sample_source = None, "unavailable"
            projection["temperature_c"] = temperature
            facts["projection"] = projection
            facts["temperature_source"] = sample_source
            facts["temperature_collected_at"] = time.time()
            if not facts.get("stale"):
                facts["health"] = health_from_conditions(facts, facts.get("conditions", {}), temperature, TEMPERATURE_LIMITS.get(facts.get("kind")))
            facts_list.append(facts)
        self.cached = {**self.cached, "smart_facts": facts_list}
        return facts_list

    @isolated
    def refresh_zfs(self, source):
        """Refresh only ZFS on the existing consumer cycle."""
        snapshot = source.collect_zfs()
        at = time.time()
        self.evaluate(snapshot, at=at)
        snapshot["collected_at"] = at
        snapshot["status"] = "ok"
        cached = self.cached or {}
        updated = {**cached, "status": cached.get("status", "ok"), "zfs": snapshot["zfs"],
                       "capabilities": {**cached.get("capabilities", {}), **snapshot["capabilities"]},
                       "capability_details": {k: v for k, v in cached.get("capability_details", {}).items() if k != "zfs"} | snapshot["capability_details"],
                       "zfs_collected_at": at}
        if cached.get("topology"):
            updated["topology"] = with_zfs_topology(cached["topology"], snapshot["zfs"],
                snapshot["capabilities"].get("zfs"), at)
        self.checkpoint()
        self.cached = updated
        return snapshot

    @isolated
    def on_kernel(self, records, *, owned_locators, boot, at=None):
        """Event-driven entry point for a consumer's existing journal stream."""
        records = list(islice(records, 4097))
        if len(records) > 4096:
            raise StateLimitError("kernel batch limit; retry in ordered batches of at most 4096")
        records = [{**row, "_storage_fact": kernel_fact(str(row.get("MESSAGE", "")))} for row in records]
        accepted = self.ingest_kernel(records, owned_locators=owned_locators, boot=boot,
                                      at=time.time() if at is None else at, scoped=True)
        self._queue_kernel_targets(accepted, owned_locators)
        self.checkpoint()
        return True

    def _queue_kernel_targets(self, records, owned_locators):
        for row in records:
            fact = row["_storage_fact"]
            if fact and fact["layer"] in ("interface", "block", "controller") and fact["locator"] in owned_locators and (
                fact["layer"] != "controller" or owned_locators[fact["locator"]].startswith("nvme-controller:")):
                if len(self.target_due) >= self.state.max_objects and fact["locator"] not in self.target_due:
                    raise StateLimitError("target queue limit")
                current = self.target_due.get(fact["locator"])
                obj = owned_locators[fact["locator"]]
                if current is None or current[1] != obj:
                    self.target_due[fact["locator"]] = (self.clock()+15, obj)

    def refresh_due(self, source):
        if not any(self.clock() >= due for due, _ in self.target_due.values()):
            return True
        return self._refresh_due(source)

    @isolated
    def _refresh_due(self, source):
        """Debounced targeted reads, no full inventory scan; consumer loop owns timing."""
        # Only these two keys change; no copy of the full SMART/ZFS snapshot.
        if self.cached is not None:
            self.cached = {**self.cached, "target_refresh": dict(self.cached.get("target_refresh", {}))}
        refreshed = set()
        physical_targets = set()
        for locator, (due, expected_id) in list(self.target_due.items()):
            if self.clock() < due:
                continue
            del self.target_due[locator]
            physical_target = source.refresh_key(locator)
            if expected_id in refreshed or (physical_target and physical_target in physical_targets):
                continue
            cached_facts = (self.cached or {}).get("smart_facts", [])
            old = next((f for f in cached_facts if f.get("id") == expected_id), None)
            observation = source.refresh_device(locator, expected_id=expected_id,
                                                entry=tuple(old["entry"]) if old and old.get("entry") else None)
            if observation is not None:
                facts = {**observation["facts"], "entry": observation["entry"], "generation": observation.get("generation")}
                if facts["id"] in refreshed:
                    continue
                refreshed.update((expected_id, facts["id"]))
                if physical_target:
                    physical_targets.add(physical_target)
                partial = {"smart": [observation["report"]], "_parsed_smart": [facts]}
                self.evaluate(partial)
                if self.cached is not None:
                    self.cached["target_refresh"][locator] = "ok"
                    self.cached["smart_facts"] = [x for x in cached_facts if x.get("id") != facts["id"]] + partial["smart_facts"]
            elif self.cached is not None:
                self.cached["target_refresh"][locator] = "unknown"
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
        if self.cached is not None:
            cached = self.cached
            self.cached = {**cached, "owned_locators": {},
                           "topology": {**cached.get("topology", {}), "status": "unknown", "stale": True},
                           "smart_facts": [{**f, "stale": True,
                                            "projection": {**f["projection"], "temperature_c": None} if f.get("projection") else f.get("projection"),
                                            "temperature_source": "unavailable",
                                            "health": {"state": "UNKNOWN", "reasons": ["topology_changed"]}}
                                           for f in cached.get("smart_facts", [])]}
            self._published_snapshot = self.cached
        return True

    def pending_events(self):
        """Durable at-least-once handoff; consumer ACKs after durable delivery/queueing."""
        return [] if self.state.load_status == "unknown" else deepcopy(self.state.data["pending"])

    def acknowledge(self, event_ids):
        ids = set(event_ids)
        if not ids or not any(e["event_id"] in ids for e in self.state.data["pending"]):
            return self.state.load_status != "unknown"
        return self._acknowledge(ids)

    @isolated
    def _acknowledge(self, ids):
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
    def active_events(self):
        if self.state.load_status == "unknown":
            return []
        events = [x["event"] for x in self.state.data["active"].values()
                  if x["signature"][2] != "recovered"]
        cached = self.cached or {}
        if (self.source is not None and cached.get("status") == "ok" and not self.collection_error
                and not cached.get("smart_scan_failed") and not cached.get("topology", {}).get("stale")):
            local = set(cached.get("owned_locators", {}).values())
            local.update(f["id"] for f in cached.get("smart_facts", []) if f.get("id"))
            events = [e for e in events if not e["object_id"].startswith(("disk:", "nvme-controller:"))
                      or e["object_id"] in local]
        return deepcopy(events)
