"""DigitalHouses Internet App runtime."""

from __future__ import annotations

import json
import logging
import os
import re
import signal
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import paho.mqtt.client as mqtt

from config import AppConfig, ConfigError, load_config
from connectivity import ConnectivityProbeError, ConnectivitySnapshot, sample
from control import AppCard, CHECK_INTERVAL_SECONDS, ReleaseChecker
from contracts import validate_machine_event
from discovery import (
    DISCOVERY_TOPIC,
    DEVICE_ID,
    EVENT_SCHEMA_VERSION,
    OPTIONAL_COMPONENT_PLATFORMS,
    TOPICS,
    build_discovery_cleanup_payload,
    build_discovery_payload,
)
from ha_api import HomeAssistantApi
from mqtt_compat import create_mqtt_client
from dh_lib_sync import publish_sync
from quality import (
    evaluate_performance,
    load_thresholds,
    set_threshold,
)
from recent_results import (
    append_recent_result,
    build_recent_record,
    load_recent_results,
    recent_results_payload,
    save_recent_results,
)
from recovery import (
    RecoveryExecutor,
    RecoveryStopped,
    choose_targets,
    target_by_name,
)
from speedtest import (
    RATE_LIMIT_PAUSE_SECONDS,
    is_rate_limit_error,
    list_servers,
    load_last_result,
    load_servers_state,
    run_speedtest,
    save_last_result,
    save_servers_state,
)
from state import (
    ContractDataError,
    OutageTracker,
    RecoveryRuntimeState,
    atomic_write_json,
    iso,
    load_discovery_components,
    now_local,
    save_discovery_components,
)
from telemetry import PRODUCT, TelemetryClient, TelemetryRunner
from traffic import (
    entity_rate_mbps,
    entity_total_bytes,
    load_traffic_state,
    save_traffic_state,
    TrafficPublication,
    update_traffic,
)

APP_VERSION_RE = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)
APP_VERSION = os.environ.get("APP_VERSION")
if not APP_VERSION or APP_VERSION_RE.fullmatch(APP_VERSION) is None:
    raise RuntimeError("APP_VERSION must be a valid semantic version")

OUTAGES_FILE = Path("/data/runtime/outages.json")
SPEEDTEST_FILE = Path("/data/runtime/speedtest.json")
THRESHOLDS_FILE = Path("/data/runtime/thresholds.json")
TRAFFIC_FILE = Path("/data/runtime/traffic.json")
TRAFFIC_POLL_SECONDS = 60
RECENT_RESULTS_FILE = Path("/data/runtime/recent_results.json")
SERVERS_FILE = Path("/data/runtime/servers.json")
SERVER_REFRESH_SECONDS = 24 * 60 * 60
SERVER_REFRESH_RETRY_SECONDS = 5 * 60
RECOVERY_STATE_FILE = Path("/data/runtime/recovery.json")
DISCOVERY_STATE_FILE = Path("/data/runtime/discovery.json")


