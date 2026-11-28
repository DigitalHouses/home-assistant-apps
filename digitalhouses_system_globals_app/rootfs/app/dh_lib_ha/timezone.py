"""HA-authoritative timezone; product owns instance, cache path and refresh."""
import logging
import os
from pathlib import Path
import tempfile
from threading import Lock
from zoneinfo import ZoneInfo

LOG = logging.getLogger(__name__)


def valid_zone(value):
    if not isinstance(value, str) or not value or len(value) > 128:
        return None
    if value in ("localtime", "posixrules") or value.startswith(("posix/", "right/")):
        return None
    try:
        ZoneInfo(value)
    except (ValueError, KeyError, OSError):
        return None
    return value


class HATimezone:
    def __init__(self, cache):
        self.cache = Path(cache)
        self._lock = Lock()
        try:
            self._last = valid_zone(self.cache.read_text(encoding="utf-8").strip())
        except (OSError, UnicodeError):
            self._last = None
        self._persisted = self._last

    def snapshot(self):
        """(IANA timezone, is_fallback); no I/O."""
        last = self._last
        return last or "UTC", last is None

    def update(self, value):
        """Use an already fetched Core config timezone; no duplicate request."""
        with self._lock:
            return self._update(value)

    def refresh(self, resolve):
        """Invoke existing Core API callable; preserve last valid value on failure."""
        with self._lock:
            try:
                value = resolve()
            except Exception:
                value = None
            return self._update(value)

    def _update(self, value):
        zone = valid_zone(value)
        if zone is None:
            return self.snapshot()
        self._last = zone
        if self._persisted == zone:
            return self.snapshot()
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                    dir=self.cache.parent, prefix=".ha-timezone-", delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(zone + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.cache)
            self._persisted = zone
        except (OSError, UnicodeError):
            LOG.warning("Unable to persist HA timezone; current value retained in memory")
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass
        return self.snapshot()
