"""Pure parsers for kernel messages and read-only filesystem reports."""
from __future__ import annotations
import re
import json

def kernel_fact(message):
    low = message.lower()
    match = re.search(r"\b(ata\d+)(?:\.\d+)?\b", low)
    ata = match.group(1) if match else None
    match = re.search(r"\b(?:dev |device |on |I/O error, dev )((?:sd[a-z]+|nvme\d+n\d+|dm-\d+)(?:p?\d+)?)\b", message, re.I)
    device = match.group(1) if match else None
    journal_abort = re.fullmatch(r"(?:jbd2:\s*)?aborting journal on device ([-\w.]+)-8\.?", low)
    if journal_abort:
        return {"layer": "filesystem", "code": "ext4_error", "locator": journal_abort.group(1)}
    if re.match(r"(?:jbd2:\s*)?aborting journal on device ", low):
        # Do not infer a filesystem from an external/unknown journal device.
        return None
    if "ext4-fs" in low or "jbd2" in low:
        m = re.search(r"\((?:device )?([^): ]+)", low)
        device = m.group(1) if m else device
        # The errors=remount-ro mount option is policy, not a fault.
        diagnostic = re.split(r"\bopts:|\berrors=\S+", low, maxsplit=1)[0]
        if re.search(r"(?:^|:\s*)re-?mount(?:ing|ed)?(?: filesystem)?(?: (?:read-only|readonly|r/o|ro)|-ro)\b", diagnostic):
            code = "ext4_read_only"
        elif any(x in diagnostic for x in ("error", "abort", "corrupt")):
            code = "ext4_error"
        else:
            return None
        return {"layer": "filesystem", "code": code, "locator": device}
    if "device-mapper" in low and any(x in low for x in ("error", "fail", "out of data", "out of metadata", "read-only")):
        m = re.search(r"\b(\d+:\d+)\b", low)
        return {"layer": "logical", "code": "device_mapper_error", "locator": m.group(1) if m else device}
    if ata:
        if any(x in low for x in ("ata bus error", "handshake", "handshk", "badcrc", "icrc", "10b8b", "crc error")):
            code = "ata_transport_error"
        elif "hard resetting link" in low or "soft resetting link" in low:
            code = "ata_link_reset"
        elif re.match(r"^ata\d+(?:\.\d+)?:\s*sata link down\b", low):
            code = "ata_link_down"
        elif "sata link up" in low:
            code = "ata_link_up"
        elif ("ncq" in low or "fpdma" in low) and (
            re.search(r"\b(?:fail(?:ed|ure)?|timeout|timed out|abort(?:ed)?)\b", low)
            or re.search(r"\bncq (?:command )?error\b(?! (?:log|handling|reporting|recovery))", low)):

            code = "ata_ncq_error"
        else:
            code = None
        if code:
            return {"layer": "interface", "code": code, "locator": ata}
    # A controller log prefix is not a namespace name. Do not infer which
    # namespace experienced a controller reset/timeout.
    controller = re.match(r"^nvme\s+(nvme\d+):\s*(.*)", low)
    if controller:
        name, body = controller.groups()
        if re.fullmatch(r"shutdown timeout set to \d+ seconds?\.?", body.strip()):
            return None
        if re.search(r"\b(?:controller reset (?:complete|completed|successful|succeeded)|reset controller successfully)\b", body):
            return {"layer": "controller", "code": "nvme_controller_recovered", "locator": name}
        if re.search(r"\b(?:timeout|timed out|reset(?:ting)? controller|controller reset|abort(?:ed)?|(?:i/o|io) error|controller is down|controller (?:failed|fatal))\b", body):
            return {"layer": "controller", "code": "nvme_controller_fault", "locator": name}
        return None
    if ("i/o error" in low or "io error" in low) or ("nvme" in low and any(x in low for x in ("timeout", "reset", "abort", "error"))):
        return {"layer": "block", "code": "block_io_error", "locator": device}
    return None

def zfs_data_error_state(text):
    """An error log is independent of availability, and is not a live I/O rate."""
    if not isinstance(text, str):
        return "unknown", None
    text = text.strip()
    if re.fullmatch(r"No known data errors\.?|0 data errors(?:,.*)?", text, re.I):
        return "clear", 0
    match = re.fullmatch(r"(\d+) data errors?(?:,.*)?", text, re.I)
    if match:
        n = int(match.group(1))
        return ("present" if n else "clear"), n
    if re.match(r"Permanent errors have been detected\b", text, re.I):
        return "present", None
    return "unknown", None

def zfs_scan_details(lines):
    """Native scan report; distinguish completion from cancellation/resilver."""
    summary = " ".join(lines)
    first = lines[0] if lines else ""
    kind = "scrub" if first.startswith("scrub ") else "resilver" if first.startswith("resilver") else None
    state = "unknown"
    if first == "none requested":
        state = "none"
    elif kind:
        if "paused" in first:
            state = "paused"
        elif "in progress" in first:
            state = "running"
        elif "canceled" in first or "cancelled" in first:
            state = "canceled"
        elif re.search(r"\bwith \d+ errors?\b", first):
            state = "completed"
    progress = re.search(r"(\d+(?:\.\d+)?)% done", summary) if state in ("running", "paused") else None
    errors = re.search(r"\bwith (\d+) errors?\b", first) if state == "completed" else None
    repaired = re.search(r"\bscrub repaired (\S+)", first) if kind == "scrub" and state == "completed" else None
    return {"kind": kind, "state": state,
            "progress_percent": float(progress[1]) if progress else None,
            "errors": int(errors[1]) if errors else None,
            "repaired": repaired[1] if repaired else None,
            "summary": summary or None}


