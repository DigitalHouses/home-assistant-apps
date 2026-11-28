"""DH Sync telemetry worker; protocol and state are owned by DH Lib Telemetry."""
import json
import logging
import re
import threading
import urllib.request

from dh_lib_telemetry import TelemetryClient

PRODUCT = "digitalhouses_sync_app"
LOG = logging.getLogger(__name__)


def canonical_release(version):
    if not re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", version):
        return False
    tag = PRODUCT + "-v" + version
    req = urllib.request.Request(
        "https://api.github.com/repos/DigitalHouses/home-assistant-apps/releases/tags/" + tag,
        headers={"Accept": "application/vnd.github+json", "User-Agent": PRODUCT},
    )
    with urllib.request.urlopen(req, timeout=5) as res:
        release = json.load(res)
    return release.get("tag_name") == tag and release.get("draft") is False and release.get("prerelease") is False


class TelemetryRunner:
    def __init__(self, *, enabled, version, check_seconds=60, release_check=canonical_release):
        self.client = TelemetryClient(product=PRODUCT, version=version, enabled=enabled, released=False)
        if enabled:
            self.client.delivery_status = "unknown"
        self.check_seconds = check_seconds
        self.release_check = release_check
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="dh-sync-telemetry", daemon=False)
        self._thread.start()

    def _run(self):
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

    def stop(self):
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join()
