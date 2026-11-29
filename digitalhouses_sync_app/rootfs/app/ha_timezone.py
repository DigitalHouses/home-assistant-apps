"""Product logging formatter and compatibility adapter for shared timezone."""
from datetime import datetime
import logging
from pathlib import Path
from zoneinfo import ZoneInfo
from dh_lib_ha.timezone import HATimezone as SharedTimezone, valid_zone

class HATimezone(SharedTimezone):
    def __init__(self, resolve, cache=Path("/data/ha_timezone")):
        super().__init__(cache)
        self.resolve = resolve

    def refresh(self):
        return super().refresh(self.resolve)

class HAFormatter(logging.Formatter):
    def __init__(self, source):
        super().__init__("%(asctime)s %(levelname)s %(message)s")
        self.source = source

    def formatTime(self, record, datefmt=None):
        zone, fallback = self.source.snapshot()
        stamp = datetime.fromtimestamp(record.created, ZoneInfo(zone)).isoformat(timespec="milliseconds")
        return stamp + (" (UTC fallback)" if fallback else "")
