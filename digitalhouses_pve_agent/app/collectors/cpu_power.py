"""Average CPU package power from read-only Linux powercap energy counters."""
from __future__ import annotations

import math
import re
import time
from pathlib import Path


class CpuPackagePower:
    """One baseline per sample; never substitute zero for unavailable energy.

    Only top-level package domains are summed, excluding core/DRAM/uncore
    subdomains and duplicate MMIO backends. A missed or invalid sample
    invalidates the baseline. A plausible single counter rollover is supported.
    """
    def __init__(self, sys_root=Path("/sys"), *, monotonic=time.monotonic):
        self.root = sys_root / "class/powercap"
        self.monotonic = monotonic
        self.previous = None

    def _snapshot(self):
        domains = {}
        for path in self.root.iterdir():
            if not re.fullmatch(r"(?:intel|amd)-rapl:[0-9]+", path.name):
                continue
            name = (path / "name").read_text().strip()
            if not re.fullmatch(r"package-[0-9]+", name):
                continue
            if name in domains:
                raise ValueError("duplicate package domain")
            energy = int((path / "energy_uj").read_text())
            maximum = int((path / "max_energy_range_uj").read_text())
            if not 0 <= energy < maximum or maximum <= 0:
                raise ValueError("invalid package counter")
            domains[name] = (path.name, energy, maximum)
        if not domains:
            raise ValueError("no supported CPU package domains")
        return domains

    def sample(self) -> float | None:
        try:
            current = self._snapshot()
            now = self.monotonic()
            if not math.isfinite(now):
                raise ValueError("invalid monotonic clock")
        except (OSError, ValueError, UnicodeError):
            self.previous = None
            return None
        previous, self.previous = self.previous, (now, current)
        if previous is None:
            return None
        before, old = previous
        elapsed = now - before
        if not 0 < elapsed <= 60 or old.keys() != current.keys():
            return None
        total = 0
        for name, (identity, energy, maximum) in current.items():
            old_identity, prior, old_maximum = old[name]
            if identity != old_identity or maximum != old_maximum:
                return None
            delta = energy - prior
            if delta < 0:
                # A decrease away from the counter boundary is ambiguous
                # (reset/rebind); do not publish a spurious power spike.
                if prior < 0.9 * maximum or energy > 0.1 * maximum:
                    return None
                delta += maximum
            watts = delta / 1_000_000 / elapsed
            if not math.isfinite(watts) or watts > 1000:
                return None
            total += delta
        return round(total / 1_000_000 / elapsed, 2)
