"""Read-only Linux adapter. No QGA, SSH, device mutation or shell execution."""
from __future__ import annotations
import json
import os
from pathlib import Path
import re
import shutil
import stat
import time
import hashlib
import subprocess
from collections import Counter
from .parsers import mountinfo, lvm_thin, zfs_status, kernel_fact
from .smart import identity, parse_smart

def read(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None

class LinuxSource:
    def __init__(self, *, expected_mounts=None, owned_devices=None, runner=None, container=None, journal_fallback=True):
        self.expected = expected_mounts or {}
        self.owned_devices = set(owned_devices) if owned_devices is not None else None
        self.runner = runner or self._run
        self.journal_fallback = journal_fallback
        self.container = (Path("/run/systemd/container").exists() or
                          Path("/.dockerenv").exists() or bool(os.environ.get("container"))) if container is None else container
        self.commands = 0
        self._zfs_slow = True
        self._device_map = {}
        self._fingerprints = {}
        self._owned_ids = {}
        self._ownership_boot = None
        self._journal_ownership = {}
        self._journal_boot = None
        self._physical_inventory = None
    @staticmethod
    def _run(argv, *, timeout=15, include_stderr=False):
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout,
                              env={**os.environ, "LC_ALL": "C"}, check=False)
        text = proc.stdout
        if include_stderr and proc.stderr:
            text += ("\n" if text else "") + proc.stderr
        return proc.returncode, text
    def command(self, argv, *, timeout=15, include_stderr=False):
        if not shutil.which(argv[0]) and self.runner == self._run:
            return None, ""
        self.commands += 1
        try:
            return self._run(argv, timeout=timeout, include_stderr=include_stderr) if self.runner == self._run else self.runner(argv)
        except (OSError, subprocess.SubprocessError):
            return None, ""
    def owned_device(self, name):
        if not re.fullmatch(r"sd[a-z]+|nvme\d+n\d+", name) or not self.physical_entry(("/dev/"+name,)):
            return None
        try:
            real = (Path("/sys/class/block") / name).resolve(strict=True)
            ata = next((x for x in real.parts if re.fullmatch(r"ata\d+", x)), None)
            return name, ata
        except OSError:
            return None

    def devices(self, entries=None):
        # /sys can expose the host inside LXC; a visible sysfs entry is not ownership.
        self._excluded_devices = []
        if self.container:
            return []
        devices = []
        for p in Path("/sys/class/block").glob("*") if entries is None else entries:
            item = self.owned_device(p.name)
            if item:
                devices.append(item)
            elif re.fullmatch(r"sd[a-z]+|nvme\d+n\d+", p.name):
                if self.owned_devices is None or p.name in self.owned_devices:
                    self._excluded_devices.append(p.name)
        return devices

    def physical_inventory_changed(self):
        """Compare local physical composition; None means inventory unavailable.

        No SMART, subprocess or virtual/partition probing. Reuse eligibility
        for unchanged generations from the last successful full collection.
        """
        if self.container:
            return False
        try:
            entries = list(Path("/sys/class/block").iterdir())
        except OSError:
            return None
        previous = self._physical_inventory
        if previous is None:
            return True
        candidates = {}
        for entry in entries:
            name = entry.name
            if not re.fullmatch(r"sd[a-z]+|nvme\d+n\d+", name):
                continue
            if self.owned_devices is not None and name not in self.owned_devices:
                continue
            generation = self.fingerprint(name)
            if generation is None:
                if previous.get(name) is not None:
                    return None
                if self.physical_entry(("/dev/"+name,)):
                    candidates[name] = None
                elif name in previous:
                    return None
                continue
            if name in previous and generation == previous[name]:
                candidates[name] = generation
            elif self.physical_entry(("/dev/"+name,)):
                candidates[name] = generation
            elif name in previous:
                # Still visible, but no longer verifiably accessible.
                # Do not infer removal from an unavailable device node.
                return None
        return candidates != previous

    def fingerprint(self, name):
        # Disk sequence detects same-name replacement (even same serial/path).
        p = Path("/sys/class/block")/name
        try:
            real = p.resolve(strict=True)
            seq = read(p/"diskseq")
            if seq is None and (p/"partition").exists():
                parent_seq = read(real.parent/"diskseq")
                start = read(p/"start")
                dev = read(p/"dev")
                if parent_seq is not None and start is not None and dev is not None:
                    seq = ":".join((parent_seq,start,dev))
            if seq is None:
                return None
            return (str(real), seq)
        except OSError:
            return None

    def nvme_controller(self, name, report=None):
        if self.container or not re.fullmatch(r"nvme\d+(?:n\d+)?", name):
            return None
        try:
            if re.fullmatch(r"nvme\d+", name):
                controller_name = name
                real = None
            else:
                real = (Path("/sys/class/block")/name).resolve(strict=True)
                controller_name = next((x for x in real.parts if re.fullmatch(r"nvme\d+", x)), None)
                if not controller_name:
                    return None
            controller = (Path("/sys/class/nvme")/controller_name).resolve(strict=True)
            if (real is not None and controller not in real.parents) or read(controller/"transport") != "pcie":
                return None
            if (controller/"device"/"driver").resolve(strict=True).name != "nvme":
                return None
            if real is None:
                info = (Path("/dev")/name).stat()
                if not stat.S_ISCHR(info.st_mode) or read(controller/"dev") != f"{os.major(info.st_rdev)}:{os.minor(info.st_rdev)}":
                    return None
            serial, model = read(controller/"serial"), read(controller/"model")
            if not serial or not model or any(x in model.upper() for x in ("QEMU", "VIRTUAL", "VMWARE", "VBOX")):
                return None
            if report is not None and (str((report.get("device") or {}).get("protocol") or "").upper() != "NVME"
                    or str(report.get("serial_number", "")).strip() != serial
                    or str(report.get("model_name", "")).strip() != model):
                return None
            key = hashlib.sha256(json.dumps([serial, model, str(controller.parent)]).encode()).hexdigest()[:32]
            return controller_name, "nvme-controller:"+key
        except (OSError, AttributeError, TypeError):
            return None

    def physical_entry(self, entry):
        """Check local hardware topology before issuing any SMART command."""
        if self.container or not entry or not entry[0].startswith("/dev/"):
            return False
        name = Path(entry[0]).name
        if re.fullmatch(r"nvme\d+(?:n\d+)?", name):
            controller = self.nvme_controller(name)
            if controller is None:
                return False
            return self.owned_devices is None or name in self.owned_devices or (
                name == controller[0] and any(self.nvme_controller(n) == controller for n in self.owned_devices))
        if not re.fullmatch(r"sd[a-z]+", name):
            return False
        if self.owned_devices is not None and name not in self.owned_devices:
            return False
        try:
            block = Path("/sys/class/block") / name
            real = block.resolve(strict=True)
            node = Path(entry[0]).stat()
            if not stat.S_ISBLK(node.st_mode) or read(block/"dev") != f"{os.major(node.st_rdev)}:{os.minor(node.st_rdev)}":
                return False
            if any(part == "virtual" or part.startswith("virtio") for part in real.parts):
                return False
            vendor = (read(block/"device"/"vendor") or "").upper()
            model = (read(block/"device"/"model") or "").upper()
            if vendor in ("QEMU", "VMWARE", "VBOX", "XEN") or any(x in model for x in ("QEMU", "VIRTUAL DISK", "VBOX HARDDISK", "VMWARE", "LOGICAL VOLUME", "LOGICAL DRIVE", "RAID VOLUME")):
                return False
            # ATA, SAS and USB hardware can all appear as sdX.
            return any(re.fullmatch(r"\d{4}:\d{2}:\d{2}\.\d", part) or part.startswith("usb") for part in real.parts)
        except OSError:
            return False

    def scan_smart(self):
        """Discover supported physical entries without opening every virtual disk."""
        if self.container:
            return None
        rc, text = self.command(["smartctl", "--scan"], timeout=20)
        if rc != 0:
            return None
        entries = (tuple(line.split("#", 1)[0].split()) for line in text.splitlines())
        eligible = tuple(dict.fromkeys(entry for entry in entries if self.physical_entry(entry)))
        # The same NVMe controller can expose more than one namespace. Prefer
        # the original controller entry, preserve explicit device/type args.
        controller_entries = {Path(e[0]).name for e in eligible if re.fullmatch(r"nvme\d+", Path(e[0]).name)}
        selected = []
        seen_controllers = set()
        for entry in eligible:
            name = Path(entry[0]).name
            match = re.fullmatch(r"(nvme\d+)(?:n\d+)?", name)
            if match:
                controller = match.group(1)
                if (controller in controller_entries and name != controller) or controller in seen_controllers:
                    continue
                seen_controllers.add(controller)
            # The light scan reports libata as generic SCSI; the existing
            # scan-open result on HOME/CORE identifies SAT. Use sysfs ancestry
            # to retain that proven type without opening virtual disks.
            if re.fullmatch(r"sd[a-z]+", name) and entry[1:] == ("-d", "scsi"):
                real = (Path("/sys/class/block") / name).resolve()
                if any(re.fullmatch(r"ata\d+", part) for part in real.parts):
                    entry = (entry[0], "-d", "sat")
                elif any(re.fullmatch(r"usb\d+", part) for part in real.parts):
                    entry = (entry[0],)  # smartctl auto-detects the physical USB bridge
            selected.append(entry)
        return tuple(selected)

    def read_smart_report(self, entry):
        """One full read; return fresh JSON on health bits, not on read failure."""
        if not self.physical_entry(entry):
            return None
        return self._read_smart_report(entry)

    def _read_smart_report(self, entry):
        rc, text = self.command(["smartctl", "-a", "-j", *entry], timeout=25)
        return decode_smart_report(rc, text)

    def observe_smart(self, entry):
        """One eligible hardware read, with event-time local ownership evidence."""
        name = Path(entry[0]).name
        is_controller = bool(re.fullmatch(r"nvme\d+", name))
        eligible = self.physical_entry(entry)
        before = self.nvme_controller(name) if eligible and is_controller else self.fingerprint(name) if eligible else None
        boot = read("/proc/sys/kernel/random/boot_id") if before else None
        raw = self._read_smart_report(entry) if eligible else None
        after = (self.nvme_controller(name, raw) if is_controller and before
                 else self.fingerprint(name) if before else None)
        generation = before if before and before == after else None
        try:
            facts = parse_smart(raw, device_path=entry[0]) if raw is not None else None
        except (TypeError, AttributeError, ValueError, KeyError):
            facts = None
        return {"report": raw, "facts": facts, "generation": generation, "boot": boot, "source": "local_smartctl", "observed_at": time.time(),
                "generation_changed": bool(before and before != after)}

    def refresh_key(self, locator):
        """Coalesce ATA/block aliases and NVMe namespaces before a targeted read."""
        name = self._device_map.get(locator)
        if not name:
            return None
        match = re.fullmatch(r"(nvme\d+)n\d+", name)
        return match.group(1) if match else name

    def refresh_device(self, locator, expected_id=None, *, entry=None):
        """Targeted read of a previously verified physical device."""
        name = self._device_map.get(locator)
        if name is None or (expected_id is not None and self._owned_ids.get(locator) != expected_id):
            return None
        actual = self.owned_device(name)
        generation = self.fingerprint(name)
        if not actual or generation is None or generation != self._fingerprints.get(name):
            return None
        controller = self.nvme_controller(name) if name.startswith("nvme") else None
        if locator not in actual and (not controller or controller[0] != locator):
            return None
        if entry is None:
            entry = ("/dev/"+controller[0], "-d", "nvme") if controller else ("/dev/"+name, "-d", "sat") if actual[1] else ("/dev/"+name,)
        if Path(entry[0]).name not in (name, controller[0] if controller else name):
            return None
        observation = self.observe_smart(entry)
        facts = observation.get("facts") or {}
        if self.fingerprint(name) != generation or not facts.get("id"):
            return None
        if expected_id is not None:
            if expected_id.startswith("nvme-controller:"):
                if self.nvme_controller(name) != (locator, expected_id):
                    return None
            elif facts["id"] != expected_id:
                return None
        return {**observation, "entry": entry}

    def invalidate_topology(self):
        """Consumer calls on local block add/remove/change; no full scan here."""
        self._device_map.clear()
        self._fingerprints.clear()
        self._owned_ids.clear()
        self._journal_ownership.clear()

    def read_kernel(self, *, cursor=None, boot=None, actual_boot=None):
        """Bounded native cursor read; include the anchor to detect a lost position."""
        result = {"boot": actual_boot, "kernel": [], "capabilities": {"kernel": "unknown"},
                  "capability_details": {"kernel": {"reason": "not_collected"}}}
        if not actual_boot or self.container or not self.journal_fallback:
            return result
        resume = bool(cursor and boot == actual_boot)
        args = ["journalctl", "-k", "-b", "-o", "json", "--no-pager",
                "--output-fields=MESSAGE,_TRANSPORT", "-n", "513" if resume else "512"]
        if resume:
            args += ["--cursor", cursor]
        rc, text = self.command(args)
        if rc != 0:
            result["capability_details"]["kernel"] = {"reason": "command_unavailable_or_failed", "exit_status": rc}
            return result
        try:
            records = [json.loads(line) for line in text.splitlines() if line.startswith("{")]
            if any(not row.get("__CURSOR") or row.get("_TRANSPORT") != "kernel"
                   or row.get("_BOOT_ID", "").replace("-", "") != actual_boot.replace("-", "")
                   or int(row["__MONOTONIC_TIMESTAMP"]) < 0 for row in records):
                raise ValueError("invalid kernel metadata")
        except (ValueError, TypeError, KeyError, AttributeError):
            result["capability_details"]["kernel"] = {"reason": "invalid_journal_report"}
            return result
        reason = None
        if resume:
            if records and records[0]["__CURSOR"] == cursor:
                records = records[1:]
            else:
                reason = "journal_cursor_missing_or_batch_truncated"
        elif boot and boot != actual_boot:
            reason = "journal_boot_changed"
        elif len(records) >= 512:
            reason = "bounded_journal_batch_full"
        if any(int(a["__MONOTONIC_TIMESTAMP"]) > int(b["__MONOTONIC_TIMESTAMP"])
               for a, b in zip(records, records[1:])):
            reason = reason or "journal_order_gap"
        result["kernel"] = records
        result["capabilities"]["kernel"] = "gap_possible" if reason else "ok"
        result["capability_details"] = {"kernel": {"reason": reason, "records": len(records)}} if reason else {}
        return result

    def collect_kernel(self, *, cursor=None, boot=None):
        """Read only the journal and verify relevant cached local generations."""
        self.commands = 0
        actual_boot = read("/proc/sys/kernel/random/boot_id")
        result = self.read_kernel(cursor=cursor, boot=boot, actual_boot=actual_boot)
        result["owned_locators"] = self._owned_ids if actual_boot == self._ownership_boot else {}
        return self.journal_scope(result, actual_boot, resuming=bool(cursor and boot == actual_boot),
                                  revalidate=True)

    def journal_scope(self, result, boot, *, inventory_started=None, resuming=False, revalidate=False):
        # Only attribute intervals bounded by identical generation observations.
        now = int(time.clock_gettime(time.CLOCK_MONOTONIC)*1_000_000)
        current = {}
        for locator, obj in result["owned_locators"].items():
            name = self._device_map.get(locator)
            fp = self._fingerprints.get(name)
            if fp is not None:
                current[locator] = (obj, fp)
        before = self._journal_ownership if self._journal_boot == boot else {}
        verified = {k:v[0] for k,v in current.items() if k in before and before[k][0] == v}
        records = []
        gap = 0
        unattributed = []
        checked = {}
        changed = False
        for row in result["kernel"]:
            try:
                timestamp = int(row["__MONOTONIC_TIMESTAMP"])
            except (KeyError, TypeError, ValueError):
                timestamp = -1
            fact = kernel_fact(str(row.get("MESSAGE", "")))
            locator = fact["locator"] if fact else None
            if revalidate and locator in current:
                if locator not in checked:
                    name = self._device_map[locator]
                    obj, fp = current[locator]
                    valid = self.fingerprint(name) == fp
                    if valid and obj.startswith("nvme-controller:"):
                        valid = self.nvme_controller(name) == (locator, obj)
                    elif valid and locator.startswith("ata"):
                        valid = self.owned_device(name) == (name, locator)
                    checked[locator] = valid
                if not checked[locator]:
                    verified.pop(locator, None)
                    current.pop(locator, None)
                    changed = True
            if (fact and fact["code"] == "ata_link_down" and boot != self._journal_boot
                    and not resuming and locator not in self._device_map):
                # Suppress unused ports in the initial boot replay only.
                row = {**row, "MESSAGE": ""}
            elif fact and (locator not in verified
                           or timestamp < before[locator][1] or timestamp > now
                           or (inventory_started is not None and timestamp > inventory_started
                               and fact["code"] in ("ata_link_down", "ata_link_up"))):
                gap += 1
                if len(unattributed) < 64:
                    unattributed.append({"code": fact["code"], "layer": fact["layer"], "timestamp": row.get("__REALTIME_TIMESTAMP")})
                row = {**row, "MESSAGE": ""}
            records.append({**row, "_storage_fact": fact if row.get("MESSAGE") else None})
        self._journal_ownership = {k:(v, before[k][1] if k in verified else now) for k,v in current.items()}
        self._journal_boot = boot
        result["kernel"] = records
        result["journal_locators"] = verified
        if changed:
            result["topology_changed"] = True
        if gap:
            prior_status = result["capabilities"]["kernel"]
            result["capabilities"]["kernel"] = "ownership_gap"
            detail = result.setdefault("capability_details", {}).setdefault("kernel", {})
            if prior_status == "gap_possible":
                detail["journal_gap_reason"] = detail.get("reason")
                if detail.get("reason") == "bounded_journal_batch_full":
                    detail["bounded_batch_full"] = True
            detail.update(reason="ownership_gap", unattributed_count=gap)
            result["unattributed_kernel_count"] = gap
            result["unattributed_kernel_facts"] = unattributed
        return result

    def collect_zfs(self, *, owned_locators=None, mounts=()):
        """Independent ZFS observation: no SMART, mount scan, LVM or journal."""
        cached_topology = owned_locators is None
        result = {"zfs": [], "owned_locators": self._owned_ids if cached_topology else owned_locators, "mounts": mounts}
        cap = result["capabilities"] = {"zfs": "not_applicable" if self.container else "unknown"}
        details = result["capability_details"] = {}
        if self.container:
            details["zfs"] = {"reason": "container"}
            return result
        if Path("/sys/module/zfs").exists() or any(m["type"] == "zfs" for m in result["mounts"]):
            args = ["zpool", "status", "-P", "-p"]
            rc, text = self.command(args + (["-s"] if self._zfs_slow else []), include_stderr=True)
            no_pools = rc in (0, 1) and text.strip().lower() == "no pools available"
            if rc not in (None, 0) and self._zfs_slow and not no_pools:
                rc, text = self.command(args, include_stderr=True)
                no_pools = rc in (0, 1) and text.strip().lower() == "no pools available"
                if rc == 0:
                    self._zfs_slow = False
            if no_pools:
                cap["zfs"] = "not_applicable"
                details["zfs"] = {"reason": "no_imported_pools", "exit_status": rc}
            elif rc == 0:
                result["zfs"] = zfs_status(text)
                cap["zfs"] = "ok" if result["zfs"] and all(p["health"] for p in result["zfs"]) else "unknown"
                if cap["zfs"] == "unknown":
                    details["zfs"] = {"reason": "incomplete_pool_report", "exit_status": rc}
                for pool in result["zfs"]:
                    ids = set()
                    for node in pool["vdevs"]:
                        if not node["name"].startswith("/dev/"):
                            continue
                        try:
                            path = Path(node["name"]).resolve(strict=True)
                            info = path.stat()
                            if not stat.S_ISBLK(info.st_mode):
                                continue
                            name = path.name
                            block = Path("/sys/class/block")/name
                            mm = f"{os.major(info.st_rdev)}:{os.minor(info.st_rdev)}"
                            generation = self.fingerprint(name)
                            if generation is not None and read(block/"dev") == mm:
                                node["block_name"] = name
                                node["block_generation"] = generation
                                node["block_major_minor"] = mm
                            if (block/"partition").exists():
                                name = block.resolve().parent.name
                            obj = result["owned_locators"].get(name)
                            if obj and obj.startswith("disk:"):
                                if not cached_topology or (self._fingerprints.get(name) is not None and self.fingerprint(name) == self._fingerprints[name]):
                                    ids.add(obj)
                                    node["disk_id"] = obj
                        except OSError:
                            pass
                    pool["member_ids"] = sorted(ids)
                if result["zfs"]:
                    self._collect_zfs_capacity(result["zfs"])
            else:
                details["zfs"] = {"reason": "command_unavailable_or_failed", "exit_status": rc}
        else:
            cap["zfs"] = "not_applicable"
            details["zfs"] = {"reason": "zfs_not_active"}
        return result

    def _collect_zfs_capacity(self, pools):
        """One read for the imported pools' root datasets; no mount required."""
        names = list(dict.fromkeys(pool["name"] for pool in pools))
        rc, text = self.command(["zfs", "list", "-Hp", "-t", "filesystem",
                                 "-o", "name,used,available", *names])
        at = time.time()
        rows = {}
        for line in text.splitlines() if rc == 0 else ():
            fields = line.split("\t")
            if len(fields) != 3 or fields[0] not in names:
                continue
            name, used, available = fields
            # Duplicate or nonnumeric rows cannot be treated as fresh capacity.
            if name in rows or not used.isascii() or not used.isdecimal() or not available.isascii() or not available.isdecimal():
                rows[name] = None
                continue
            used, available = int(used), int(available)
            total = used + available
            rows[name] = {"used_bytes": used, "available_bytes": available,
                          "total_bytes": total,
                          "used_percent": 100 * used / total if total else None}
        for pool in pools:
            row = rows.get(pool["name"])
            capacity = {"basis": "root_dataset_used_available",
                        "status": "ok" if row is not None else "unknown",
                        "collected_at": at if row is not None else None}
            if row is not None:
                capacity.update(row)
            else:
                capacity.update(used_bytes=None, available_bytes=None,
                                total_bytes=None, used_percent=None,
                                reason="command_unavailable_or_failed" if rc != 0 else "missing_or_invalid_root_dataset")
                if rc != 0:
                    capacity["exit_status"] = rc
            pool["capacity"] = capacity

    def collect(self, *, cursor=None, boot=None, smart_reports=None, capacity=True, logical=True, journal=True, zfs=True):
        """smart_reports: fresh observe_smart records keyed by block name; {} means no SMART reads.
        capacity=False leaves capacity to the caller; a mapping supplies mount facts.
        logical/journal=False omit those reads; omitted facts are not recoveries.
        """
        self.commands = 0
        actual_boot = read("/proc/sys/kernel/random/boot_id")
        inventory_started = int(time.clock_gettime(time.CLOCK_MONOTONIC)*1_000_000) if journal and not self.container and self.journal_fallback else None
        own_scan = smart_reports is None
        scan_failed = False
        if smart_reports is None and not self.container:
            entries = self.scan_smart()
            scan_failed = entries is None
            smart_reports = {}
            for entry in entries or ():
                observation = self.observe_smart(entry)
                observation["entry"] = entry
                smart_reports[entry] = observation
        result = {"boot": actual_boot, "smart": [], "smart_inventory": [], "smart_scan_failed": scan_failed, "zfs": [], "lvm": [], "ext4": [], "mounts": [],
                  "kernel": [], "owned_locators": {}, "expected_mounts": self.expected, "capabilities": {}}
        cap = result["capabilities"]
        details = result["capability_details"] = {}
        ext4_devices = {}
        ext4_seen = set()
        raw = read("/proc/self/mountinfo")
        result["mount_status"] = "ok" if raw is not None else "unknown"
        if raw is not None:
            result["mounts"] = mountinfo(raw)
        capacities = {}
        for m in result["mounts"]:
            if m["type"] not in ("ext4", "xfs", "btrfs", "zfs", "vfat", "f2fs"):
                # Avoid blocking on NFS/CIFS. Remote availability is a consumer check.
                continue
            if isinstance(capacity, dict):
                if m["mountpoint"] in capacity:
                    m["capacity"] = capacity[m["mountpoint"]]
            elif capacity and (m["mountpoint"] in self.expected or m["mountpoint"] == "/"):
                if m["major_minor"] not in capacities:
                    capacities[m["major_minor"]] = filesystem_capacity(m["mountpoint"])
                m["capacity"] = capacities[m["major_minor"]]
            if m["type"] == "ext4" and m["major_minor"] not in ext4_seen:
                ext4_seen.add(m["major_minor"])
                try:
                    device = (Path("/sys/dev/block")/m["major_minor"]).resolve(strict=True).name
                except OSError:
                    continue
                if device in ext4_devices:
                    continue
                fs = Path("/sys/fs/ext4")/device
                if not fs.is_dir():
                    continue
                count = read(fs/"errors_count")
                generation = self.fingerprint(device)
                ext4_devices[device] = generation
                result["ext4"].append({"device": device, "errors_count": int(count) if count and count.isdigit() else None,
                                       "last_error": read(fs/"last_error_time"), "generation": generation})
                result["owned_locators"][device] = "fs:"+device
        try:
            entries = list(Path("/sys/class/block").iterdir()) if not self.container else []
            block_inventory_ok = not self.container
        except OSError:
            entries, block_inventory_ok = [], False
        devices = self.devices(entries)
        previous_inventory = self._physical_inventory or {}
        visible_names = {entry.name for entry in entries}
        physical_names = {name for name, _ in devices}
        if not self.container and (not block_inventory_ok or
                any(name in visible_names and name not in physical_names for name in previous_inventory)):
            raise RuntimeError("physical_inventory_unavailable")
        previous_map = self._device_map
        previous_fingerprints = self._fingerprints
        previous_ids = self._owned_ids if actual_boot and actual_boot == self._ownership_boot else {}
        self._device_map = {}
        self._fingerprints = {}
        for name, generation in ext4_devices.items():
            self._device_map[name] = name
            self._fingerprints[name] = generation
        controllers = {}
        device_controllers = {}
        cap["smart"] = "not_applicable" if self.container else "unknown"
        smart_reasons = {}
        local_reports = {}
        parsed = {}
        ports = Counter(ata for _, ata in devices if ata)
        for name, ata in devices:
            fp = self.fingerprint(name)
            self._fingerprints[name] = fp
            self._device_map[name] = name
            controller = self.nvme_controller(name)
            device_controllers[name] = controller
            if controller and fp is not None:
                controllers.setdefault(controller, []).append(name)
            if ata and ports[ata] == 1:
                self._device_map[ata] = name
        physical_inventory = {name: self._fingerprints[name] for name, _ in devices}
        if any(physical_inventory[name] is None and previous_inventory.get(name) is not None
               for name in physical_inventory):
            raise RuntimeError("physical_inventory_generation_unavailable")
        # Controller ownership does not depend on SMART being readable.
        # Ambiguous aliases fail closed; never map nvme0 to nvme0n1's disk ID.
        controller_counts = Counter(locator for locator, _ in controllers)
        for (locator, obj), names in controllers.items():
            if controller_counts[locator] != 1:
                continue
            name = sorted(names)[0]
            self._device_map[locator] = name
            result["owned_locators"][locator] = obj
        # SMART comes from the existing smartctl scan, not from namespace names.
        # Topology below only determines whether kernel/membership attribution is possible.
        if smart_reports is not None and not self.container:
            seen_ids = set()
            scope = ({name for name, _ in devices} | {locator for locator, _ in controllers}
                     | self.owned_devices) if self.owned_devices is not None else None
            names = Counter(Path(key[0]).name if isinstance(key, tuple) else key for key in smart_reports)
            for key, observation in smart_reports.items():
                name = Path(key[0]).name if isinstance(key, tuple) else key
                if scope is not None and name not in scope:
                    continue
                if not own_scan and not self.physical_entry(key if isinstance(key, tuple) else ("/dev/"+name,)):
                    continue
                if own_scan and name not in physical_names and name not in controller_counts:
                    # Device removed between scan and the block inventory.
                    continue
                raw_report = observation.get("report")
                current_generation = physical_inventory.get(name)
                if name in controller_counts:
                    current_generation = next((c for c in controllers if c[0] == name), None)
                generation = observation.get("generation")
                changed = (own_scan and (observation.get("generation_changed")
                           or (current_generation is not None and generation is not None
                               and generation != current_generation)))
                if changed:
                    raw_report = None
                    smart_reasons[name] = "generation_changed_during_collection"
                if isinstance(key, tuple):
                    result["smart_inventory"].append({"entry": key, "generation": current_generation if changed else generation,
                                                       "status": "ok" if not changed and observation.get("facts") and observation["facts"].get("status") == "ok" and observation["facts"].get("id") else "unknown"})
                if observation.get("source") != "local_smartctl":
                    smart_reasons[name] = "unverified_source"
                elif not isinstance(raw_report, dict) or (raw_report.get("smartctl", {}).get("exit_status") or 0) & 7:
                    smart_reasons.setdefault(name, "missing_or_unusable_report")
                else:
                    if names[name] == 1:
                        local_reports[name] = raw_report
                    facts = observation.get("facts")
                    if facts is not None and observation.get("entry"):
                        facts = {**facts, "entry": observation["entry"], "generation": observation.get("generation")}
                    obj = facts.get("id") if facts else identity(raw_report)
                    if obj and obj in seen_ids:
                        continue
                    if obj:
                        seen_ids.add(obj)
                    result["smart"].append(raw_report)
                    if facts is not None:
                        parsed[id(raw_report)] = facts
        by_name = {Path(k[0]).name if isinstance(k, tuple) else k: v for k, v in (smart_reports or {}).items()}
        for name, ata in devices:
            fp = self._fingerprints[name]
            controller = device_controllers[name]
            key = name if name in local_reports else controller[0] if controller else name
            observation = by_name.get(key) or {}
            report = local_reports.get(key)
            if fp is None or fp != self.fingerprint(name) or (controller and controller != self.nvme_controller(name)):
                result["owned_locators"].pop(name, None)
                if controller:
                    result["owned_locators"].pop(controller[0], None)
                continue
            if report is not None and actual_boot and observation.get("boot") == actual_boot and observation.get("generation") == (fp if key == name else controller):
                facts = parsed.get(id(report))
                obj = facts.get("id") if facts is not None else identity(report)
                if obj:
                    result["owned_locators"][name] = obj
                    if ata and self._device_map.get(ata) == name:
                        result["owned_locators"][ata] = obj
                    continue
            # Preserve only verified same-generation topology if the report is missing.
            if report is None and fp == previous_fingerprints.get(name) and name in previous_ids:
                if ata and self._device_map.get(ata) == previous_map.get(ata) == name and ata in previous_ids:
                    result["owned_locators"][ata] = previous_ids[ata]
                    result["owned_locators"][name] = previous_ids[name]
                elif controller and previous_ids.get(controller[0]) == controller[1]:
                    result["owned_locators"][name] = previous_ids[name]
        for (locator, obj), names in controllers.items():
            if locator not in result["owned_locators"]:
                for name in names:
                    result["owned_locators"].pop(name, None)
        if own_scan and not scan_failed:
            inventory_names = {Path(row["entry"][0]).name for row in result["smart_inventory"]}
            for name, ata in devices:
                controller = device_controllers[name]
                if name not in by_name and (not controller or controller[0] not in by_name):
                    locator = controller[0] if controller else name
                    smart_reasons[locator] = "missing_scan_entry"
                    if locator not in inventory_names:
                        entry = ("/dev/"+locator, "-d", "nvme") if controller else ("/dev/"+name, "-d", "sat") if ata else ("/dev/"+name,)
                        result["smart_inventory"].append({"entry": entry, "generation": controller or physical_inventory[name], "status": "unknown"})
                        inventory_names.add(locator)
        if result["smart"] and not smart_reasons:
            cap["smart"] = "ok"
        if scan_failed:
            cap["smart"] = "unknown"
            details["smart"] = {"reason": "scan_failed"}
        elif self.container:
            details["smart"] = {"reason": "container"}
        elif smart_reasons:
            details["smart"] = {"reason": "incomplete_local_coverage", "devices": smart_reasons}
        elif not result["smart"]:
            if own_scan and not smart_reports and not scan_failed:
                cap["smart"] = "not_applicable"
                details["smart"] = {"reason": "no_supported_local_devices"}
            else:
                details["smart"] = {"reason": "no_fresh_observation"}
        lvm_rows = []
        cap["zfs"] = cap["lvm"] = "not_applicable" if self.container else "unknown"
        if self.container or not logical:
            details["zfs"] = {"reason": "container" if self.container else "not_collected"}
        if logical and not self.container:
            if zfs:
                zfs_sample = self.collect_zfs(owned_locators=result["owned_locators"], mounts=result["mounts"])
                result["zfs"] = zfs_sample["zfs"]
                cap.update(zfs_sample["capabilities"])
                details.update(zfs_sample["capability_details"])
            else:
                details["zfs"] = {"reason": "not_collected"}
            if not block_inventory_ok:
                details["lvm"] = {"reason": "block_inventory_unavailable"}
            elif not any(p.name.startswith("dm-") for p in entries):
                cap["lvm"] = "not_applicable"
                details["lvm"] = {"reason": "no_active_device_mapper"}
            else:
                rc, text = self.command(["lvs", "--reportformat", "json",
                    "-o", "vg_name,lv_name,lv_uuid,segtype,data_percent,metadata_percent,lv_attr,lv_health_status,lv_kernel_major,lv_kernel_minor,vg_uuid,pool_lv,devices"])
                if rc == 0:
                    try:
                        report = json.loads(text)
                        lvm_rows = [lv for group in report["report"] for lv in group["lv"]]
                        result["lvm"] = lvm_thin(report)
                        cap["lvm"] = "ok" if lvm_rows else "not_applicable"
                        if not lvm_rows:
                            details["lvm"] = {"reason": "no_lvm_volumes"}
                        for lv in result["lvm"]:
                            mm = lv.get("major_minor")
                            if mm and lv.get("id"):
                                result["owned_locators"][mm] = "lv:"+lv["id"]
                                try:
                                    name = (Path("/sys/dev/block")/mm).resolve(strict=True).name
                                    result["owned_locators"].setdefault(name, "lv:"+lv["id"])
                                    self._device_map[name] = name
                                    self._device_map[mm] = name
                                    self._fingerprints[name] = self.fingerprint(name)
                                except OSError:
                                    pass
                    except (ValueError, KeyError, TypeError):
                        details["lvm"] = {"reason": "invalid_lvm_report"}
                else:
                    details["lvm"] = {"reason": "command_unavailable_or_failed", "exit_status": rc}
        # Same native reader for compatibility and independent pull updates.
        if journal:
            journal_result = self.read_kernel(cursor=cursor, boot=boot, actual_boot=actual_boot)
            result["kernel"] = journal_result["kernel"]
            cap.update(journal_result["capabilities"])
            details.update(journal_result["capability_details"])
        else:
            cap["kernel"] = "unknown"
            details["kernel"] = {"reason": "not_collected"}
        result["technologies"] = sorted({m["type"] for m in result["mounts"] if m["type"] in
                                           ("ext4", "zfs", "xfs", "btrfs", "nfs", "nfs4", "cifs")} |
                                          ({"lvm-thin"} if result["lvm"] else set()) |
                                          ({"zfs"} if result["zfs"] else set()))
        cap["ext4"] = ("ok" if result["ext4"] and len(ext4_seen) == len(ext4_devices) and all(x["errors_count"] is not None for x in result["ext4"])
                       else "unknown" if ext4_seen or raw is None else "not_applicable")
        if cap["ext4"] == "unknown":
            details["ext4"] = {"reason": "mount_inventory_unavailable" if raw is None else "filesystem_counters_unavailable"}
        result["nvme_controllers"] = [{"locator":loc, "id":obj, "namespaces":sorted(names)}
                                      for (loc,obj), names in controllers.items()
                                      if result["owned_locators"].get(loc) == obj]
        if logical:
            result["topology"] = self.collect_topology(result, entries, block_inventory_ok, lvm_rows, devices)
        self._owned_ids = dict(result["owned_locators"])
        self._ownership_boot = actual_boot
        if own_scan and not scan_failed:
            self._physical_inventory = physical_inventory
        if parsed:
            result["_parsed_smart"] = [parsed.get(id(raw)) for raw in result["smart"]]
        result["subprocesses"] = self.commands
        if journal and not self.container and self.journal_fallback:
            self.journal_scope(result, actual_boot, inventory_started=inventory_started,
                               resuming=bool(cursor and boot == actual_boot))
        return result

    def collect_topology(self, snapshot, entries, inventory_ok, lvm_rows, devices):
        """Publish only verified physical-disk -> logical-storage relationships.

        Intermediate partitions, device-mapper layers, VGs, controllers and
        mountpoints are traversed locally but never exposed in the snapshot.
        """
        at = time.time()
        nodes, links, gaps = {}, [], []
        boot = snapshot.get("boot")
        owned = snapshot["owned_locators"]
        physical = {name for name, _ in devices}
        entries_by_name = {entry.name: entry for entry in entries}
        disk_nodes = {}
        if not inventory_ok or not boot:
            gaps.append("block_inventory_unavailable")

        def block_id(name):
            entry = entries_by_name.get(name)
            generation = self._fingerprints.get(name)
            mm = read(entry/"dev") if entry is not None else None
            if not mm or generation is None:
                return None
            return "block:" + hashlib.sha256(
                json.dumps([boot, generation, mm]).encode()
            ).hexdigest()[:32]

        # The disk node points at the existing SMART fact. No SMART value,
        # counter, health field or event is copied into the topology.
        for name in sorted(physical):
            obj = block_id(name)
            if obj is None:
                gaps.append("physical_block_identity_unavailable:"+name)
                continue
            disk_id = owned.get(name)
            refs = [disk_id] if disk_id and disk_id.startswith("disk:") else []
            nodes[obj] = {"kind": "physical", "diagnostic_ids": refs}
            disk_nodes[name] = obj
            if not refs:
                gaps.append("physical_diagnostic_binding_unavailable:"+name)

        def physical_ancestors(start_name):
            """Walk only the backing path needed for one logical endpoint."""
            found, unresolved, seen = set(), [], set()
            pending = [start_name]
            while pending:
                name = pending.pop()
                if name in seen:
                    continue
                seen.add(name)
                if name in physical:
                    obj = disk_nodes.get(name)
                    disk_id = owned.get(name)
                    expected = self._fingerprints.get(name)
                    if (obj and disk_id and disk_id.startswith("disk:")
                            and expected is not None and self.fingerprint(name) == expected):
                        found.add(obj)
                    else:
                        unresolved.append("physical_binding_unavailable:"+name)
                    continue
                entry = entries_by_name.get(name)
                if entry is None:
                    unresolved.append("backing_device_unavailable:"+name)
                    continue
                try:
                    if (entry/"partition").exists():
                        parent = entry.resolve(strict=True).parent.name
                        if parent == name:
                            unresolved.append("partition_parent_unavailable:"+name)
                        else:
                            pending.append(parent)
                        continue
                    slaves = sorted(item.name for item in (entry/"slaves").iterdir())
                    if slaves:
                        pending.extend(slaves)
                        continue
                    model = (read(entry/"device"/"model") or "").upper()
                    if any(token in model for token in ("QEMU", "VIRTUAL", "VMWARE", "VBOX")):
                        # A guest/virtual backing is deliberately not attributed
                        # to a host physical disk or SMART identity.
                        continue
                    unresolved.append("physical_backing_not_exposed:"+name)
                except OSError:
                    unresolved.append("block_dependencies_unavailable:"+name)
            return found, unresolved

        def add_storage(storage_id, kind, major_minor, start_name, diagnostic_ids=()):
            found, unresolved = physical_ancestors(start_name)
            if not found:
                # Virtual-only filesystems and logical volumes are outside the
                # physical-disk tree. They remain available in their native
                # snapshot facts for product-specific display.
                if unresolved:
                    gaps.extend(unresolved)
                return
            refs = list(dict.fromkeys(x for x in diagnostic_ids if x))
            nodes[storage_id] = {
                "kind": kind,
                "major_minor": major_minor,
                "diagnostic_ids": refs,
            }
            for disk_node in sorted(found):
                links.append({"from": disk_node, "to": storage_id, "relation": "backs"})
            gaps.extend(unresolved)

        if boot and inventory_ok:
            # One node per mounted local filesystem device. Bind mounts share
            # major:minor and therefore do not duplicate storage nodes.
            supported_fs = {"ext4", "xfs", "btrfs", "f2fs"}
            ext4_by_device = {row["device"]: row for row in snapshot["ext4"]}
            for mount in snapshot["mounts"]:
                if mount.get("type") not in supported_fs:
                    continue
                mm = mount.get("major_minor")
                if not mm:
                    gaps.append("filesystem_device_identity_unavailable")
                    continue
                try:
                    name = (Path("/sys/dev/block")/mm).resolve(strict=True).name
                except OSError:
                    gaps.append("filesystem_block_unavailable:"+mm)
                    continue
                if mount["type"] == "ext4" and name in ext4_by_device:
                    row = ext4_by_device[name]
                    expected = row.get("generation")
                    current = self.fingerprint(name)
                    if expected is None or current != expected:
                        gaps.append("filesystem_generation_unverified:"+name)
                        continue
                    storage_id = "fs:"+name
                    diagnostic_ids = [storage_id]
                else:
                    storage_id = "filesystem:"+mm
                    diagnostic_ids = []
                add_storage(storage_id, "filesystem", mm, name, diagnostic_ids)

            # Only the public LVM thin-pool object is retained. Its internal
            # tdata/tmeta/device-mapper stack is traversed, not published.
            if snapshot["capabilities"].get("lvm") == "unknown":
                gaps.append("lvm_inventory_unavailable")
            for row in lvm_rows:
                if str(row.get("segtype", "")).strip() != "thin-pool":
                    continue
                vg, lv = row.get("vg_uuid"), row.get("lv_uuid")
                major = str(row.get("lv_kernel_major", "")).strip()
                minor = str(row.get("lv_kernel_minor", "")).strip()
                if not vg or not lv or not major.isdigit() or not minor.isdigit():
                    gaps.append("lvm_thin_pool_identity_unavailable:"+str(row.get("lv_name")))
                    continue
                mm = major+":"+minor
                try:
                    name = (Path("/sys/dev/block")/mm).resolve(strict=True).name
                except OSError:
                    gaps.append("lvm_thin_pool_block_unavailable:"+str(row.get("lv_name")))
                    continue
                entry = entries_by_name.get(name)
                dm_uuid = read(entry/"dm"/"uuid") if entry is not None else None
                prefix = "LVM-"+vg.replace("-", "")+lv.replace("-", "")
                if not dm_uuid or not (dm_uuid == prefix or dm_uuid.startswith(prefix+"-")):
                    gaps.append("lvm_thin_pool_binding_unverified:"+str(row.get("lv_name")))
                    continue
                add_storage("lv:"+lv, "lvm_thin_pool", mm, name, ["lv:"+lv])

        if snapshot.get("mount_status") != "ok":
            gaps.append("mount_inventory_unavailable")

        # Deduplicate direct edges; many disks may back one pool and one disk
        # may back several logical storages.
        unique_links = {
            (item["from"], item["to"], item["relation"]): item
            for item in links
        }
        return {
            "collected_at": at,
            "boot": boot,
            "status": "partial" if gaps else "ok",
            "gaps": sorted(set(gaps)),
            "nodes": nodes,
            "links": list(unique_links.values()),
        }


