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
        if self.container or not re.fullmatch(r"sd[a-z]+|nvme\d+n\d+", name):
            return None
        if self.owned_devices is not None and name not in self.owned_devices:
            return None
        try:
            p = Path("/sys/class/block") / name
            info = (Path("/dev") / name).stat()
            real = p.resolve(strict=True)
            if not stat.S_ISBLK(info.st_mode) or "virtual" in real.parts:
                return None
            if read(p/"dev") != f"{os.major(info.st_rdev)}:{os.minor(info.st_rdev)}":
                return None
            ata = next((x for x in real.parts if re.fullmatch(r"ata\d+", x)), None)
            if not ata and not name.startswith("nvme"):
                return None
            if name.startswith("nvme") and not self.nvme_controller(name):
                return None
            if any(read(x/"driver_override") == "vfio-pci" for x in [real, *real.parents]):
                return None
            return name, ata
        except OSError:
            return None

    def devices(self):
        # /sys can expose the host inside LXC; a visible sysfs entry is not ownership.
        self._excluded_devices = []
        if self.container:
            return []
        devices = []
        for p in Path("/sys/class/block").glob("*"):
            item = self.owned_device(p.name)
            if item:
                devices.append(item)
            elif re.fullmatch(r"sd[a-z]+|nvme\d+n\d+", p.name):
                if self.owned_devices is None or p.name in self.owned_devices:
                    self._excluded_devices.append(p.name)
        return devices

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
            if not serial or not model:
                return None
            if report is not None and (str((report.get("device") or {}).get("protocol") or "").upper() != "NVME"
                    or str(report.get("serial_number", "")).strip() != serial
                    or str(report.get("model_name", "")).strip() != model):
                return None
            key = hashlib.sha256(json.dumps([serial, model, str(controller.parent)]).encode()).hexdigest()[:32]
            return controller_name, "nvme-controller:"+key
        except (OSError, AttributeError, TypeError):
            return None

    def scan_smart(self):
        """Existing consumer full-scan path; call only on its normal SMART schedule."""
        if self.container:
            return None
        rc, text = self.command(["smartctl", "--scan-open"], timeout=20)
        if rc != 0:
            return None
        entries = (line.split("#", 1)[0].split() for line in text.splitlines())
        return tuple(tuple(parts) for parts in entries if parts and parts[0].startswith("/dev/"))

    def read_smart_report(self, entry):
        """One full read; return fresh JSON on health bits, not on read failure."""
        if self.container:
            return None
        rc, text = self.command(["smartctl", "-a", "-j", *entry], timeout=25)
        return decode_smart_report(rc, text)

    def observe_smart(self, entry):
        """One consumer scan entry, with event-time local ownership evidence."""
        name = Path(entry[0]).name
        is_controller = bool(re.fullmatch(r"nvme\d+", name))
        before = self.nvme_controller(name) if is_controller else self.fingerprint(name) if self.owned_device(name) else None
        boot = read("/proc/sys/kernel/random/boot_id") if before else None
        raw = self.read_smart_report(entry)
        after = (self.nvme_controller(name, raw) if is_controller and raw is not None
                 else self.fingerprint(name) if before and not is_controller else None)
        generation = before if before and before == after else None
        try:
            facts = parse_smart(raw, device_path=entry[0]) if raw is not None else None
        except (TypeError, AttributeError, ValueError, KeyError):
            facts = None
        return {"report": raw, "facts": facts, "generation": generation, "boot": boot, "source": "local_smartctl", "observed_at": time.time()}

    def smart_read(self, name, ata):
        args = ["smartctl", "-a", "-j"]
        if ata:
            args += ["-n", "standby,3"]
        rc, text = self.command(args + ["/dev/"+name])
        data = decode_smart_report(rc, text)
        return data if data is not None and identity(data) else None

    def refresh_device(self, locator, expected_id=None):
        # Use cached binding but verify same generation before and after reading.
        name = self._device_map.get(locator)
        if name is None or (expected_id is not None and self._owned_ids.get(locator) != expected_id):
            return None
        actual = self.owned_device(name)
        generation = self.fingerprint(name)
        if not actual or generation is None or generation != self._fingerprints.get(name):
            return None
        if locator not in actual:
            controller = self.nvme_controller(name)
            if not controller or controller[0] != locator:
                return None
        raw = self.smart_read(*actual)
        if self.fingerprint(name) != generation or raw is None:
            return None
        if expected_id is not None:
            if expected_id.startswith("nvme-controller:"):
                current = self.nvme_controller(name)
                if not current or current != (locator, expected_id):
                    return None
            elif identity(raw) != expected_id:
                return None
        return raw

    def invalidate_topology(self):
        """Consumer calls on local block add/remove/change; no full scan here."""
        self._device_map.clear()
        self._fingerprints.clear()
        self._owned_ids.clear()
        self._journal_ownership.clear()

    def journal_scope(self, result, boot, *, inventory_started=None, resuming=False):
        # Polling journal fallback cannot retrospectively prove old ownership.
        # Only attribute intervals bounded by two identical observations.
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
        for row in result["kernel"]:
            try:
                timestamp = int(row["__MONOTONIC_TIMESTAMP"])
            except (KeyError, TypeError, ValueError):
                timestamp = -1
            fact = kernel_fact(str(row.get("MESSAGE", "")))
            if (fact and fact["code"] == "ata_link_down" and boot != self._journal_boot
                    and not resuming and fact["locator"] not in self._device_map):
                # Suppress unused ports in the initial boot replay only. An
                # unverified link-down later may mark loss of an owned device.
                row = {**row, "MESSAGE": ""}
            elif fact and (fact["locator"] not in verified
                           or timestamp < before[fact["locator"]][1]
                           or (inventory_started is not None and timestamp > inventory_started
                               and fact["code"] in ("ata_link_down", "ata_link_up"))):
                gap += 1
                if len(unattributed) < 64:
                    unattributed.append({"code": fact["code"], "layer": fact["layer"], "timestamp": row.get("__REALTIME_TIMESTAMP")})
                # Keep cursor progression, but do not attribute this evidence.
                row = {**row, "MESSAGE": ""}
            records.append(row)
        self._journal_ownership = {k:(v, before[k][1] if k in verified else now) for k,v in current.items()}
        self._journal_boot = boot
        result["kernel"] = records
        result["journal_locators"] = verified
        if gap:
            result["capabilities"]["kernel"] = "ownership_gap"
            detail = result.setdefault("capability_details", {}).setdefault("kernel", {})
            if detail.get("reason") == "bounded_journal_batch_full":
                detail["bounded_batch_full"] = True
            detail.update(reason="ownership_gap", unattributed_count=gap)
            result["unattributed_kernel_count"] = gap
            result["unattributed_kernel_facts"] = unattributed
        return result

    def collect(self, *, cursor=None, boot=None, smart_reports=None, capacity=True, logical=True, journal=True):
        """smart_reports: fresh observe_smart records keyed by block name; {} means no SMART reads.
        capacity=False leaves capacity to the caller; a mapping supplies mount facts.
        logical/journal=False omit those reads; omitted facts are not recoveries.
        """
        self.commands = 0
        actual_boot = read("/proc/sys/kernel/random/boot_id")
        result = {"boot": actual_boot, "smart": [], "zfs": [], "lvm": [], "ext4": [], "mounts": [],
                  "kernel": [], "owned_locators": {}, "expected_mounts": self.expected, "capabilities": {}}
        cap = result["capabilities"]
        details = result["capability_details"] = {}
        ext4_devices = {}
        ext4_seen = set()
        raw = read("/proc/self/mountinfo")
        result["mount_status"] = "ok" if raw is not None else "unknown"
        if raw is not None:
            result["mounts"] = mountinfo(raw)
        for m in result["mounts"]:
            if m["type"] not in ("ext4", "xfs", "btrfs", "zfs", "vfat", "f2fs"):
                # Avoid blocking on NFS/CIFS. Remote availability is a consumer check.
                continue
            if isinstance(capacity, dict):
                if m["mountpoint"] in capacity:
                    m["capacity"] = capacity[m["mountpoint"]]
            elif capacity and (m["mountpoint"] in self.expected or m["mountpoint"] == "/"):
                m["capacity"] = filesystem_capacity(m["mountpoint"])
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
        inventory_started = None
        if journal and not self.container and self.journal_fallback:
            inventory_started = int(time.clock_gettime(time.CLOCK_MONOTONIC) * 1_000_000)
        devices = self.devices()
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
        for name, ata in devices:
            fp = self.fingerprint(name)
            self._fingerprints[name] = fp
            self._device_map[name] = name
            controller = self.nvme_controller(name)
            device_controllers[name] = controller
            if controller and fp is not None:
                controllers.setdefault(controller, []).append(name)
            if ata and sum(port == ata for _, port in devices) == 1:
                self._device_map[ata] = name
        # Controller ownership does not depend on SMART being readable.
        # Ambiguous aliases fail closed; never map nvme0 to nvme0n1's disk ID.
        for (locator, obj), names in controllers.items():
            if sum(key[0] == locator for key in controllers) != 1:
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
            for name, observation in smart_reports.items():
                if scope is not None and name not in scope:
                    continue
                raw_report = observation.get("report")
                if observation.get("source") != "local_smartctl":
                    smart_reasons[name] = "unverified_source"
                elif not isinstance(raw_report, dict) or (raw_report.get("smartctl", {}).get("exit_status") or 0) & 7:
                    smart_reasons[name] = "missing_or_unusable_report"
                else:
                    local_reports[name] = raw_report
                    facts = observation.get("facts")
                    obj = facts.get("id") if facts else identity(raw_report)
                    if obj and obj in seen_ids:
                        continue
                    if obj:
                        seen_ids.add(obj)
                    result["smart"].append(raw_report)
                    if facts is not None:
                        parsed[id(raw_report)] = facts
        elif not self.container:
            smart_reasons.update((name, "unsupported_or_unverified_local_ownership")
                                 for name in getattr(self, "_excluded_devices", []))
        reports = {}
        for name, ata in devices:
            fp = self._fingerprints[name]
            controller = device_controllers[name]
            data = None
            if smart_reports is None:
                data = reports[controller] if controller in reports else self.smart_read(name, ata)
            else:
                # A native NVMe scan commonly supplies /dev/nvme0, not /dev/nvme0n1.
                # Do not rename the report or infer membership from its basename alone.
                key = name if name in local_reports else controller[0] if controller else name
                observation = smart_reports.get(key) or {}
                report = local_reports.get(key)
                if (report is not None and actual_boot and observation.get("boot") == actual_boot
                      and observation.get("generation") is not None
                      and observation["generation"] == (fp if key == name else controller)):
                    data = report
            if fp is None or fp != self.fingerprint(name) or (controller and controller != self.nvme_controller(name)):
                result["owned_locators"].pop(name, None)
                if controller:
                    result["owned_locators"].pop(controller[0], None)
                if smart_reports is None:
                    smart_reasons[name] = "generation_unverified_or_changed"
                continue
            if smart_reports is None and controller and controller not in reports:
                reports[controller] = data
                if data is not None:
                    result["smart"].append(data)
            obj = identity(data) if data is not None else None
            if not obj:
                if smart_reports is None:
                    smart_reasons[name] = "missing_or_unusable_report"
                # Keep only a previously verified same-generation binding.
                if (smart_reports is None or report is None) and fp == previous_fingerprints.get(name) and name in previous_ids:
                    if ata and self._device_map.get(ata) == previous_map.get(ata) == name and ata in previous_ids:
                        result["owned_locators"][ata] = previous_ids[ata]
                        result["owned_locators"][name] = previous_ids[name]
                    elif controller and previous_ids.get(controller[0]) == controller[1]:
                        result["owned_locators"][name] = previous_ids[name]
                continue
            if smart_reports is None and not controller:
                result["smart"].append(data)
            result["owned_locators"][name] = obj
            if ata and self._device_map.get(ata) == name:
                result["owned_locators"][ata] = obj
        for (locator, obj), names in controllers.items():
            if locator not in result["owned_locators"]:
                if smart_reports is None:
                    report = reports.get((locator, obj))
                    if report is not None:
                        result["smart"] = [x for x in result["smart"] if x is not report]
                for name in names:
                    result["owned_locators"].pop(name, None)
                    if smart_reports is None:
                        smart_reasons[name] = "controller_ownership_unverified"
        if result["smart"] and not smart_reasons:
            cap["smart"] = "ok"
        if self.container:
            details["smart"] = {"reason": "container"}
        elif smart_reasons:
            details["smart"] = {"reason": "incomplete_local_coverage", "devices": smart_reasons}
        elif not result["smart"]:
            details["smart"] = {"reason": "no_fresh_observation" if smart_reports is not None else "no_supported_local_devices"}
        cap["zfs"] = cap["lvm"] = "not_applicable" if self.container else "unknown"
        if self.container or not logical:
            details["zfs"] = {"reason": "container" if self.container else "not_collected"}
        if logical and not self.container:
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
                                name = Path(node["name"]).resolve(strict=True).name
                                block = Path("/sys/class/block")/name
                                if (block/"partition").exists():
                                    name = block.resolve().parent.name
                                obj = result["owned_locators"].get(name)
                                if obj and obj.startswith("disk:"):
                                    ids.add(obj)
                            except OSError:
                                pass
                        pool["member_ids"] = sorted(ids)
                else:
                    details["zfs"] = {"reason": "command_unavailable_or_failed", "exit_status": rc}
            else:
                cap["zfs"] = "not_applicable"
                details["zfs"] = {"reason": "zfs_not_active"}
            if any(Path("/sys/class/block").glob("dm-*")):
                rc, text = self.command(["lvs", "--reportformat", "json",
                    "-o", "vg_name,lv_name,lv_uuid,segtype,data_percent,metadata_percent,lv_attr,lv_health_status,lv_kernel_major,lv_kernel_minor"])
                if rc == 0:
                    try:
                        result["lvm"] = lvm_thin(text)
                        cap["lvm"] = "ok"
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
                        pass
        # Bounded journal fallback. Consumer can instead feed its existing event stream.
        # A full page may indicate loss of coverage: report gap, do not infer recovery.
        cap["kernel"] = "unknown"
        details["kernel"] = {"reason": "not_collected"}
        if journal and actual_boot and not self.container and self.journal_fallback:
            args = ["journalctl", "-k", "-b", "-o", "json", "--no-pager", "-n", "512"]
            if cursor and boot == actual_boot:
                args += ["--after-cursor", cursor]
            rc, text = self.command(args)
            if rc == 0:
                try:
                    records = [json.loads(line) for line in text.splitlines() if line.startswith("{")]
                    result["kernel"] = records
                    cap["kernel"] = "gap_possible" if len(records) >= 512 else "ok"
                    if len(records) >= 512:
                        details["kernel"] = {"reason": "bounded_journal_batch_full", "records": len(records)}
                    else:
                        details.pop("kernel", None)
                except ValueError:
                    details["kernel"] = {"reason": "invalid_journal_report"}
            else:
                details["kernel"] = {"reason": "command_unavailable_or_failed", "exit_status": rc}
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
        self._owned_ids = dict(result["owned_locators"])
        self._ownership_boot = actual_boot
        if parsed:
            result["_parsed_smart"] = [parsed.get(id(raw)) for raw in result["smart"]]
        result["subprocesses"] = self.commands
        if journal and not self.container and self.journal_fallback:
            self.journal_scope(result, actual_boot, inventory_started=inventory_started,
                               resuming=bool(cursor and boot == actual_boot))
        return result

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


def local_filesystems(paths):
    """Resolve configured, caller-verified local directories to mount facts.
    One statvfs per st_dev. Caller must exclude paths traversing remote symlinks.
    Unsupported mount types are unknown; consumer retains remote handling.
    """
    raw = read("/proc/self/mountinfo")
    if raw is None:
        return None
    mounts = sorted(mountinfo(raw), key=lambda m: len(m["mountpoint"]), reverse=True)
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
    pools = [{"pool": p["name"], "health": p["health"]} for p in snapshot.get("zfs", [])
             if p.get("name") and p.get("health")]
    if status != "ok" or not pools:
        return {"status": "UNKNOWN", "pools": pools}
    return {"status": "HEALTHY" if all(p["health"] == "ONLINE" for p in pools) else "DEGRADED",
            "pools": pools}
