"""Durable package restart evidence. Never infer a boot from a reconnect."""
from pathlib import Path
import json
import math
import logging
import time
from apply_service import _save_json

LOG = logging.getLogger(__name__)


def core_started_at(root, core):
    """Read native HA runner metadata twice around a fresh Core health query.

    No writes to the HA lock file. Unsupported/missing metadata fails closed.
    """
    def read():
        path = Path(root) / ".ha_run.lock"
        if path.is_symlink() or not path.is_file():
            return None
        with path.open("rb") as stream:
            obj = json.loads(stream.read(4096))
        value = obj.get("start_ts")
        if obj.get("version") != 1 or type(value) not in (int, float):
            return None
        if not math.isfinite(value) or not 0 < value <= time.time():
            return None
        return value
    try:
        before = read()
        if before is None:
            return None
        config = core.config()
        after = read()
        if (before == after and config.get("state") == "RUNNING"
                and config.get("recovery_mode") is not True
                and config.get("safe_mode") is not True):
            return after
    except Exception:
        pass
    return None


class RestartRequired:
    """Applied transaction manifests are durable source; watermark is a proven boot."""
    def __init__(self, root, data):
        self.root, self.data = Path(root), Path(data)
        self.file = self.data / "restart-ack.json"
        self.ack = 0.0
        try:
            value = json.loads(self.file.read_text())["started_at"]
            if type(value) in (int, float) and math.isfinite(value) and 0 < value <= time.time():
                self.ack = value
        except (OSError, ValueError, TypeError, KeyError):
            pass
        self.pending = []
        self.refresh()

    def refresh(self):
        pending = []
        for file in sorted(self.data.glob("tx-*/manifest.json")):
            if file.is_symlink() or file.parent.is_symlink():
                continue
            try:
                item = json.loads(file.read_text())
                stamp = item.get("package_applied_at")
                if (item.get("state") == "applied" and type(stamp) in (int, float)
                        and math.isfinite(stamp) and stamp >= self.ack):
                    pending.append({"path": item["path"], "product": item.get("product", "digitalhouses_sync_app"),
                                    "changed_at": stamp, "transaction": file.parent.name})
            except (OSError, ValueError, KeyError, TypeError):
                LOG.warning("Unable to read package transaction metadata")
        self.pending = pending
        return self.snapshot()

    def snapshot(self):
        return [dict(item) for item in self.pending]

    def confirm(self, core):
        if not self.pending:
            return []
        stamp = core_started_at(self.root, core)
        if stamp is None or stamp <= self.ack:
            return []
        cleared = [item for item in self.pending if item["changed_at"] < stamp]
        if not cleared:
            return []
        self.data.mkdir(parents=True, exist_ok=True)
        _save_json(self.file, {"started_at": stamp})
        self.ack = stamp
        self.refresh()
        return cleared