class InternetApp:
    def __init__(self) -> None:
        self.config: AppConfig = load_config()
        logging.basicConfig(
            level=getattr(logging, self.config.log_level.upper()),
            format="%(asctime)s %(levelname)s %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        self.log = logging.getLogger("digitalhouses_internet_app")
        if not self.config.telemetry_enabled:
            self.log.error(
                "Statistics collection consent not granted. Stopping application."
            )
            raise SystemExit(1)
        self.started_at = iso(now_local())

        self.stop_app = threading.Event()
        self.stop_recovery = threading.Event()
        self.recovery_thread: threading.Thread | None = None
        self.lock = threading.RLock()
        self.speedtest_lock = threading.Lock()

        self.snapshot = ConnectivitySnapshot(False, False)
        self.connectivity_observed = False
        self.failure_count = 0
        self.incident_active = False
        self.recovery_state = "idle"
        self.recovery_cycle = 0
        self.recovery_countdown = 0

        self.outages = OutageTracker.load(OUTAGES_FILE)
        self.incident_active = self.outages.active_from is not None
        self.failure_count = self.outages.pending_attempts
        self.recovery_runtime = RecoveryRuntimeState.load(
            RECOVERY_STATE_FILE
        )
        if self.incident_active:
            self.recovery_cycle = min(
                self.config.recovery.max_cycles,
                self.recovery_runtime.cycle,
            )
            cooldown_remaining = self.recovery_runtime.cooldown_remaining()
            if self.recovery_runtime.stopped:
                self.stop_recovery.set()
                self.recovery_state = "stopped"
            elif cooldown_remaining > 0:
                self.recovery_state = "cooldown"
                self.recovery_countdown = cooldown_remaining
            elif self.recovery_runtime.cooldown_until is not None:
                self.recovery_runtime.reset()
                self.recovery_runtime.save(RECOVERY_STATE_FILE)
                self.recovery_cycle = 0
        else:
            self.recovery_runtime.reset()
            self.recovery_runtime.save(RECOVERY_STATE_FILE)
        self.speedtest = load_last_result(SPEEDTEST_FILE)
        self.thresholds = load_thresholds(THRESHOLDS_FILE)
        self.recent_results = load_recent_results(RECENT_RESULTS_FILE)
        self.servers = load_servers_state(SERVERS_FILE)
        self.performance = evaluate_performance(
            self.speedtest, self.thresholds
        )
        self.traffic = load_traffic_state(
            TRAFFIC_FILE,
            self.config.traffic.traffic_download_total,
            self.config.traffic.traffic_upload_total,
        )
        self.traffic_available = False
        self.traffic_publication = TrafficPublication()
        self._last_traffic_wire: tuple[str, str] | None = None
        self.router_telemetry: dict[str, Any] = {
            "wan_status": None,
            "download_rate_mbps": None,
            "upload_rate_mbps": None,
        }
        self.ha_api = HomeAssistantApi()
        self.telemetry = TelemetryClient(
            product=PRODUCT,
            released=False,
            enabled=self.config.telemetry_enabled,
            version=APP_VERSION,
        )
        self.telemetry_runner = TelemetryRunner(self.telemetry)
        self._legacy_telemetry_cleanup_sent = False

        self.mqtt = create_mqtt_client(mqtt, client_id=DEVICE_ID)
        username = os.getenv("MQTT_USER", "")
        password = os.getenv("MQTT_PASSWORD", "")
        if username:
            self.mqtt.username_pw_set(username, password)
        self.mqtt.on_connect = self._on_connect
        self.mqtt.on_message = self._on_message
        self.mqtt.will_set(
            TOPICS["availability"], payload="offline", qos=1, retain=True
        )

        self.release_checker = ReleaseChecker(APP_VERSION)
        self.app_card = AppCard(self._publish_app_card)

    def _on_connect(
        self,
        client: mqtt.Client,
        userdata: Any,
        flags: Any,
        reason_code: Any,
        properties: Any = None,
    ) -> None:
        del userdata, flags, properties
        if reason_code != 0:
            self.log.error("MQTT connection failed: %s", reason_code)
            return
        client.subscribe(TOPICS["command"], qos=1)
        client.subscribe(TOPICS["minimum_download_command"], qos=1)
        client.subscribe(TOPICS["minimum_upload_command"], qos=1)
        client.subscribe(TOPICS["maximum_ping_command"], qos=1)
        try:
            result = publish_sync(
                client=client, product_id=PRODUCT, version=APP_VERSION,
                repository="https://github.com/DigitalHouses/home-assistant-apps",
                product_path=PRODUCT,
            )
            if result.rc != 0:
                self.log.warning("DH Sync announcement not queued (rc=%s)", result.rc)
        except Exception:
            self.log.warning("DH Sync announcement unavailable")
        discovery_payload = build_discovery_payload(
            APP_VERSION,
            traffic_enabled=self.config.traffic.enabled,
            wan_enabled=bool(self.config.traffic.router_wan_status),
            download_rate_enabled=bool(
                self.config.traffic.router_download_rate
            ),
            upload_rate_enabled=bool(
                self.config.traffic.router_upload_rate
            ),
        )
        current_optional = (
            set(discovery_payload["components"])
            & set(OPTIONAL_COMPONENT_PLATFORMS)
        )
        previous_optional = load_discovery_components(DISCOVERY_STATE_FILE)
        removed_optional = previous_optional - current_optional
        if not self._legacy_telemetry_cleanup_sent:
            removed_optional.add("delete_telemetry")
        if removed_optional:
            cleanup_payload = build_discovery_cleanup_payload(
                discovery_payload,
                removed_optional,
            )
            client.publish(
                DISCOVERY_TOPIC,
                json.dumps(cleanup_payload),
                qos=1,
                retain=True,
            )
            self._legacy_telemetry_cleanup_sent = True
            self.log.info(
                "Removing stale MQTT Discovery components: %s",
                ", ".join(sorted(removed_optional)),
            )
        client.publish(
            DISCOVERY_TOPIC,
            json.dumps(discovery_payload),
            qos=1,
            retain=True,
        )
        save_discovery_components(
            DISCOVERY_STATE_FILE,
            current_optional,
        )
        # Replace any retained connectivity snapshot before making the device
        # available. On a fresh process this carries connectivity_observed=false,
        # so Home Assistant cannot briefly reuse the previous process result.
        client.publish(
            TOPICS["state"],
            json.dumps(self._state_payload()),
            qos=1,
            retain=True,
        )
        client.publish(TOPICS["availability"], "online", qos=1, retain=True)
        client.publish(
            TOPICS["traffic_availability"],
            "online" if self.traffic_available else "offline",
            qos=1,
            retain=True,
        )
        client.publish(
            TOPICS["result_availability"],
            "online" if self.performance["available"] else "offline",
            qos=1,
            retain=True,
        )
        self._publish_all(force_traffic=True)
        self._publish_update_state()
        self.app_card.publish()
        self.log.info("MQTT connected")

    def _on_message(
        self,
        client: mqtt.Client,
        userdata: Any,
        message: mqtt.MQTTMessage,
    ) -> None:
        del client, userdata
        threshold_topics = {
            TOPICS["minimum_download_command"]: "minimum_download_mbps",
            TOPICS["minimum_upload_command"]: "minimum_upload_mbps",
            TOPICS["maximum_ping_command"]: "maximum_ping_ms",
        }
        if message.topic in threshold_topics:
            self._handle_threshold_command(
                threshold_topics[message.topic],
                message.payload,
            )
            return
        if message.topic != TOPICS["command"]:
            return
        payload = message.payload.decode("utf-8", errors="replace").strip()
        if payload == "STOP_RECOVERY":
            self.stop_recovery.set()
            with self.lock:
                if self.incident_active:
                    self.recovery_state = "stopped"
                    self.recovery_runtime.stopped = True
                    self.recovery_runtime.save(RECOVERY_STATE_FILE)
            self._publish_state()
            self._publish_problems()
            self._event("recovery_stopped", reason="user")
        elif payload == "RUN_SPEEDTEST":
            threading.Thread(
                target=self._run_speedtest,
                kwargs={"source": "manual"},
                name="speedtest-manual",
                daemon=True,
            ).start()
        elif payload == "REFRESH_UI":
            if self.app_card.begin("refresh"):
                threading.Thread(
                    target=self._refresh_ui,
                    name="ui-refresh",
                    daemon=True,
                ).start()
        elif payload == "CHECK_UPDATES":
            if self.app_card.begin("check"):
                if self.release_checker.begin():
                    self._publish_update_state()
                    threading.Thread(
                        target=self._check_updates,
                        kwargs={"operation": "check"},
                        name="release-check-manual",
                        daemon=True,
                    ).start()
                else:
                    self.app_card.finish(
                        "check",
                        error="Release check is already running",
                    )
        elif payload == "REFRESH_SERVERS":
            threading.Thread(
                target=self._refresh_servers,
                name="speedtest-servers",
                daemon=True,
            ).start()

    def _publish_app_card(self, payload: dict[str, object]) -> bool:
        if not self.mqtt.is_connected():
            return False
        self.mqtt.publish(
            TOPICS["card_state"],
            json.dumps(payload),
            qos=1,
            retain=True,
        )
        return True

    def _publish_update_state(self) -> None:
        if not self.mqtt.is_connected():
            return
        self.mqtt.publish(
            TOPICS["update_state"],
            json.dumps(self.release_checker.payload()),
            qos=1,
            retain=True,
        )

    def _refresh_ui(self) -> None:
        if not self.mqtt.is_connected():
            self.app_card.finish("refresh", error="MQTT is not connected")
            return
        try:
            self._publish_all(force_traffic=True)
            self._publish_update_state()
        except Exception as exc:
            self.log.exception("UI refresh failed")
            self.app_card.finish(
                "refresh",
                error=str(exc) or exc.__class__.__name__,
            )
            return
        self.app_card.finish("refresh")

    def _check_updates(self, *, operation: str | None = None) -> None:
        ok, error = self.release_checker.complete()
        self._publish_update_state()
        if operation is not None:
            self.app_card.finish(
                operation,
                error=None if ok else (error or "Release check failed"),
                measured_seconds=self.release_checker.duration_seconds,
            )

    def _release_check_loop(self) -> None:
        while not self.stop_app.is_set():
            if self.release_checker.begin():
                self._publish_update_state()
                self._check_updates()
            if self.stop_app.wait(CHECK_INTERVAL_SECONDS):
                return

    def _state_payload(self) -> dict[str, Any]:
        with self.lock:
            return {
                "connectivity_observed": self.connectivity_observed,
                "internet_up": self.snapshot.internet_up,
                "google_up": self.snapshot.google_up,
                "cloudflare_up": self.snapshot.cloudflare_up,
                "router_up": self.snapshot.router_up,
                "app_version": APP_VERSION,
                "started_at": self.started_at,
                "speedtest": dict(self.speedtest),
                "recovery": {
                    "enabled": self.config.recovery.enabled,
                    "mode": self.config.recovery.mode,
                    "state": self.recovery_state,
                    "cycle": self.recovery_cycle,
                    "countdown_seconds": self.recovery_countdown,
                },
            }

    def _publish_state(self) -> None:
        if not self.mqtt.is_connected():
            return
        self.mqtt.publish(
            TOPICS["state"],
            json.dumps(self._state_payload()),
            qos=1,
            retain=True,
        )

    def _publish_outages(self) -> None:
        if not self.mqtt.is_connected():
            return
        self.mqtt.publish(
            TOPICS["outages"],
            json.dumps(self.outages.payload()),
            qos=1,
            retain=True,
        )

    def _publish_thresholds(self) -> None:
        if not self.mqtt.is_connected():
            return
        self.mqtt.publish(
            TOPICS["thresholds"],
            json.dumps(self.thresholds),
            qos=1,
            retain=True,
        )

    def _publish_servers(self) -> None:
        if not self.mqtt.is_connected():
            return
        payload = dict(self.servers)
        payload["configured_server_ids"] = list(self.config.speedtest.server_ids)
        payload["automatic_server_fallback"] = (
            self.config.speedtest.automatic_server_fallback
        )
        self.mqtt.publish(
            TOPICS["servers"],
            json.dumps(payload),
            qos=1,
            retain=True,
        )

    def _publish_recent_results(self) -> None:
        if not self.mqtt.is_connected():
            return
        self.mqtt.publish(
            TOPICS["recent_results"],
            json.dumps(recent_results_payload(self.recent_results)),
            qos=1,
            retain=True,
        )

    def _publish_performance(self) -> None:
        if not self.mqtt.is_connected():
            return
        self.mqtt.publish(
            TOPICS["performance"],
            json.dumps(self.performance),
            qos=1,
            retain=True,
        )

    def _problems_payload(self) -> dict[str, Any]:
        with self.lock:
            problems: list[str] = []
            if self.connectivity_observed:
                if not self.snapshot.internet_up:
                    problems.append("internet_unavailable")
                if not self.snapshot.router_up:
                    problems.append("router_unavailable")
            if self.recovery_state == "error":
                problems.append("recovery_error")
            if self.performance.get("available"):
                problems.extend(self.performance.get("problem_reasons", []))
        return {
            "state": len(problems),
            "problems": problems,
        }

    def _traffic_payload(self) -> dict[str, Any]:
        return self.traffic_publication.payload(
            self.traffic, self.router_telemetry,
            available=self.traffic_available,
        )

    def _publish_traffic(self, *, force: bool = False) -> None:
        if not self.mqtt.is_connected():
            return
        with self.lock:
            configured = self.config.traffic.configured
            availability = (
                "online" if configured and self.traffic_available else "offline"
            )
            payload = json.dumps(self._traffic_payload())
            wire = (availability, payload)
            if not force and wire == self._last_traffic_wire:
                return
            availability_result = self.mqtt.publish(
                TOPICS["traffic_availability"], availability, qos=1, retain=True,
            )
            payload_result = self.mqtt.publish(
                TOPICS["traffic"], payload, qos=1, retain=True,
            )
            if availability_result.rc == 0 and payload_result.rc == 0:
                self._last_traffic_wire = wire

    def _optional_router_state(self, entity_id: str) -> str | None:
        if not entity_id:
            return None
        try:
            payload = self.ha_api.get_state(entity_id)
        except Exception as exc:
            self.log.debug(
                "Optional router state unavailable (%s): %s",
                entity_id,
                exc,
            )
            return None
        state = str(payload.get("state", "")).strip()
        if state.lower() in {"", "unknown", "unavailable", "none"}:
            return None
        return state

    def _optional_router_rate(self, entity_id: str) -> float | None:
        if not entity_id:
            return None
        try:
            return entity_rate_mbps(self.ha_api.get_state(entity_id))
        except Exception as exc:
            self.log.debug(
                "Optional router rate unavailable (%s): %s",
                entity_id,
                exc,
            )
            return None

    def _traffic_sample_once(self) -> None:
        cfg = self.config.traffic
        router_telemetry = {
            "wan_status": self._optional_router_state(cfg.router_wan_status),
            "download_rate_mbps": self._optional_router_rate(
                cfg.router_download_rate
            ),
            "upload_rate_mbps": self._optional_router_rate(
                cfg.router_upload_rate
            ),
        }

        with self.lock:
            self.router_telemetry = router_telemetry

        if cfg.enabled:
            try:
                download = entity_total_bytes(
                    self.ha_api.get_state(cfg.traffic_download_total)
                )
                upload = entity_total_bytes(
                    self.ha_api.get_state(cfg.traffic_upload_total)
                )
            except Exception as exc:
                if self.traffic_available:
                    self.log.warning(
                        "Traffic sources became unavailable: %s", exc
                    )
                else:
                    self.log.debug("Traffic sources unavailable: %s", exc)
                with self.lock:
                    self.traffic_available = False
            else:
                with self.lock:
                    update_traffic(self.traffic, download, upload)
                    save_traffic_state(TRAFFIC_FILE, self.traffic)
                    if not self.traffic_available:
                        self.log.info("Traffic sources are available")
                    self.traffic_available = True
        else:
            with self.lock:
                self.traffic_available = False

        self._publish_traffic()

    def _traffic_loop(self) -> None:
        if not self.config.traffic.has_bindings:
            self.log.info("Router telemetry is not configured")
            self._publish_traffic()
            return
        while not self.stop_app.is_set():
            self._traffic_sample_once()
            if self.stop_app.wait(TRAFFIC_POLL_SECONDS):
                break

    def _publish_problems(self) -> None:
        if not self.mqtt.is_connected():
            return
        self.mqtt.publish(
            TOPICS["problems"],
            json.dumps(self._problems_payload()),
            qos=1,
            retain=True,
        )

    def _publish_all(self, *, force_traffic: bool = False) -> None:
        self._publish_state()
        self._publish_outages()
        self._publish_thresholds()
        self._publish_servers()
        self._publish_recent_results()
        self._publish_performance()
        self._publish_traffic(force=force_traffic)
        self._publish_problems()

    def _event(self, event_type: str, **data: Any) -> None:
        payload = {
            "schema_version": EVENT_SCHEMA_VERSION,
            "event_type": event_type,
            "timestamp": iso(now_local()),
            **data,
        }
        validate_machine_event(payload)
        if not self.mqtt.is_connected():
            return
        self.mqtt.publish(
            TOPICS["event"],
            json.dumps(payload),
            qos=1,
            retain=False,
        )

    def _set_recovery_state(
        self, state: str, *, cycle: int | None = None, countdown: int | None = None
    ) -> None:
        with self.lock:
            self.recovery_state = state
            if cycle is not None:
                self.recovery_cycle = cycle
            if countdown is not None:
                self.recovery_countdown = countdown
        self._publish_state()
        self._publish_problems()

    def _countdown(self, state: str, seconds: int) -> bool:
        for remaining in range(max(0, seconds), 0, -1):
            if (
                self.stop_app.is_set()
                or self.stop_recovery.is_set()
                or not self.incident_active
            ):
                return False
            self._set_recovery_state(state, countdown=remaining)
            if self.stop_app.wait(1):
                return False
        self._set_recovery_state(state, countdown=0)
        return True

    def _refresh_performance(self, *, emit_events: bool) -> None:
        previous = dict(self.performance)
        current = evaluate_performance(self.speedtest, self.thresholds)
        self.performance = current

        if self.mqtt.is_connected():
            self.mqtt.publish(
                TOPICS["result_availability"],
                "online" if current["available"] else "offline",
                qos=1,
                retain=True,
            )
        self._publish_performance()
        self._publish_problems()

        if not emit_events or not current["available"]:
            return

        was_problem = bool(
            previous.get("available")
            and previous.get("performance_problem")
        )
        is_problem = bool(current["performance_problem"])
        old_reasons = list(previous.get("problem_reasons") or [])
        new_reasons = list(current.get("problem_reasons") or [])

        if is_problem and not was_problem:
            self._event(
                "performance_problem_started",
                reasons=new_reasons,
                download_mbps=current["download_mbps"],
                upload_mbps=current["upload_mbps"],
                ping_ms=current["ping_ms"],
                minimum_download_mbps=current["minimum_download_mbps"],
                minimum_upload_mbps=current["minimum_upload_mbps"],
                maximum_ping_ms=current["maximum_ping_ms"],
            )
        elif was_problem and not is_problem:
            self._event(
                "performance_problem_recovered",
                previous_reasons=old_reasons,
                download_mbps=current["download_mbps"],
                upload_mbps=current["upload_mbps"],
                ping_ms=current["ping_ms"],
            )
        elif is_problem and old_reasons != new_reasons:
            self._event(
                "performance_problem_updated",
                previous_reasons=old_reasons,
                reasons=new_reasons,
                download_mbps=current["download_mbps"],
                upload_mbps=current["upload_mbps"],
                ping_ms=current["ping_ms"],
            )

    def _handle_threshold_command(self, key: str, payload: bytes) -> None:
        raw = payload.decode("utf-8", errors="replace").strip()
        try:
            updated = set_threshold(self.thresholds, key, raw)
        except ValueError as exc:
            self.log.warning("Ignoring invalid threshold: %s", exc)
            self._publish_thresholds()
            return
        self.thresholds = updated
        atomic_write_json(THRESHOLDS_FILE, self.thresholds)
        self.log.info("Quality threshold changed: %s=%s", key, self.thresholds[key])
        self._publish_thresholds()
        self._refresh_performance(emit_events=True)

    def _set_speedtest_status(
        self,
        status: str,
        *,
        error: str | None = None,
        last_result: str | None = None,
    ) -> None:
        with self.lock:
            self.speedtest["status"] = status
            self.speedtest["error"] = error
            if last_result is not None:
                self.speedtest["last_result"] = last_result
                save_last_result(SPEEDTEST_FILE, self.speedtest)
        self._publish_state()

    def _server_refresh_due_at(self) -> float:
        updated_at = self.servers.get("updated_at")
        if not self.servers.get("servers") or not updated_at:
            return 0.0
        try:
            updated = datetime.fromisoformat(updated_at)
            if updated.tzinfo is not None:
                return updated.timestamp() + SERVER_REFRESH_SECONDS
        except ValueError:
            pass
        return 0.0

    def _refresh_servers(self, *, automatic: bool = False) -> bool:
        """Return whether a refresh was attempted or the cache is already fresh."""
        if not self.speedtest_lock.acquire(blocking=False):
            self.log.info("Speedtest operation is already running")
            return False
        try:
            if self._speedtest_paused():
                return False
            if automatic and self._server_refresh_due_at() > now_local().timestamp():
                return True
            try:
                latest = sample(
                    self.config.router_ip,
                    self.config.connectivity.timeout_seconds,
                )
            except ConnectivityProbeError as exc:
                self.servers["error"] = f"Connectivity probe failed: {exc}"
                self._publish_servers()
                self.log.error("Server refresh connectivity probe failed: %s", exc)
                return False
            if not latest.internet_up:
                self.servers["error"] = "Internet unavailable"
                self._publish_servers()
                return False
            try:
                servers = list_servers()
            except RuntimeError as exc:
                if is_rate_limit_error(str(exc)):
                    self._pause_speedtest()
                self.servers["error"] = "Server refresh failed"
                save_servers_state(SERVERS_FILE, self.servers)
                self._publish_servers()
                self.log.error("Ookla server refresh failed: %s", exc)
                return True
            self.servers = {
                "count": len(servers),
                "updated_at": iso(now_local()),
                "servers": servers,
                "error": None,
            }
            save_servers_state(SERVERS_FILE, self.servers)
            self._publish_servers()
            self.log.info("Ookla server list refreshed: %s servers", len(servers))
            return True
        finally:
            self.speedtest_lock.release()

    def _record_speedtest_failure(self, reason: str, *, source: str) -> None:
        with self.lock:
            if source == "automatic":
                self.speedtest["automatic_failure_streak"] += 1
                save_last_result(SPEEDTEST_FILE, self.speedtest)
        self.log.warning("Speedtest %s failed: %s", source, reason)

    def _speedtest_paused(self) -> bool:
        until = self.speedtest.get("rate_limit_until")
        return until is not None and now_local().timestamp() < until

    def _pause_speedtest(self) -> None:
        with self.lock:
            self.speedtest["rate_limit_until"] = (
                now_local().timestamp() + RATE_LIMIT_PAUSE_SECONDS
            )
        self._set_speedtest_status(
            "idle", error="Rate limited", last_result="error"
        )
        self.log.warning("Ookla rate limit: Speedtest paused for 24 hours")

    def _run_speedtest(self, *, source: str) -> None:
        if source not in {"manual", "automatic"}:
            raise ValueError(f"Unsupported Speedtest source: {source}")
        if not self.speedtest_lock.acquire(blocking=False):
            self.log.info("Speedtest is already running")
            return
        try:
            if self._speedtest_paused():
                return
            try:
                latest = sample(
                    self.config.router_ip,
                    self.config.connectivity.timeout_seconds,
                )
            except ConnectivityProbeError as exc:
                message = f"Connectivity probe failed: {exc}"
                self._set_speedtest_status(
                    "idle",
                    error="Speedtest unavailable",
                    last_result="error",
                )
                self._record_speedtest_failure(message, source=source)
                self.log.error("Speedtest connectivity probe failed: %s", exc)
                return
            with self.lock:
                self.snapshot = latest
                self.connectivity_observed = True
            if not latest.internet_up:
                self._set_speedtest_status(
                    "idle",
                    error="Internet unavailable",
                    last_result="no_connectivity",
                )
                self.log.warning("Speedtest skipped: Internet unavailable")
                return

            self._set_speedtest_status("running", error=None)
            candidates: list[int | None] = list(self.config.speedtest.server_ids)
            if not candidates or self.config.speedtest.automatic_server_fallback:
                candidates.append(None)

            errors: list[str] = []
            rate_limited = False
            result: dict[str, Any] | None = None
            for server_id in candidates:
                selection = "automatic" if server_id is None else f"server {server_id}"
                self.log.info("Running Ookla Speedtest: %s", selection)
                try:
                    result = run_speedtest(
                        self.config.speedtest.timeout_seconds,
                        server_id=server_id,
                    )
                    break
                except RuntimeError as exc:
                    errors.append(f"{selection}: {exc}")
                    self.log.warning(
                        "Speedtest attempt failed: %s: %s",
                        selection,
                        exc,
                    )
                    if is_rate_limit_error(str(exc)):
                        rate_limited = True
                        break
            if result is None:
                message = " | ".join(errors)[-1800:]
                if rate_limited:
                    self._pause_speedtest()
                else:
                    self._set_speedtest_status(
                        "idle", error="Speedtest unavailable", last_result="error"
                    )
                self._record_speedtest_failure(message, source=source)
                return

            with self.lock:
                self.speedtest = result
                save_last_result(SPEEDTEST_FILE, result)
            self._publish_state()
            self._refresh_performance(emit_events=True)
            record = build_recent_record(
                self.speedtest,
                self.thresholds,
                self.performance,
            )
            self.recent_results = append_recent_result(
                self.recent_results,
                record,
            )
            save_recent_results(RECENT_RESULTS_FILE, self.recent_results)
            self._publish_recent_results()
            self._event(
                "speedtest_completed",
                download_mbps=result["download_mbps"],
                upload_mbps=result["upload_mbps"],
                ping_ms=result["ping_ms"],
                jitter_ms=result["jitter_ms"],
                packet_loss_pct=result["packet_loss_pct"],
            )
            self.log.info(
                "Speedtest completed: download %.1f Mbit/s, "
                "upload %.1f Mbit/s, ping %.1f ms",
                result["download_mbps"],
                result["upload_mbps"],
                result["ping_ms"],
            )
        finally:
            self.speedtest_lock.release()

    def _periodic_speedtest_loop(self) -> None:
        # The same worker schedules both Ookla operations. Server discovery is
        # independent of whether automatic bandwidth measurements are enabled.
        interval = self.config.speedtest.interval_seconds
        if self.config.speedtest.periodic_enabled:
            self.log.info("Periodic Speedtest interval: %s minutes", interval // 60)
            next_test = time.monotonic() + interval
        else:
            self.log.info("Periodic Speedtest is disabled")
            next_test = float("inf")

        next_server_attempt = 0.0
        while not self.stop_app.is_set():
            now = now_local().timestamp()
            server_due = max(
                self._server_refresh_due_at(),
                next_server_attempt,
                self.speedtest.get("rate_limit_until") or 0.0,
            )
            if server_due <= now:
                attempted = self._refresh_servers(automatic=True)
                next_server_attempt = now_local().timestamp() + (
                    SERVER_REFRESH_SECONDS if attempted else SERVER_REFRESH_RETRY_SECONDS
                )
                continue
            test_delay = next_test - time.monotonic()
            if test_delay <= 0:
                self._run_speedtest(source="automatic")
                next_test = time.monotonic() + interval
                continue
            self.stop_app.wait(min(server_due - now, test_delay))

    def _recovery_worker(self) -> None:
        cfg = self.config.recovery
        executor = RecoveryExecutor(self.ha_api, self.stop_recovery)
        try:
            cooldown_remaining = self.recovery_runtime.cooldown_remaining()
            if cooldown_remaining > 0:
                self._set_recovery_state(
                    "cooldown",
                    cycle=self.recovery_runtime.cycle,
                    countdown=cooldown_remaining,
                )
                if not self._countdown("cooldown", cooldown_remaining):
                    return
                self.recovery_runtime.reset()
                self.recovery_runtime.save(RECOVERY_STATE_FILE)
                self._set_recovery_state("running", cycle=0, countdown=0)
            elif self.recovery_runtime.cooldown_until is not None:
                self.recovery_runtime.reset()
                self.recovery_runtime.save(RECOVERY_STATE_FILE)
                self._set_recovery_state("running", cycle=0, countdown=0)
            elif self.recovery_runtime.cycle >= cfg.max_cycles:
                self.recovery_runtime.cooldown_until = (
                    now_local() + timedelta(seconds=cfg.cooldown_seconds)
                )
                self.recovery_runtime.save(RECOVERY_STATE_FILE)
                self._set_recovery_state(
                    "cooldown",
                    cycle=cfg.max_cycles,
                    countdown=cfg.cooldown_seconds,
                )
                if not self._countdown("cooldown", cfg.cooldown_seconds):
                    return
                self.recovery_runtime.reset()
                self.recovery_runtime.save(RECOVERY_STATE_FILE)
                self._set_recovery_state("running", cycle=0, countdown=0)
            elif self.recovery_runtime.cycle > 0:
                # A restart during boot/retry wait must not immediately repeat
                # a power action. Reapply a full retry guard before continuing.
                if not self._countdown(
                    "retry_wait", cfg.retry_interval_seconds
                ):
                    return

            while (
                self.incident_active
                and not self.stop_app.is_set()
                and not self.stop_recovery.is_set()
            ):
                start_cycle = min(
                    cfg.max_cycles,
                    self.recovery_runtime.cycle,
                ) + 1

                for cycle in range(start_cycle, cfg.max_cycles + 1):
                    if (
                        not self.incident_active
                        or self.stop_app.is_set()
                        or self.stop_recovery.is_set()
                    ):
                        return

                    latest = sample(
                        self.config.router_ip,
                        self.config.connectivity.timeout_seconds,
                    )
                    with self.lock:
                        self.snapshot = latest
                        self.connectivity_observed = True
                    if latest.internet_up:
                        return

                    selection = choose_targets(
                        mode=cfg.mode,
                        internet_up=latest.internet_up,
                        router_up=latest.router_up,
                    )
                    self.recovery_runtime.stopped = False
                    self.recovery_runtime.cycle = cycle
                    self.recovery_runtime.cooldown_until = None
                    self.recovery_runtime.save(RECOVERY_STATE_FILE)
                    self._set_recovery_state(
                        "running", cycle=cycle, countdown=0
                    )
                    self._event(
                        "recovery_started",
                        cycle=cycle,
                        mode=cfg.mode,
                        targets=list(selection.targets),
                        reason=selection.reason,
                    )

                    for name in selection.targets:
                        target = target_by_name(cfg, name)
                        self._event(
                            "recovery_action",
                            cycle=cycle,
                            target=name,
                            action=target.action,
                            entity_id=target.entity_id,
                        )
                        executor.execute(target)

                    if not self._countdown("boot_wait", cfg.boot_wait_seconds):
                        return

                    latest = sample(
                        self.config.router_ip,
                        self.config.connectivity.timeout_seconds,
                    )
                    with self.lock:
                        self.snapshot = latest
                        self.connectivity_observed = True
                    self._publish_state()
                    if latest.internet_up:
                        return

                    if cycle < cfg.max_cycles:
                        if not self._countdown(
                            "retry_wait", cfg.retry_interval_seconds
                        ):
                            return

                self.recovery_runtime.cycle = cfg.max_cycles
                self.recovery_runtime.cooldown_until = (
                    now_local() + timedelta(seconds=cfg.cooldown_seconds)
                )
                self.recovery_runtime.save(RECOVERY_STATE_FILE)
                self._set_recovery_state(
                    "cooldown",
                    cycle=cfg.max_cycles,
                    countdown=cfg.cooldown_seconds,
                )
                self._event(
                    "recovery_exhausted",
                    cycles=cfg.max_cycles,
                    cooldown_seconds=cfg.cooldown_seconds,
                )
                if not self._countdown("cooldown", cfg.cooldown_seconds):
                    return
                self.recovery_runtime.reset()
                self.recovery_runtime.save(RECOVERY_STATE_FILE)
                self._set_recovery_state("running", cycle=0, countdown=0)

        except RecoveryStopped:
            self._set_recovery_state("stopped", countdown=0)
        except ConnectivityProbeError as exc:
            with self.lock:
                self.connectivity_observed = False
            self.log.exception("Recovery connectivity probe failed")
            self._set_recovery_state("error", countdown=0)
            self._event(
                "recovery_error",
                error=str(exc) or exc.__class__.__name__,
            )
        except Exception as exc:
            self.log.exception("Recovery failed")
            self._set_recovery_state("error", countdown=0)
            self._event(
                "recovery_error",
                error=str(exc) or exc.__class__.__name__,
            )
        finally:
            with self.lock:
                self.recovery_thread = None
                if not self.incident_active:
                    self.recovery_state = "idle"
                    self.recovery_cycle = 0
                    self.recovery_countdown = 0
            self._publish_state()

    def _ensure_recovery(self) -> None:
        if not self.config.recovery.enabled or self.stop_recovery.is_set():
            return
        with self.lock:
            if self.recovery_thread is not None:
                return
            self.recovery_thread = threading.Thread(
                target=self._recovery_worker,
                name="recovery",
                daemon=True,
            )
            self.recovery_thread.start()

    def _observe(self, snapshot: ConnectivitySnapshot) -> None:
        with self.lock:
            self.snapshot = snapshot
            self.connectivity_observed = True

        if snapshot.internet_up:
            self.failure_count = 0
            if self.incident_active:
                record = self.outages.recover()
                if record is None:
                    raise ContractDataError(
                        "active incident has no active persisted outage"
                    )
                self.incident_active = False
                self.recovery_runtime.reset()
                self.recovery_runtime.save(RECOVERY_STATE_FILE)
                self.stop_recovery.set()

                # Authoritative retained state must be synchronized before
                # the transient recovery event is emitted.
                self._set_recovery_state("idle", cycle=0, countdown=0)
                self._publish_outages()
                self._event(
                    "connection_restored",
                    duration_seconds=record["duration_seconds"],
                )
            else:
                self.outages.clear_pending()
            return

        if self.incident_active:
            self._ensure_recovery()
            return

        self.failure_count = self.outages.note_pending_failure()
        if self.failure_count < self.config.connectivity.attempts:
            return

        if not self.outages.confirm_pending():
            raise ContractDataError(
                "failed to confirm persisted pending outage"
            )
        self.incident_active = True
        self.stop_recovery.clear()
        self.recovery_runtime.reset()
        self.recovery_runtime.save(RECOVERY_STATE_FILE)

        # Synchronize retained state before the transient incident event.
        self._publish_state()
        self._publish_outages()
        self._publish_problems()
        self._event(
            "connection_lost",
            router_up=snapshot.router_up,
            attempts=self.failure_count,
        )

        self._ensure_recovery()

    def run(self) -> None:
        host = os.environ["MQTT_HOST"]
        port = int(os.environ["MQTT_PORT"])
        self.mqtt.connect(host, port, keepalive=60)
        self.mqtt.loop_start()
        self.telemetry_runner.start()
        periodic_speedtest = threading.Thread(
            target=self._periodic_speedtest_loop,
            name="speedtest-periodic",
            daemon=True,
        )
        periodic_speedtest.start()
        traffic_thread = threading.Thread(
            target=self._traffic_loop,
            name="traffic-accounting",
            daemon=True,
        )
        traffic_thread.start()
        release_check_thread = threading.Thread(
            target=self._release_check_loop,
            name="release-check-periodic",
            daemon=True,
        )
        release_check_thread.start()
        try:
            while not self.stop_app.is_set():
                try:
                    snapshot = sample(
                        self.config.router_ip,
                        self.config.connectivity.timeout_seconds,
                    )
                except ConnectivityProbeError as exc:
                    with self.lock:
                        self.connectivity_observed = False
                    self.log.error(
                        "Connectivity probe failed; state is unknown: %s",
                        exc,
                    )
                    self._publish_state()
                    self._publish_problems()
                else:
                    self._observe(snapshot)
                    self._publish_all()
                self.stop_app.wait(self.config.connectivity.interval_seconds)
        finally:
            self.stop_recovery.set()
            self.telemetry_runner.stop()
            if self.recovery_thread is not None:
                # A stopped switch recovery may need to finish both HA API
                # service calls before the process exits.
                self.recovery_thread.join(
                    timeout=(self.ha_api.timeout_seconds * 2) + 5
                )
            if self.mqtt.is_connected():
                self.mqtt.publish(
                    TOPICS["availability"], "offline", qos=1, retain=True
                ).wait_for_publish()
            self.mqtt.loop_stop()
            self.mqtt.disconnect()

    def stop(self, *_args: Any) -> None:
        self.stop_app.set()
        self.stop_recovery.set()


def main() -> None:
    try:
        app = InternetApp()
    except ConfigError as exc:
        raise SystemExit(f"Configuration error: {exc}") from exc
    except ContractDataError as exc:
        raise SystemExit(f"Contract data error: {exc}") from exc

    signal.signal(signal.SIGTERM, app.stop)
    signal.signal(signal.SIGINT, app.stop)
    try:
        app.run()
    except ContractDataError as exc:
        raise SystemExit(f"Contract data error: {exc}") from exc


if __name__ == "__main__":
    main()