def with_zfs_topology(topology, pools, capability, collected_at):
    """Refresh compact physical-disk -> ZFS-pool edges from verified vdev ownership."""
    if not topology or topology.get("stale"):
        return topology
    nodes = {key: value for key, value in topology["nodes"].items()
             if value.get("kind") != "zfs_pool"}
    links = [item for item in topology["links"]
             if item.get("to") not in topology["nodes"]
             or topology["nodes"][item["to"]].get("kind") != "zfs_pool"]
    disk_by_diagnostic = {
        diagnostic_id: node_id
        for node_id, node in nodes.items()
        if node.get("kind") == "physical"
        for diagnostic_id in node.get("diagnostic_ids", [])
    }
    gaps = []
    if capability == "ok":
        for pool in pools:
            pool_id = "zpool:"+pool["name"]
            nodes[pool_id] = {
                "kind": "zfs_pool",
                "diagnostic_ids": [pool_id],
                "collected_at": collected_at,
            }
            vdevs = pool.get("vdevs", [])
            member_ids = set(pool.get("member_ids", []))
            observed_ids = set()
            for index, vdev in enumerate(vdevs):
                has_child = index+1 < len(vdevs) and vdevs[index+1].get("depth", 0) > vdev.get("depth", 0)
                if has_child:
                    continue
                name = vdev.get("name", "")
                # Skip the pool root and group/container rows; leaves are the
                # actual vdevs whose identity must resolve to a local disk.
                if index == 0 and name == pool["name"]:
                    continue
                if re.match(r"^(mirror|raidz[123]?|draid[123]?|spare|logs|cache|special|dedup)([-:]|$)", name):
                    continue
                if not name.startswith("/dev/"):
                    if name:
                        gaps.append("zfs_member_unresolved:"+pool["name"]+":"+name)
                    continue
                disk_id = vdev.get("disk_id")
                node_id = disk_by_diagnostic.get(disk_id)
                if not disk_id or not node_id:
                    gaps.append("zfs_member_unresolved:"+pool["name"]+":"+name)
                    continue
                observed_ids.add(disk_id)
                links.append({"from": node_id, "to": pool_id, "relation": "backs"})
            if member_ids - observed_ids:
                gaps.append("zfs_member_binding_incomplete:"+pool["name"])
            if not observed_ids:
                gaps.append("zfs_members_unavailable:"+pool["name"])
    elif capability == "unknown":
        gaps.append("zfs_inventory_unavailable")
    base_gaps = [gap for gap in topology.get("gaps", []) if not gap.startswith("zfs_")]
    all_gaps = sorted(set(base_gaps+gaps))
    unique_links = {
        (item["from"], item["to"], item["relation"]): item
        for item in links
    }
    return {
        **topology,
        "nodes": nodes,
        "links": list(unique_links.values()),
        "gaps": all_gaps,
        "status": "partial" if all_gaps else "ok",
        "zfs_collected_at": collected_at,
    }


