"""DigitalHouses Telemetry Protocol v2 client for HAOS Apps and Linux Agents."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

VERSION = "1.1.0"
SCHEMA_VERSION = 2
TELEMETRY_POLICY_VERSION = 3
BASE_URL = "https://telemetry.digitalhouses.vip"
STATE_FILE = Path("/data/telemetry.json")
NORMAL_INTERVAL_SECONDS = 24 * 3600
FAILURE_BACKOFF_SECONDS = 3600
HTTP_TIMEOUT_SECONDS = 5
LOG = logging.getLogger(__name__)
TOKEN_RE = re.compile(r"(?:[0-9a-fA-F]{2}){32,}")
MACHINE_RE = re.compile(r"[0-9a-fA-F]{32}")


def supervisor_machine_id() -> str:
    request = urllib.request.Request(
        "http://supervisor/info",
        headers={"Authorization": "Bearer " + os.environ["SUPERVISOR_TOKEN"]},
    )
    with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_SECONDS) as response:
        return json.load(response)["data"]["machine_id"]


def linux_machine_id(path: Path = Path("/etc/machine-id")) -> str:
    """Read the OS identity only; never create, repair, or fall back to another ID."""
    value = path.read_text(encoding="ascii").strip()
    if not MACHINE_RE.fullmatch(value) or not any(bytes.fromhex(value)):
        raise ValueError("Invalid Linux machine ID")
    return value.lower()


def derive_identity(machine_id: str, product: str) -> tuple[str, str]:
    """Stable, product-scoped UUIDv8 and credential. Never expose the source ID."""
    if not isinstance(machine_id, str) or not MACHINE_RE.fullmatch(machine_id):
        raise ValueError("Invalid machine ID")
    key = bytes.fromhex(machine_id)
    if not any(key):
        raise ValueError("Invalid machine ID")
    raw = bytearray(hmac.digest(key, ("digitalhouses:identity:v1:" + product).encode(), "sha256")[:16])
    raw[6] = (raw[6] & 15) | 128
    raw[8] = (raw[8] & 63) | 128
    token = hmac.new(key, ("digitalhouses:token:v1:" + product).encode(), hashlib.sha256).hexdigest()
    return str(uuid.UUID(bytes=bytes(raw))), token


def _read_state(path: Path) -> tuple[str | None, str | None]:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None, None
    except (ValueError, UnicodeError):
        LOG.warning("Invalid telemetry state; registration will use the generated identity")
        return None, None
    if not isinstance(state, dict):
        return None, None
    try:
        parsed = uuid.UUID(str(state.get("installation_id")))
        if parsed.version not in (4, 8):
            return None, None
    except (ValueError, TypeError, AttributeError):
        return None, None
    token = state.get("installation_token")
    return str(parsed), token if isinstance(token, str) and TOKEN_RE.fullmatch(token) else None


def _save_state(path: Path, identifier: str, token: str, version: str, now: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".telemetry-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump({
                "schema_version": 1, "installation_id": identifier,
                "installation_token": token, "telemetry_enabled": True,
                "last_attempt_epoch": now, "last_success_epoch": now,
                "last_reported_version": version,
            }, stream, separators=(",", ":"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def send_heartbeat(payload: dict, token: str, file_token: str | None) -> int:
    headers = {
        "Authorization": "Bearer " + token,
        "Content-Type": "application/json",
        "User-Agent": "DigitalHouses-Telemetry/2",
    }
    if file_token is not None:
        headers["X-DH-File-Token"] = file_token
    request = urllib.request.Request(
        BASE_URL + "/v2/heartbeat", method="POST",
        data=json.dumps(payload, separators=(",", ":")).encode(), headers=headers,
    )
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_SECONDS) as response:
            return int(response.status)
    except urllib.error.HTTPError as exc:
        with exc:
            return int(exc.code)


class TelemetryClient:
    """Product calls tick() in its existing telemetry worker. No MQTT or extra service."""

    def __init__(self, *, product: str, version: str, enabled: bool,
                 released: bool, state_file: Path = STATE_FILE,
                 machine_id=supervisor_machine_id, transport=send_heartbeat,
                 now_epoch=time.time, monotonic=time.monotonic):
        self.product = product
        self.version = version
        self.enabled = enabled
        self.released = released
        self.state_file = Path(state_file)
        self._machine_id = machine_id
        self._transport = transport
        self._now_epoch = now_epoch
        self._monotonic = monotonic
        self._due = 0.0
        self._lock = threading.Lock()
        self.delivery_status = "unknown" if enabled and released else "disabled"

    def tick(self) -> bool:
        if not self.enabled or not self.released:
            self.delivery_status = "disabled"
            return False
        with self._lock:
            now = self._monotonic()
            if now < self._due:
                return False
            self._due = now + FAILURE_BACKOFF_SECONDS
            try:
                generated_id, token = derive_identity(self._machine_id(), self.product)
                file_id, file_token = _read_state(self.state_file)
                payload = {
                    "schema": SCHEMA_VERSION,
                    "telemetry_policy_version": TELEMETRY_POLICY_VERSION,
                    "product": self.product,
                    "version": self.version,
                    "generated_id": generated_id,
                    "file_id": file_id,
                }
                status = self._transport(payload, token, file_token if file_id != generated_id else None)
                if status != 204:
                    LOG.warning("Telemetry heartbeat failed (HTTP %s)", status)
                    self.delivery_status = "warning"
                    return False
                _save_state(self.state_file, generated_id, token, self.version, self._now_epoch())
            except Exception as exc:
                # Never log credentials, request contents, or the machine identifier.
                LOG.warning("Telemetry unavailable (%s)", type(exc).__name__)
                self.delivery_status = "warning"
                return False
            self._due = now + NORMAL_INTERVAL_SECONDS
            self.delivery_status = "ok"
            return True
