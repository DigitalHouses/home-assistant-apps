"""Read-only NUT and USB diagnostics, including unconfigured hosts."""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .config import load_config
from .ups_setup import setup_snapshot
from .ups_nut import NutReadError

LOG = logging.getLogger(__name__)
REFRESH_SECONDS = 120.0


class UpsDiagnostics:
    def __init__(self, bridge, *, config_path: Path, state_dir: Path) -> None:
        self.bridge = bridge
        self.config_path = config_path
        self.state_dir = state_dir
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="dh-ups-diagnostics")
        self.future = None
        self.last_inspected = -REFRESH_SECONDS
        self.latest = None
        self.publish_pending = False
        self.last_source = None
        self.refresh_needed = True

    def close(self) -> None:
        self.worker.shutdown(wait=False, cancel_futures=True)

    def _inspect(self, snapshot):
        def cached_reader(_config):
            if snapshot is None:
                raise NutReadError("UPS telemetry unavailable")
            return snapshot
        return setup_snapshot(load_config(self.config_path), state_dir=self.state_dir,
                              ups_reader=cached_reader)

    def tick(self, ups_runtime) -> None:
        now = time.monotonic()
        snapshot = (ups_runtime.last_snapshot if ups_runtime is not None
                    and ups_runtime.nut_available else None)
        source = (ups_runtime.config.name if ups_runtime is not None else None,
                  snapshot is not None)
        if source != self.last_source:
            self.last_source = source
            self.refresh_needed = True
        if self.future is not None and self.future.done():
            try:
                self.latest = self.future.result()
            except Exception:
                LOG.exception("UPS diagnostics unavailable")
                self.latest = {"state": "unknown", "issues": ["Preflight UPS/NUT unavailable"]}
            self.future = None
            self.last_inspected = now
            self.publish_pending = True
        if self.bridge.reconnect_requested.is_set():
            self.publish_pending = True
        if self.latest is not None and self.publish_pending and self.bridge.connected.is_set():
            # A failed PUBACK must not delay the monitoring loop on every tick.
            self.publish_pending = False
            self.bridge.publish_ups_setup_state(self.latest)
        if self.future is None and (self.refresh_needed or now - self.last_inspected >= REFRESH_SECONDS):
            self.refresh_needed = False
            self.future = self.worker.submit(self._inspect, snapshot)