def filesystem_capacity(path):
    """One statvfs call; caller supplies a verified local path."""
    try:
        v = os.statvfs(path)
        return {"total_bytes": v.f_blocks*v.f_frsize, "available_bytes": v.f_bavail*v.f_frsize,
                "used_bytes": (v.f_blocks-v.f_bfree)*v.f_frsize,
                "inodes_total": v.f_files, "inodes_free": v.f_ffree}
    except OSError:
        return None

def decode_smart_report(rc, text):
    """Decode usable health-failure JSON; read errors and standby are unknown."""
    if rc is None or rc & 7:
        return None
    try:
        raw = json.loads(text)
        if isinstance(raw, dict):
            raw.setdefault("smartctl", {})["exit_status"] = rc
            return raw
    except (ValueError, AttributeError, TypeError):
        pass
    return None


def local_filesystems(paths, *, mounts=None):
    """Resolve configured, caller-verified local directories to mount facts.
    One statvfs per st_dev. Caller must exclude paths traversing remote symlinks.
    Unsupported mount types are unknown; consumer retains remote handling.
    """
    if mounts is None:
        raw = read("/proc/self/mountinfo")
        if raw is None:
            return None
        mounts = mountinfo(raw)
    mounts = sorted(mounts, key=lambda m: len(m["mountpoint"]), reverse=True)
    result, by_device = {}, {}
    for path in paths:
        path = str(path)
        if not Path(path).is_absolute():
            result[path] = None
            continue
        # Check lexical mount before resolving symlinks to avoid remote reads.
        mount = next((m for m in mounts if path == m["mountpoint"] or path.startswith(m["mountpoint"].rstrip("/")+"/")), None)
        if not mount or mount["type"] not in ("ext4", "xfs", "btrfs", "zfs", "vfat", "f2fs"):
            result[path] = None
            continue
        try:
            resolved = str(Path(path).resolve(strict=True))
            mount = next((m for m in mounts if resolved == m["mountpoint"] or resolved.startswith(m["mountpoint"].rstrip("/")+"/")), None)
            if not mount or mount["type"] not in ("ext4", "xfs", "btrfs", "zfs", "vfat", "f2fs"):
                result[path] = None
                continue
            device = os.stat(resolved).st_dev
            if device not in by_device:
                by_device[device] = filesystem_capacity(resolved)
            capacity = by_device[device]
            result[path] = {"mountpoint": mount["mountpoint"], "device": device, **capacity} if capacity else None
        except OSError:
            result[path] = None
    return result

def zfs_health(snapshot):
    """PBS-compatible summary of the existing zpool status observation."""
    status = snapshot.get("capabilities", {}).get("zfs")
    if status == "not_applicable":
        return {"status": "NOT_APPLICABLE", "pools": []}
    pools = [{"pool": p["name"], "health": p["health"],
              **({"capacity": p["capacity"]} if "capacity" in p else {}),
              "counter_warnings": p.get("counter_warnings", []),
              "scan_details": p.get("scan_details")}
             for p in snapshot.get("zfs", []) if p.get("name") and p.get("health")]
    if status != "ok" or not pools:
        return {"status": "UNKNOWN", "pools": pools}
    return {"status": "HEALTHY" if all(p["health"] == "ONLINE" for p in pools) else "DEGRADED",
            "pools": pools}
