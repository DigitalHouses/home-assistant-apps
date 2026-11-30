"""Read-only native PVE backup sources (8/9); explicit API fallback for unsupported data."""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from .pve_cache import parse_pve_vmlist
from .backup_files import parse_legacy_jobs, parse_pool_members, valid_pool_name

LOG = logging.getLogger(__name__)
_UPID = re.compile(r"UPID:([A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?):([0-9A-Fa-f]{8}):([0-9A-Fa-f]{8,9}):([0-9A-Fa-f]{8}):([^:\s/]+):([^:\s/]*):([^:\s/]+):")
_HEX = re.compile(r"[0-9A-Fa-f]{8}")
_SECTION = re.compile(r"([a-z][a-z0-9_-]*):\s+([A-Za-z0-9_.-]+)")
_OPTION = re.compile(r"\s+([a-zA-Z0-9_-]+)\s+(.+)")
_FIELDS = {"comment", "schedule", "storage", "node", "enabled", "all", "exclude", "vmid", "pool"}


def decode_upid(upid: str) -> dict:
    m = _UPID.fullmatch(upid)
    if not m:
        raise ValueError("invalid PVE UPID")
    node, pid, pstart, start, kind, ident, user = m.groups()
    return {"upid": upid, "node": node, "pid": int(pid, 16),
            "pstart": int(pstart, 16), "starttime": int(start, 16),
            "type": kind, "id": ident, "user": user}


