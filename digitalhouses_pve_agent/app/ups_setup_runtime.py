"""Read-only NUT and USB diagnostics, including unconfigured hosts."""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .config import load_config
from .ups_setup import setup_snapshot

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

    def close(self) -> None:
        self.worker.shutdown(wait=False, cancel_futures=True)

    def _inspect(self):
        return setup_snapshot(load_config(self.config_path), state_dir=self.state_dir)

    def tick(self) -> None:
        now = time.monotonic()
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
        if self.future is None and now - self.last_inspected >= REFRESH_SECONDS:
            self.future = self.worker.submit(self._inspect)
