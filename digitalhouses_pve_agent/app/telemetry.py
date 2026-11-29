"""Product wiring for the pinned telemetry library and existing worker."""
from __future__ import annotations

import logging
import re
import threading
from pathlib import Path

from dh_lib_telemetry import TelemetryClient, linux_machine_id

PRODUCT = "digitalhouses_pve_agent"
DEFAULT_TELEMETRY_STATE_FILE = Path(
    "/var/lib/digitalhouses/digitalhouses_pve_agent/telemetry.json"
)
RUNNER_CHECK_SECONDS = 60.0
_RELEASE_SOURCE_RE = re.compile(
    r"^digitalhouses_pve_agent-v(?P<version>"
    r"(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
    r")$"
)
_SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")


def _read_build_info(path: Path) -> dict[str, str]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return {}
    result: dict[str, str] = {}
    for line in lines:
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        result[key.strip()] = value.strip()
    return result


def is_released_build(version: str, build_info_path: Path) -> bool:
    info = _read_build_info(build_info_path)
    if info.get("version") != version:
        return False
    source = info.get("source", "")
    match = _RELEASE_SOURCE_RE.fullmatch(source)
    if match is None or match.group("version") != version:
        return False
    return _SHA_RE.fullmatch(info.get("commit", "")) is not None


class TelemetryRunner:
    """Run best-effort telemetry outside all product monitoring loops."""

    def __init__(
        self,
        client: TelemetryClient,
        *,
        check_seconds: float = RUNNER_CHECK_SECONDS,
    ) -> None:
        self.client = client
        self.check_seconds = float(check_seconds)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run,
            name="dh-pve-telemetry",
            daemon=False,
        )
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.client.tick()
            except Exception as exc:
                logging.getLogger(__name__).warning("Telemetry worker unavailable (%s)", type(exc).__name__)
            self._stop.wait(self.check_seconds)

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join()
