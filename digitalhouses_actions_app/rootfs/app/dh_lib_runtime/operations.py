"""One volatile foreground operation, owned and driven by the App."""
import math
import time
from datetime import datetime, timezone
from threading import RLock


def _now():
    return datetime.now(timezone.utc).isoformat()


def _empty():
    return dict(state="idle", started_at=None, finished_at=None,
                duration_seconds=None, error=None)


class Operations:
    """Call begin/finish/tick from the existing operation owner.

    No I/O, timer, publisher or worker. The owner serializes work and
    publication, and supplies safe diagnostic error text.
    """
    def __init__(self, names=("refresh", "check"), *, clock=time.monotonic, now=_now):
        self._names = frozenset(names)
        if not self._names or any(not isinstance(n, str) or not n for n in self._names):
            raise ValueError("Invalid operation names")
        self._clock, self._now = clock, now
        self._lock = RLock()
        self._card = dict(_empty(), operation=None)
        self._records = {name: _empty() for name in self._names}
        self._started = self._clear_at = None

    def begin(self, name):
        with self._lock:
            if name not in self._names:
                raise ValueError("Unsupported operation")
            if self._card["state"] == "running":
                return False
            start, stamp = self._clock(), self._now()
            record = dict(_empty(), state="updating", started_at=stamp)
            self._records[name] = record
            self._card = dict(record, state="running", operation=name)
            self._started, self._clear_at = start, None
            return True

    def finish(self, name, *, error=None, measured_seconds=None):
        with self._lock:
            if self._card["state"] != "running" or self._card["operation"] != name:
                return False
            if error is not None and (not isinstance(error, str) or not error.strip()):
                raise ValueError("Error must be safe nonempty diagnostic text")
            end = self._clock()
            duration = end - self._started if measured_seconds is None else float(measured_seconds)
            if not math.isfinite(duration) or duration < 0:
                raise ValueError("Invalid operation duration")
            record = dict(state="error" if error else "idle",
                          started_at=self._card["started_at"], finished_at=self._now(),
                          duration_seconds=round(duration, 3), error=error)
            self._records[name] = record
            self._card = dict(record, state="error" if error else "success", operation=name)
            self._started = None
            self._clear_at = None if error else end + 5
            return True

    def tick(self):
        """Expire a success result once, using the App's existing event loop."""
        with self._lock:
            if self._clear_at is None or self._clock() < self._clear_at:
                return False
            self._card = dict(_empty(), operation=None)
            self._clear_at = None
            return True

    def snapshot(self):
        with self._lock:
            return {"card": dict(self._card),
                    "operations": {name: dict(record) for name, record in self._records.items()}}

    def clear_error(self, name):
        """Only on authoritative recovery; never for UI bookkeeping."""
        with self._lock:
            if name not in self._names:
                raise ValueError("Unsupported operation")
            if self._records[name]["state"] != "error":
                return False
            self._records[name] = _empty()
            if self._card["state"] == "error" and self._card["operation"] == name:
                self._card = dict(_empty(), operation=None)
            return True