def zfs_status(text):
    """Parse LC_ALL=C zpool status -P; retain tree levels and explicit errors."""
    pools = []
    p = None
    in_config = False
    in_scan = False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("pool:"):
            p = {"name": s[5:].strip(), "health": None, "vdevs": [], "scan": None, "data_errors": None}
            pools.append(p); in_config = False; in_scan = False
        if p is None:
            continue
        if s.startswith("state:"):
            p["health"] = s[6:].strip()
        elif s.startswith("scan:"):
            p["scan"] = s[5:].strip()
            p["_scan_lines"] = [p["scan"]]
            in_scan = True
        elif s.startswith("config:"):
            in_config = True
            in_scan = False
        elif s.startswith("errors:"):
            p["data_errors"] = s[7:].strip()
            in_config = False
            in_scan = False
        elif in_scan:
            if s and line[:1].isspace():
                p["_scan_lines"].append(s)
            else:
                in_scan = False
        elif in_config:
            m = re.match(r"^(\s*)(\S+)\s+(ONLINE|DEGRADED|FAULTED|OFFLINE|UNAVAIL|REMOVED|SUSPENDED|AVAIL|INUSE)\s+(\S+)\s+(\S+)\s+(\S+)(?:\s+(\d+))?", line)
            if m:
                indent, name, state, read, write, cksum, slow = m.groups()
                p["vdevs"].append({"name": name, "depth": len(indent.expandtabs(8)), "health": state,
                                   "read": int(read) if read.isdigit() else None, "write": int(write) if write.isdigit() else None,
                                   "cksum": int(cksum) if cksum.isdigit() else None,
                                   "slow": int(slow) if slow is not None else None})
    for p in pools:
        p["scan_details"] = zfs_scan_details(p.pop("_scan_lines", []))
        p["data_error_state"], p["data_error_count"] = zfs_data_error_state(p["data_errors"])
        nodes = p["vdevs"]
        groups = [x for x in nodes if re.match(r"^(mirror|raidz[123]?|draid[123]?)[-:]", x["name"])]
        # A mixed topology is not evidence of end-to-end redundancy.
        root = nodes[0] if nodes else None
        children = [x for x in nodes[1:] if root and x["depth"] > root["depth"]]
        top_depth = min((x["depth"] for x in children), default=None)
        top = [x for x in children if x["depth"] == top_depth]
        p["redundancy"] = ("configured" if top and all(x in groups for x in top)
                           else "none" if top and not any(x in groups for x in top)
                           else "mixed" if top else "unknown")
        scrub = re.search(r"\bscrub repaired .* with (\d+) errors?\b", p["scan"] or "")
        p["scrub_clean"] = int(scrub.group(1)) == 0 if scrub else None
    return pools

def lvm_thin(text):
    rows = (json.loads(text) if isinstance(text, str) else text)["report"]
    result = []
    for report in rows:
        for lv in report.get("lv", []):
            if str(lv.get("segtype", "")).strip() != "thin-pool":
                continue
            def pct(key):
                try:
                    value = float(lv[key])
                    return value if 0 <= value <= 100 else None
                except (KeyError, ValueError, TypeError):
                    return None
            result.append({"id": lv.get("lv_uuid"), "vg": lv.get("vg_name"), "name": lv.get("lv_name"),
                           "data_percent": pct("data_percent"), "metadata_percent": pct("metadata_percent"),
                           "attr": lv.get("lv_attr"), "health": lv.get("lv_health_status"),
                           "major_minor": (str(lv["lv_kernel_major"]).strip()+":"+str(lv["lv_kernel_minor"]).strip()
                                           if str(lv.get("lv_kernel_major","")).strip().isdigit()
                                           and str(lv.get("lv_kernel_minor","")).strip().isdigit() else None)})
    return result

def unescape_mount(s):
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), s)

def mountinfo(text):
    out = []
    for line in text.splitlines():
        if " - " not in line:
            continue
        left, right = line.split(" - ", 1)
        a, b = left.split(), right.split()
        if len(a) < 6 or len(b) < 3:
            continue
        out.append({"id": a[0], "major_minor": a[2], "root": unescape_mount(a[3]),
                    "mountpoint": unescape_mount(a[4]), "type": b[0],
                    "source": unescape_mount(b[1]), "read_only": "ro" in a[5].split(",") or "ro" in b[2].split(",")})
    return out


def zfs_event_requires_refresh(message):
    """Recognize native ZED syslog records, not arbitrary kernel text.

    Caller selects the local zed journal source; mark ZFS due in its existing
    loop. Never collect from the event-reader callback.
    """
    match = re.match(r"^eid=\d+ class=([\w.-]+)(?:\s|$)", str(message))
    if not match:
        return False
    event = match.group(1)
    return event in ("zpool", "statechange", "config_sync", "pool_import", "pool_export",
                     "pool_destroy", "checksum", "io", "data", "deadman", "delay",
                     "probe_failure") or event.startswith(("vdev_", "scrub_", "resilver_"))
