"""Single-writer persistence; evidence and delivery remain local to consumer."""
from __future__ import annotations
import json
import os
import tempfile
import time
from pathlib import Path

class StateLimitError(RuntimeError):
    pass

class State:
    max_pending = 1024
    max_objects = 1024
    max_bytes = 8 * 1024 * 1024
    retention_seconds = 30 * 86400
    def __init__(self, path):
        self.path = Path(path)
        self.data = {"schema": 1, "baselines": {}, "active": {}, "seen": [], "pending": [], "cursor": None, "boot": None, "baseline_seen": {}}
        self.load_status = "new"
        try:
            with self.path.open("rb") as f:
                raw = f.read(self.max_bytes+1)
            if len(raw) > self.max_bytes:
                raise ValueError("state size")
            saved = json.loads(raw)
            if saved.get("schema") != 1 or not all(isinstance(saved.get(k), t) for k,t in
                    (("baselines", dict), ("active", dict), ("seen", list))) or not isinstance(saved.get("pending", []), list):
                raise ValueError("state schema")
            self.data.update(saved)
            if not isinstance(self.data["baseline_seen"], dict):
                raise ValueError("baseline timestamps")
            if any(len(self.data[k]) > self.max_objects for k in ("baselines", "active")) or len(self.data["pending"]) > self.max_pending:
                raise ValueError("state object count")
            if any(not isinstance(v, dict) or not isinstance(v.get("event"), dict)
                   or not isinstance(v.get("signature"), list) or len(v["signature"]) != 3
                   for v in self.data["active"].values()):
                raise ValueError("incident shape")
            if any(not isinstance(e, dict) or not isinstance(e.get("event_id"), str) for e in self.data["pending"]):
                raise ValueError("pending shape")
            self.load_status = "ok"
        except FileNotFoundError:
            pass
        except (ValueError, OSError, TypeError, AttributeError):
            self.load_status = "unknown"
            self.data = {"schema": 1, "baselines": {}, "active": {}, "seen": [], "pending": [],
                         "cursor": None, "boot": None, "baseline_seen": {}}
            # Do not silently replace unreadable/corrupt state.
    def save(self):
        if self.load_status == "unknown":
            raise RuntimeError("storage state unavailable; explicit operator recovery required")
        payload = json.dumps(self.data, sort_keys=True, allow_nan=False).encode()
        if len(payload) > self.max_bytes:
            raise StateLimitError("serialized state limit")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".storage-")
        try:
            with os.fdopen(fd, "wb") as file:
                file.write(payload)
                file.flush(); os.fsync(file.fileno())
            os.replace(tmp, self.path)
            try:
                dfd = os.open(self.path.parent, os.O_DIRECTORY)
                try:
                    os.fsync(dfd)
                finally:
                    os.close(dfd)
            except OSError:
                # Replace may already be visible. Do not claim rollback or send
                # from an ambiguous state; a new instance must reload durable disk.
                self.load_status = "unknown"
                raise
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
    def compact(self, now):
        cutoff = now - self.retention_seconds
        protected = {e["event_id"] for e in self.data["pending"]}
        active = self.data["active"]
        for key, row in list(active.items()):
            event = row["event"]
            if (row["signature"][2] == "recovered" and event["event_id"] not in protected
                and event.get("last_seen", event["timestamp"]) < cutoff):
                del active[key]
        events = [row["event"] for row in active.values()] + self.data["pending"]
        objects = {e["object_id"] for e in events}
        objects.update(e.get("facts", {}).get("vdev_id") for e in events
                       if e.get("code") == "zfs_counter_growth")
        for key, at in list(self.data["baseline_seen"].items()):
            if at < cutoff and key not in objects:
                self.data["baselines"].pop(key, None)
                del self.data["baseline_seen"][key]
        self.data["seen"] = self.data["seen"][-4096:]
        if len(self.data.get("mount_baselines", {})) > self.max_objects:
            raise StateLimitError("mount baseline limit")

    def delta(self, disk, counters, sources, at=None, *, session=None, session_keys=(), generation=None):
        if not disk:
            return {}
        at = time.time() if at is None else at
        if disk not in self.data["baselines"] and len(self.data["baselines"]) >= self.max_objects:
            self.compact(at)
            if len(self.data["baselines"]) >= self.max_objects:
                raise StateLimitError("counter baseline limit")
        if disk not in self.data["baseline_seen"] or at - self.data["baseline_seen"][disk] >= 86400:
            self.data["baseline_seen"][disk] = at
        previous = self.data["baselines"].setdefault(disk, {})
        out = {}
        for key, value in counters.items():
            source = sources.get(key)
            old = previous.get(key)
            scoped = session is not None and key in session_keys
            same_source = old and old["source"] == source
            if scoped:
                same_session = same_source and old.get("session") == session
                current_generation = list(generation) if isinstance(generation, (tuple, list)) else generation
                if same_session and current_generation is None and old.get("generation") is not None:
                    continue  # unavailable generation is not a replacement
                comparable = same_session and old.get("generation") == current_generation
            else:
                comparable = same_source
            if comparable:
                before = old["value"]
                out[key] = {"previous": before, "current": value,
                            "delta": value - before if value >= before else None,
                            "status": "increase" if value > before else "unchanged" if value == before else "reset_or_wrap"}
            else:
                out[key] = {"previous": None, "current": value, "delta": None, "status": "baseline"}
            previous[key] = {"value": value, "source": source}
            if scoped:
                previous[key].update(session=session, generation=current_generation)
        return out
