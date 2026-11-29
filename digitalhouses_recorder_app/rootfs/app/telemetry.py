"""Recorder App adapter; DH Lib Telemetry owns protocol, identity and scheduling."""
from __future__ import annotations

import json
import logging
import re
import threading
import urllib.request

from dh_lib_telemetry import TelemetryClient, STATE_FILE, HTTP_TIMEOUT_SECONDS

PRODUCT = "digitalhouses_recorder_app"
LOG = logging.getLogger(__name__)


def canonical_release(version: str, *, opener=urllib.request.urlopen) -> bool:
    if not re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", version):
        return False
    tag = PRODUCT + "-v" + version
    request = urllib.request.Request(
        "https://api.github.com/repos/DigitalHouses/home-assistant-apps/releases/tags/" + tag,
        headers={"Accept": "application/vnd.github+json", "User-Agent": PRODUCT},
    )
    with opener(request, timeout=5) as response:
        release = json.load(response)
    return (
        release.get("tag_name") == tag
        and release.get("draft") is False
        and release.get("prerelease") is False
        and bool(release.get("published_at"))
    )


class TelemetryRunner:
    """Reuse the existing worker; release verification is independent of UI updates."""

    def __init__(self, client: TelemetryClient, *, check_seconds=60.0,
                 release_check=canonical_release):
        self.client = client
        self.check_seconds = check_seconds
        self.release_check = release_check
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, name="dh-recorder-telemetry", daemon=False
        )
        self._thread.start()

    def _run(self) -> None:
        if not self.client.enabled:
            return
        while not self._stop.is_set() and not self.client.released:
            try:
                self.client.released = self.release_check(self.client.version)
            except Exception:
                LOG.warning("Telemetry release verification unavailable")
                self.client.delivery_status = "warning"
            else:
                self.client.delivery_status = "unknown" if self.client.released else "disabled"
            if not self.client.released and self._stop.wait(3600):
                return
        while not self._stop.is_set():
            if self.client.tick():
                LOG.info("Telemetry heartbeat sent: product=%s version=%s", PRODUCT, self.client.version)
            self._stop.wait(self.check_seconds)

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join()