class NativeBackupApi:
    """Adapter for the existing BackupReader GET contract, not a new API service."""

    def __init__(self, node, fallback, *, pve_root=Path("/etc/pve"),
                 task_root=Path("/var/log/pve/tasks")):
        self.node = node
        self.fallback = fallback
        self.pve_root = pve_root
        self.task_root = task_root
        self._fallback_paths = set()
        self._jobs_key = None
        self._jobs = None

    def __call__(self, argv):
        path = argv[2]
        try:
            result = self._native(path, argv[3:])
        except (OSError, ValueError, UnicodeError) as exc:
            category = path if not path.endswith("/log") else "task log"
            if category not in self._fallback_paths:
                LOG.warning("Native backup source %s unavailable (%s); using existing read-only PVE API", category, type(exc).__name__)
                self._fallback_paths.add(category)
            return self.fallback(argv)
        return result

    def _native(self, path, args):
        if path == "/cluster/backup":
            return self.jobs()
        if path == "/cluster/resources" and args[:2] == ["--type", "vm"]:
            return self.inventory()
        base = f"/nodes/{self.node}/tasks"
        if path == base:
            return self.tasks(int(args[args.index("--limit") + 1]))
        if path.startswith(base + "/") and path.endswith("/log"):
            upid = path[len(base) + 1:-4]
            return self.log(upid, int(args[args.index("--limit") + 1]))
        if path.startswith("/pools/"):
            return self.pool(path[len("/pools/"):])
        if path == "/pools" and args[:1] == ["--poolid"] and len(args) >= 2:
            return [self.pool(args[1])]
        raise ValueError("unsupported native endpoint")

    def _vmlist(self):
        raw = json.loads((self.pve_root / ".vmlist").read_text())
        if not isinstance(raw, dict) or not isinstance(raw.get("ids"), dict):
            raise ValueError("invalid PVE guest inventory")
        vmlist = parse_pve_vmlist(raw)
        if len(vmlist.guests) != len(raw["ids"]):
            raise ValueError("unsupported guest inventory entries")
        return vmlist

    def jobs(self):
        # Missing pmxcfs must not look like an empty backup configuration.
        self._vmlist()
        legacy = self.pve_root / "vzdump.cron"
        try:
            cron = legacy.read_bytes()
        except FileNotFoundError:
            cron = b""
        source = self.pve_root / "jobs.cfg"
        try:
            raw = source.read_text()
        except FileNotFoundError:
            raw = ""
        cache_key = (raw, cron)
        if cache_key == self._jobs_key:
            return self._jobs
        jobs = parse_legacy_jobs(cron)
        current = None
        seen = set()
        for line in raw.splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            m = _SECTION.fullmatch(line)
            if m:
                kind, ident = m.groups()
                if ident in seen:
                    raise ValueError("duplicate job ID")
                seen.add(ident)
                current = {"id": ident} if kind == "vzdump" else {}
                if kind == "vzdump":
                    jobs.append(current)
                continue
            m = _OPTION.fullmatch(line)
            if not m or current is None:
                raise ValueError("unrecognized job configuration")
            key, value = m.groups()
            if current and key in _FIELDS:
                if key in current:
                    raise ValueError("duplicate job option")
                current[key] = value.strip()
        self._jobs_key, self._jobs = cache_key, jobs
        return jobs

    def pool(self, name):
        if not valid_pool_name(name):
            raise ValueError("invalid pool ID")
        inventory = self._vmlist().guests
        # Never persist or publish unrelated users, ACLs, or tokens.
        pools = parse_pool_members((self.pve_root / "user.cfg").read_text(encoding="utf-8"))
        if name not in pools:
            raise ValueError("pool not found")
        members = []
        for vmid in sorted(pools[name]):
            item = inventory.get(str(vmid))
            if item is not None:
                members.append({"vmid": vmid, "type": "qemu" if item.kind == "vm" else "lxc",
                                "node": item.node})
        return {"poolid": name, "members": members}

    def inventory(self):
        # .vmlist gives authoritative membership; config supplies name even
        # for stopped guests. Avoid treating a failed config read as absence.
        guests = [i for i in self._vmlist().guests.values() if i.node == self.node]
        # Names are cheap config reads; do not cache across pmxcfs restarts or
        # assume that a guest rename necessarily advances the inventory version.
        rows = []
        for i in guests:
            directory = "qemu-server" if i.kind == "vm" else "lxc"
            cfg = self.pve_root / "nodes" / self.node / directory / (i.vmid + ".conf")
            name = ""
            for line in cfg.read_text().splitlines():
                if line.startswith("["):
                    break
                if line.startswith("name:" if i.kind == "vm" else "hostname:"):
                    name = line.split(":", 1)[1].strip()
                    break
            rows.append({"vmid": int(i.vmid), "node": self.node,
                         "type": "qemu" if i.kind == "vm" else "lxc", "name": name})
        return rows

    def tasks(self, limit):
        if not self.task_root.is_dir():
            raise FileNotFoundError("PVE task directory unavailable")
        rows = {}
        # Match the API's active-first, newest archive first enumeration.
        # Terminal archive records win over concurrent stale active records.
        for filename in ("active", "index", "index.1"):
            try:
                raw = (self.task_root / filename).read_text(encoding="utf-8")
            except FileNotFoundError:
                # As in PVE, a new installation or rotated index may be absent.
                continue
            lines = raw.splitlines()
            for line in (lines if filename == "active" else reversed(lines)):
                fields = line.split(maxsplit=1)
                if not fields:
                    continue
                task = decode_upid(fields[0])
                if task["node"] != self.node or task["type"] != "vzdump":
                    continue
                rest = fields[1].split(maxsplit=2 if filename == "active" else 1) if len(fields) == 2 else []
                if filename == "active":
                    if not rest or rest[0] not in ("0", "1"):
                        raise ValueError("invalid active record")
                    if rest.pop(0) == "1":
                        continue
                if rest:
                    if not _HEX.fullmatch(rest[0]):
                        raise ValueError("invalid task end time")
                    task["endtime"] = int(rest[0], 16)
                    if len(rest) > 1:
                        task["status"] = rest[1]
                elif filename == "active":
                    task["status"] = "RUNNING"
                prior = rows.get(task["upid"])
                if prior and ("endtime" in prior or "endtime" not in task):
                    continue
                rows[task["upid"]] = task
        return list(rows.values())[:limit]

    def log(self, upid, limit):
        task = decode_upid(upid)
        if task["node"] != self.node or task["type"] != "vzdump":
            raise ValueError("invalid backup log identity")
        shard = upid.split(":")[4][-1]
        path = self.task_root / shard / upid
        result = []
        with path.open(encoding="utf-8", errors="replace") as stream:
            for n, line in enumerate(stream, 1):
                if n > limit:
                    break
                result.append({"n": n, "t": line.rstrip("\r\n")})
        return result
