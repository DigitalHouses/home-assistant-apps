"""Network App adapter for DH Lib Telemetry; uses the existing optional worker."""
from __future__ import annotations

import json
import logging
import os
import re
import time
import urllib.request

from dh_lib_telemetry import TelemetryClient

PRODUCT = "digitalhouses_network_app"
LOG = logging.getLogger("dh_network_app.telemetry")


def canonical_release(version: str) -> bool:
    if not re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", version):
        return False
    tag = PRODUCT + "-v" + version
    request = urllib.request.Request(
        "https://api.github.com/repos/DigitalHouses/home-assistant-apps/releases/tags/" + tag,
        headers={"Accept": "application/vnd.github+json", "User-Agent": PRODUCT},
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        release = json.load(response)
    return release.get("tag_name") == tag and release.get("draft") is False and release.get("prerelease") is False


def run_forever() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if os.environ.get("DH_TELEMETRY_ENABLED") != "true":
        LOG.info("Optional telemetry is disabled; no heartbeat will be sent")
        return
    version = os.environ["APP_VERSION"]
    if not re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", version):
        return
    client = TelemetryClient(product=PRODUCT, version=version, enabled=True, released=False)
    while not client.released:
        try:
            client.released = canonical_release(version)
        except Exception:
            LOG.warning("Telemetry release verification unavailable")
        if not client.released:
            time.sleep(3600)
    while True:
        client.tick()
        time.sleep(60)


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 1:
        raise SystemExit("Usage: telemetry.py (no deletion/reset operation in Protocol 2)")
    run_forever()
