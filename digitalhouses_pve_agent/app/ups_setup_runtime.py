"""Nonblocking MQTT/HOME guide for UPS commissioning.

All potentially privileged work is done by a single dedicated systemd oneshot;
the normal agent keeps monitoring the PVE host in its protected service.
"""
from __future__ import annotations

import logging
import subprocess
import time
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from .config import load_config
from .state_store import StateStore
from .ups_setup import VALID_STAGES, driver_options, setup_snapshot
from .ups_nut_settings import save_request, REQUEST_FILE, DRIVER_FIELDS

LOG = logging.getLogger(__name__)
REFRESH_SECONDS = 120.0


def _start_setup_unit(stage: str) -> None:
    if stage not in VALID_STAGES:
        raise ValueError("unsupported UPS setup stage")
    try:
        result = subprocess.run(
            ["systemctl", "start", f"digitalhouses_pve_agent-ups-setup@{stage}.service"],
            capture_output=True, text=True, check=False, timeout=300,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError("NUT setup service did not complete") from exc
    if result.returncode != 0:
        raise RuntimeError("NUT setup service failed; inspect its operation status")


class UpsSetupManager:
    def __init__(self, bridge, *, config_path: Path, state_dir: Path,
                 now=time.monotonic, inspect=setup_snapshot, apply=_start_setup_unit) -> None:
        self.bridge = bridge
        self.config_path = config_path
        self.state_dir = state_dir
        self.now = now
        self.inspect = inspect
        self.apply = apply
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="dh-ups-setup")
        self.future: Future | None = None
        self.kind: str | None = None
        self.stage: str | None = None
        self.last_inspected = -REFRESH_SECONDS
        self.latest: dict[str, object] = {}
        self.pending: dict[str, int] = {}
        self.pending_revision: str | None = None
        self.force_refresh = True
        self.operation: dict[str, str] = {"state": "idle", "stage": "", "message": ""}

    def close(self) -> None:
        self.worker.shutdown(wait=False, cancel_futures=False)

    def _inspect(self) -> dict[str, object]:
        return self.inspect(load_config(self.config_path), state_dir=self.state_dir)

    def _publish(self) -> None:
        payload = {key: value for key, value in self.latest.items() if not key.startswith("_")}
        payload["pending"] = dict(self.pending)
        payload["editing"] = bool(self.pending)
        payload["operation"] = dict(self.operation)
        # A busy or not-yet-refreshed snapshot must not advertise stale
        # permissions to the dashboard. The root oneshot still revalidates.
        if self.operation.get("state") == "running" or self.force_refresh:
            payload["actions"] = {}
            payload["editable"] = []
        else:
            payload["actions"] = dict(payload.get("actions") or {})
            if "configure" in payload["actions"]:
                pending_ok = bool(self.pending and self.pending_revision == self.latest.get("_config_revision")
                                  and set(self.pending) <= set(self.latest.get("editable") or []))
                driver_edit = bool(set(self.pending) & DRIVER_FIELDS.keys())
                payload["actions"]["configure"] = pending_ok and not driver_edit
                payload["actions"]["configure_maintenance"] = pending_ok and driver_edit
            if self.pending:
                payload["actions"]["repair_driver"] = False
                if payload.get("flag_repair"):
                    payload["actions"]["activate"] = False
        self.bridge.publish_ups_setup_state(payload)

    def tick(self) -> bool:
        """Nonblocking step; return True only when a completed PRIMARY setup needs restart."""
        current = self.now()
        restart_required = False
        while not self.bridge.ups_setup_driver_updates.empty():
            driver = self.bridge.ups_setup_driver_updates.get_nowait()
            if driver not in driver_options() or (self.latest.get("configured") or {}).get("driver"):
                continue
            StateStore(self.state_dir / "ups_setup_driver.json").save({"driver": driver})
            self.force_refresh = True
            self._publish()

        requested: str | None = None
        updates = getattr(self.bridge, "ups_nut_setting_updates", None)
        edited = False
        while updates is not None and not updates.empty():
            key, value = updates.get_nowait()
            if key == "discard":
                if self.kind != "apply":
                    self.pending.clear()
                    self.pending_revision = None
                    self.operation = {"state": "idle", "stage": "", "message": ""}
                    edited = True
                continue
            if key in {"configure", "configure_maintenance"}:
                if self.future is None and not self.force_refresh:
                    requested = key
                    break
                continue
            rev = self.latest.get("_config_revision")
            if (self.future is not None and self.kind == "apply") or self.force_refresh or not rev or key not in (self.latest.get("editable") or []):
                continue
            if self.pending_revision != rev:
                self.pending.clear()
                self.pending_revision = rev
            if value == (self.latest.get("configured") or {}).get(key):
                self.pending.pop(key, None)
            else:
                self.pending[key] = value
            edited = True
        if edited:
            self._publish()

        if self.future is not None and self.future.done():
            previous, stage, future = self.kind, self.stage, self.future
            self.future = None
            self.kind = None
            self.stage = None
            # Throttle completed inspections even when the preflight fails.
            # Only a completed explicit apply or driver selection requests an
            # immediate refresh; an inspection must never schedule itself.
            if previous == "inspect":
                self.last_inspected = current
            elif previous == "apply":
                self.force_refresh = True
                if stage in {"configure", "configure_maintenance", "repair_driver", "activate"}:
                    (self.state_dir / REQUEST_FILE).unlink(missing_ok=True)
            try:
                response = future.result()
            except Exception as exc:
                LOG.warning("UPS setup %s: %s", stage, exc)
                if previous == "inspect":
                    # A failed read cannot authorize a stale setup action.
                    self.pending.clear()
                    self.pending_revision = None
                    self.latest = {"ready": False, "state": "blocked", "actions": {},
                                   "issues": ["Preflight UPS/NUT недоступен"]}
                try:
                    persisted = StateStore(self.state_dir / "ups_setup_operation.json").load()
                    message = str(persisted.get("message") or "Невозможно выполнить операцию")
                except Exception:
                    message = "Невозможно выполнить операцию"
                self.operation = {"state": "error", "stage": stage or "",
                                  "message": message[:200]}
            else:
                if previous == "apply":
                    self.operation = {"state": "success", "stage": stage or "",
                                      "message": "Этап успешно выполнен"}
                    if stage in {"configure", "configure_maintenance", "repair_driver"}:
                        try:
                            persisted = StateStore(self.state_dir / "ups_setup_operation.json").load()
                            if persisted.get("state") == "success" and persisted.get("stage") == stage:
                                self.operation["message"] = str(persisted.get("message", ""))[:200]
                        except Exception:
                            pass
                    if stage in {"configure", "configure_maintenance", "repair_driver"}:
                        self.pending.clear()
                        self.pending_revision = None
                    if stage in ("driver", "primary", "configure", "configure_maintenance", "repair_driver", "activate"):
                        self.bridge.ups_scan_requested.set()
                    if stage in ("install", "primary"):
                        restart_required = True
                elif isinstance(response, dict):
                    if self.pending and response.get("_config_revision") != self.pending_revision:
                        self.pending.clear()
                        self.pending_revision = None
                        self.operation = {"state": "error", "stage": "configure",
                                          "message": "NUT configuration changed; draft discarded"}
                    self.latest = response
            self._publish()

        while not self.bridge.ups_setup_requests.empty():
            stage = self.bridge.ups_setup_requests.get_nowait()
            if stage in VALID_STAGES and requested is None:
                requested = stage
        if requested is not None and self.future is None and not self.force_refresh:
            allowed = (self.latest.get("actions") or {}).get(requested) is True
            if requested in {"configure", "configure_maintenance"}:
                driver_edit = bool(set(self.pending) & DRIVER_FIELDS.keys())
                allowed = (allowed and bool(self.pending)
                           and self.pending_revision == self.latest.get("_config_revision")
                           and set(self.pending) <= set(self.latest.get("editable") or [])
                           and driver_edit == (requested == "configure_maintenance"))
            if requested == "repair_driver":
                allowed = allowed and not self.pending and bool(self.latest.get("_config_revision")) and bool(self.latest.get("repair_missing"))
            flag_repair = requested == "activate" and self.latest.get("flag_repair")
            if flag_repair:
                allowed = allowed and not self.pending and bool(self.latest.get("_config_revision"))
            if not allowed:
                self.operation = {"state": "error", "stage": requested,
                                  "message": "Недоступен этап или не выполнены его условия"}
                self._publish()
            else:
                if requested in {"configure", "configure_maintenance", "repair_driver"} or flag_repair:
                    try:
                        fixed = requested == "repair_driver" or flag_repair
                        rev = self.latest.get("_config_revision") if fixed else self.pending_revision
                        values = (dict(self.latest["repair_missing"]) if requested == "repair_driver"
                                  else {} if flag_repair else dict(self.pending))
                        save_request(self.state_dir, rev, values)
                    except (OSError, ValueError):
                        self.operation = {"state": "error", "stage": requested, "message": "Cannot stage NUT settings request"}
                        self._publish()
                        return restart_required
                self.operation = {"state": "running", "stage": requested, "message": ""}
                self._publish()
                self.future = self.worker.submit(self.apply, requested)
                self.kind = "apply"
                self.stage = requested

        if (self.future is None and (self.force_refresh or
                                     current - self.last_inspected >= REFRESH_SECONDS)):
            self.force_refresh = False
            self.future = self.worker.submit(self._inspect)
            self.kind = "inspect"
        return restart_required
