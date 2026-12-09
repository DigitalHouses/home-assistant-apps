from __future__ import annotations

import json
import logging
import queue
import re
import threading
from datetime import datetime, timezone
from dataclasses import dataclass
from typing import Any

from .ups_setup import VALID_STAGES, driver_options
from .ups_nut_settings import NutSettingsError, parse_number
from .config import MqttConfig
from .runtime_settings import LEGACY_SETTING_KEYS, RuntimeSettingError, RuntimeSettings
from .sync_discovery import build_sync_payload
from .topics import (
    Topics,
    UpsTopics,
    state_group_topic,
    ups_state_group_topic,
)
from .ups_policy import PolicyValidationError, parse_policy_value
from .ups_test_schedule import (
    TestScheduleError,
    parse_interval_days_payload,
    parse_time_command_payload,
)


_PROBLEM_ID = re.compile(r"^[a-z0-9_]+$")


@dataclass(frozen=True)
class WillMessage:
    topic: str
    payload: str
    qos: int
    retain: bool


@dataclass(frozen=True)
class SettingUpdate:
    key: str
    value: float


@dataclass(frozen=True)
class FanMaxRpmUpdate:
    fan_id: str
    max_rpm: int


@dataclass(frozen=True)
class TestScheduleUpdate:
    test_type: str
    field: str
    value: int | str


@dataclass(frozen=True)
class PolicyDraftUpdate:
    key: str
    value: int


def build_lwt(topics: Topics) -> WillMessage:
    return WillMessage(topics.availability, "offline", 1, True)


class MqttEvents:
    def __init__(self, topics: Topics, settings: RuntimeSettings) -> None:
        self.topics = topics
        self.settings = settings
        self.ups_topics: UpsTopics | None = None
        self.refresh_requested = threading.Event()
        self.restart_requested = threading.Event()
        self.check_updates_requested = threading.Event()
        self.install_update_requested = threading.Event()
        self.auto_update_updates: queue.SimpleQueue[bool] = queue.SimpleQueue()
        self.backup_limit_updates: queue.SimpleQueue[int] = queue.SimpleQueue()
        self.refresh_in_progress = threading.Event()
        self.reconnect_requested = threading.Event()
        self.ups_setup_requests: queue.SimpleQueue[str] = queue.SimpleQueue()
        self.ups_setup_driver_updates: queue.SimpleQueue[str] = queue.SimpleQueue()
        self.ups_nut_setting_updates: queue.SimpleQueue[tuple[str, int | None]] = queue.SimpleQueue()
        self.ups_scan_requested = threading.Event()
        self.ups_scan_in_progress = threading.Event()
        self.fan_max_rpm_updates: queue.SimpleQueue[FanMaxRpmUpdate] = queue.SimpleQueue()
        self.ups_refresh_requested = threading.Event()
        self.ups_refresh_in_progress = threading.Event()
        self.ups_test_standard_requested = threading.Event()
        self.ups_test_quick_requested = threading.Event()
        self.ups_test_deep_requested = threading.Event()
        self.ups_test_stop_requested = threading.Event()
        self.ups_reconnect_requested = threading.Event()
        self.ups_policy_apply_requested = threading.Event()
        self.ups_beeper_updates: queue.SimpleQueue[bool] = queue.SimpleQueue()
        self.ups_debug_updates: queue.SimpleQueue[bool] = queue.SimpleQueue()
        self.setting_updates: queue.SimpleQueue[SettingUpdate] = queue.SimpleQueue()
        self.ups_test_schedule_updates: queue.SimpleQueue[TestScheduleUpdate] = queue.SimpleQueue()
        self.ups_policy_updates: queue.SimpleQueue[PolicyDraftUpdate] = queue.SimpleQueue()

    def configure_ups(self, topics: UpsTopics) -> None:
        self.ups_topics = topics

    def handle_ha_online(self) -> None:
        self.reconnect_requested.set()
        if self.ups_topics is not None:
            self.ups_reconnect_requested.set()

    def handle_message(self, topic: str, payload: bytes) -> bool:
        text = payload.decode("utf-8", errors="replace").strip()
        if topic == self.topics.refresh:
            if text.upper() == "PRESS":
                if self.refresh_in_progress.is_set() or self.refresh_requested.is_set():
                    return True
                self.refresh_requested.set()
                return True
            return False
        if topic == self.topics.restart_agent:
            if text.upper() != "PRESS":
                return False
            # Повторные нажатия не создают очередь перезапусков.
            self.restart_requested.set()
            return True
        if topic in (self.topics.update_check, self.topics.update_install):
            if text.upper() != "PRESS":
                return False
            request = (
                self.check_updates_requested if topic == self.topics.update_check
                else self.install_update_requested
            )
            request.set()
            return True
        if topic == f"{self.topics.base}/backup/history_limit/set":
            if re.fullmatch(r"(?:[1-9]|[1-4][0-9]|50)(?:\.0+)?", text):
                self.backup_limit_updates.put(int(text.split(".", 1)[0]))
                return True
            return False
        if topic == self.topics.update_auto_set:
            if text not in {"ON", "OFF"}:
                return False
            self.auto_update_updates.put(text == "ON")
            return True
        setup_prefix = f"{self.topics.base}/ups/setup"
        if topic == f"{setup_prefix}/driver/set":
            if text in driver_options():
                self.ups_setup_driver_updates.put(text)
                return True
            return False
        if topic.startswith(setup_prefix + "/settings/") and topic.endswith("/set"):
            key = topic[len(setup_prefix + "/settings/"):-len("/set")]
            try:
                value = parse_number(key, text)
            except NutSettingsError:
                return False
            self.ups_nut_setting_updates.put((key, value))
            return True
        if topic.startswith(setup_prefix + "/"):
            stage = topic[len(setup_prefix) + 1:]
            if stage in {"configure", "configure_maintenance", "discard"} and text.upper() == "PRESS":
                # Ordered with numeric draft edits; a subsequent edit cannot
                # accidentally become part of a previously pressed Apply.
                self.ups_nut_setting_updates.put((stage, None))
                return True
            if stage in VALID_STAGES and text.upper() == "PRESS":
                self.ups_setup_requests.put(stage)
                return True
            return False
        if topic == self.topics.ups_scan:
            if text.upper() == "PRESS":
                if self.ups_scan_in_progress.is_set() or self.ups_scan_requested.is_set():
                    return True
                self.ups_scan_requested.set()
                return True
            return False
        fan_prefix = f"{self.topics.fan_max_rpm_prefix}/"
        fan_suffix = "/max_rpm/set"
        if topic.startswith(fan_prefix) and topic.endswith(fan_suffix):
            fan_id = topic[len(fan_prefix):-len(fan_suffix)]
            if _PROBLEM_ID.fullmatch(fan_id) is None:
                return False
            # HA MQTT number may serialize an integral box value as "1700.0".
            if len(text) > 32 or re.fullmatch(
                r"(?:0|[1-9][0-9]{0,4})(?:\.0+)?", text
            ) is None:
                return False
            max_rpm = int(text.split(".", 1)[0])
            if max_rpm > 30000:
                return False
            self.fan_max_rpm_updates.put(FanMaxRpmUpdate(fan_id, max_rpm))
            return True
        if self.ups_topics is not None and topic == self.ups_topics.refresh:
            if text.upper() == "PRESS":
                if (
                    self.ups_refresh_in_progress.is_set()
                    or self.ups_refresh_requested.is_set()
                ):
                    return True
                self.ups_refresh_requested.set()
                return True
            return False
        if self.ups_topics is not None and topic == self.ups_topics.test_standard:
            if text.upper() == "PRESS":
                self.ups_test_standard_requested.set()
                return True
            return False
        if self.ups_topics is not None and topic == self.ups_topics.test_quick:
            if text.upper() == "PRESS":
                self.ups_test_quick_requested.set()
                return True
            return False
        if self.ups_topics is not None and topic == self.ups_topics.test_deep:
            if text.upper() == "PRESS":
                self.ups_test_deep_requested.set()
                return True
            return False
        if self.ups_topics is not None and topic == self.ups_topics.test_stop:
            if text.upper() == "PRESS":
                self.ups_test_stop_requested.set()
                return True
            return False
        if self.ups_topics is not None and topic == self.ups_topics.debug_set:
            if text.upper() in {"ON", "OFF"}:
                self.ups_debug_updates.put(text.upper() == "ON")
                return True
            return False
        if self.ups_topics is not None and topic == self.ups_topics.beeper_set:
            normalized = text.upper()
            if normalized == "ON":
                self.ups_beeper_updates.put(True)
                return True
            if normalized == "OFF":
                self.ups_beeper_updates.put(False)
                return True
            return False
        if self.ups_topics is not None:
            policy_topics = {
                self.ups_topics.policy_charge_threshold_set: (
                    "shutdown_battery_charge_threshold_percent"
                ),
                self.ups_topics.policy_runtime_reserve_set: "runtime_reserve_seconds",
            }
            policy_key = policy_topics.get(topic)
            if policy_key is not None:
                value = parse_policy_value(policy_key, text)
                self.ups_policy_updates.put(PolicyDraftUpdate(key=policy_key, value=value))
                return True
            if topic == self.ups_topics.policy_apply:
                if text.upper() == "PRESS":
                    self.ups_policy_apply_requested.set()
                    return True
                return False

            schedule_topics = {
                self.ups_topics.test_quick_interval_days_set: (
                    "quick",
                    "interval_days",
                    parse_interval_days_payload,
                ),
                self.ups_topics.test_quick_time_set: (
                    "quick",
                    "preferred_time",
                    parse_time_command_payload,
                ),
                self.ups_topics.test_deep_interval_days_set: (
                    "deep",
                    "interval_days",
                    parse_interval_days_payload,
                ),
                self.ups_topics.test_deep_time_set: (
                    "deep",
                    "preferred_time",
                    parse_time_command_payload,
                ),
            }
            schedule_target = schedule_topics.get(topic)
            if schedule_target is not None:
                test_type, field, parser = schedule_target
                value = parser(text)
                self.ups_test_schedule_updates.put(
                    TestScheduleUpdate(test_type=test_type, field=field, value=value)
                )
                return True

        prefix = f"{self.topics.settings_prefix}/"
        suffix = "/set"
        if topic.startswith(prefix) and topic.endswith(suffix):
            key = topic[len(prefix):-len(suffix)]
            if key in LEGACY_SETTING_KEYS:
                return False
            value = self.settings.apply(key, text)
            self.setting_updates.put(SettingUpdate(key=key, value=value))
            return True
        return False


class MqttBridge(MqttEvents):
    def __init__(
        self,
        config: MqttConfig,
        topics: Topics,
        settings: RuntimeSettings,
        discovery_payload: dict[str, Any],
        *,
        client: Any | None = None,
        publish_timeout_seconds: float = 5.0,
        sync_version: str | None = None,
    ) -> None:
        super().__init__(topics, settings)
        self.config = config
        self.discovery_payload = discovery_payload
        self.sync_payload = (
            build_sync_payload(sync_version, topics.sync.rsplit("/", 2)[-2])
            if sync_version is not None else None
        )
        self.publish_timeout_seconds = publish_timeout_seconds
        self.log = logging.getLogger(__name__)
        self.connected = threading.Event()
        self.wake_requested = threading.Event()
        if client is None:
            import paho.mqtt.client as mqtt
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=topics.device_id)
        self.client = client
        # Paho owns retry timing; never create a second reconnect loop.
        if hasattr(client, 'reconnect_delay_set'):
            client.reconnect_delay_set(60, 60)
        client.connect_timeout = 5
        if hasattr(client, 'max_queued_messages_set'):
            client.max_queued_messages_set(64)
        if hasattr(client, 'max_inflight_messages_set'):
            client.max_inflight_messages_set(20)
        self._diagnostic_lock = threading.Lock()
        self._pending_ack: dict[int, bool] = {}
        self._rejected_ack: set[int] = set()
        self._diagnostic = {
            'state': 'DISCONNECTED', 'last_connected': None, 'last_reconnect': None,
            'last_ack': None, 'last_error': None, 'publication_state': 'idle',
            'reconnect_delay_seconds': 60, 'connect_timeout_seconds': 5,
        }
        if config.username:
            self.client.username_pw_set(config.username, config.password)
        will = build_lwt(topics)
        self.client.will_set(will.topic, payload=will.payload, qos=will.qos, retain=will.retain)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        self.client.on_publish = self._on_publish
        self.client.on_connect_fail = self._on_connect_fail

    def configure_ups(self, topics: UpsTopics) -> None:
        super().configure_ups(topics)

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if getattr(reason_code, "is_failure", False):
            self.connected.clear()
            self._connection_error('connection rejected')
            return
        stamp = datetime.now(timezone.utc).isoformat()
        with self._diagnostic_lock:
            if self._diagnostic['last_connected']:
                self._diagnostic['last_reconnect'] = stamp
            self._diagnostic.update(state='CONNECTED', last_connected=stamp, last_error=None)
        self.log.info('MQTT connected')
        self.connected.set()
        client.subscribe(self.topics.ha_status, qos=1)
        client.subscribe(self.topics.refresh, qos=1)
        client.subscribe(self.topics.restart_agent, qos=1)
        client.subscribe(self.topics.update_check, qos=1)
        client.subscribe(self.topics.update_install, qos=1)
        client.subscribe(self.topics.update_auto_set, qos=1)
        client.subscribe(f"{self.topics.base}/backup/history_limit/set", qos=1)
        client.subscribe(self.topics.ups_scan, qos=1)
        client.subscribe(f"{self.topics.base}/ups/setup/+", qos=1)
        client.subscribe(f"{self.topics.base}/ups/setup/driver/set", qos=1)
        client.subscribe(f"{self.topics.base}/ups/setup/settings/+/set", qos=1)
        client.subscribe(f"{self.topics.fan_max_rpm_prefix}/+/max_rpm/set", qos=1)
        client.subscribe(f"{self.topics.base}/ups/refresh", qos=1)
        client.subscribe(f"{self.topics.base}/ups/beeper/set", qos=1)
        client.subscribe(f"{self.topics.base}/ups/debug/set", qos=1)
        client.subscribe(f"{self.topics.base}/ups/test/standard", qos=1)
        client.subscribe(f"{self.topics.base}/ups/test/quick", qos=1)
        client.subscribe(f"{self.topics.base}/ups/test/deep", qos=1)
        client.subscribe(f"{self.topics.base}/ups/test/stop", qos=1)
        client.subscribe(f"{self.topics.base}/ups/test/schedule/quick/interval_days/set", qos=1)
        client.subscribe(f"{self.topics.base}/ups/test/schedule/quick/time/set", qos=1)
        client.subscribe(f"{self.topics.base}/ups/test/schedule/deep/interval_days/set", qos=1)
        client.subscribe(f"{self.topics.base}/ups/test/schedule/deep/time/set", qos=1)
        if self.ups_topics is not None:
            client.subscribe(self.ups_topics.policy_charge_threshold_set, qos=1)
            client.subscribe(self.ups_topics.policy_runtime_reserve_set, qos=1)
            client.subscribe(self.ups_topics.policy_apply, qos=1)
        client.subscribe(f"{self.topics.settings_prefix}/+/set", qos=1)
        if self.ups_topics is not None:
            client.publish(
                self.ups_topics.availability,
                payload="online",
                qos=1,
                retain=True,
            )
        client.publish(self.topics.availability, payload="online", qos=1, retain=True)
        if self.sync_payload is not None:
            client.publish(
                self.topics.sync, payload=self.sync_payload, qos=1, retain=True
            )
        self.handle_ha_online()
        self.wake_requested.set()

    def _on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties) -> None:
        self.connected.clear()
        self._connection_error('connection lost')
        self.wake_requested.set()

    def diagnostics(self) -> dict:
        with self._diagnostic_lock:
            return dict(self._diagnostic)

    def _connection_error(self, error: str) -> None:
        with self._diagnostic_lock:
            changed = self._diagnostic['state'] != 'DISCONNECTED' or self._diagnostic['last_error'] != error
            self._diagnostic.update(state='DISCONNECTED', last_error=error, publication_state='offline')
        if changed:
            self.log.warning('MQTT %s; retry delay 60s, connect timeout 5s', error)

    def _on_connect_fail(self, client, userdata) -> None:
        self.connected.clear()
        self._connection_error('connection failed')

    def _on_publish(self, client, userdata, mid, reason_code=None, properties=None) -> None:
        with self._diagnostic_lock:
            if self._pending_ack.pop(mid, None) is None:
                return
            if getattr(reason_code, 'is_failure', False):
                if len(self._rejected_ack) >= 64:
                    self._rejected_ack.pop()
                self._rejected_ack.add(mid)
                self._diagnostic.update(publication_state='failed', last_error='PUBACK rejected')
                return
            self._diagnostic.update(last_ack=datetime.now(timezone.utc).isoformat(), publication_state='acknowledged', last_error=None)

    def _setting_key(self, topic: str) -> str | None:
        prefix = f"{self.topics.settings_prefix}/"
        suffix = "/set"
        if topic.startswith(prefix) and topic.endswith(suffix):
            return topic[len(prefix):-len(suffix)]
        return None

    def _on_message(self, client, userdata, message) -> None:
        payload = bytes(message.payload)
        text = payload.decode("utf-8", errors="replace").strip()
        if message.topic == f"{self.topics.base}/backup/history_limit/set" and getattr(message, "retain", False):
            self.log.warning("Rejected retained backup history setting")
            return
        if message.topic in {
            self.topics.restart_agent, self.topics.update_check, self.topics.update_install,
            self.topics.update_auto_set,
        } and getattr(message, "retain", False):
            self.log.warning("Rejected retained agent control command")
            return
        if (getattr(self, "ups_topics", None) is not None
                and message.topic == self.ups_topics.debug_set
                and getattr(message, "retain", False)):
            self.log.warning("Rejected retained UPS debug command")
            return
        if message.topic.startswith(f"{self.topics.base}/ups/setup/") and getattr(message, "retain", False):
            self.log.warning("Rejected retained UPS setup command")
            return
        if (message.topic.startswith(f"{self.topics.fan_max_rpm_prefix}/")
                and message.topic.endswith("/max_rpm/set")
                and getattr(message, "retain", False)):
            self.log.warning("Rejected retained fan max RPM command")
            return
        if message.topic == self.topics.ha_status and text.casefold() == "online":
            self.handle_ha_online()
            self.wake_requested.set()
            return
        try:
            handled = self.handle_message(message.topic, payload)
        except RuntimeSettingError as exc:
            key = self._setting_key(message.topic)
            self.log.warning("Rejected MQTT runtime setting: %s", exc)
            if key is not None:
                try:
                    self.publish_setting_value(key, self.settings.get(key))
                except RuntimeSettingError:
                    pass
            return
        except TestScheduleError as exc:
            self.log.warning("Отклонено значение расписания тестов UPS: %s", exc)
            return
        except PolicyValidationError as exc:
            self.log.warning("Отклонено значение UPS Trigger Policy: %s", exc)
            return
        if handled:
            self.wake_requested.set()

    def start(self) -> None:
        with self._diagnostic_lock:
            self._diagnostic['state'] = 'CONNECTING'
        self.client.connect_async(self.config.host, self.config.port, self.config.keepalive_seconds)
        self.client.loop_start()

    def wait_connected(self, timeout: float) -> bool:
        return self.connected.wait(timeout)

    def stop(self) -> None:
        try:
            if self.connected.is_set():
                if self.ups_topics is not None:
                    self._publish(self.ups_topics.availability, "offline", retain=True)
                self._publish(self.topics.availability, "offline", retain=True)
                self.client.disconnect()
        finally:
            self.connected.clear()
            self.client.loop_stop()

    def set_discovery_payload(self, payload: dict[str, Any]) -> None:
        self.discovery_payload = payload

    def _publish(self, topic: str, payload: str, *, retain: bool) -> bool:
        if not self.connected.is_set():
            return False
        try:
            # Serialize publish/MID registration against the network callback:
            # a fast broker must not ACK before its QoS1 MID is registered.
            with self._diagnostic_lock:
                info = self.client.publish(topic, payload=payload, qos=1, retain=retain)
                if getattr(info, 'rc', 1) != 0:
                    self._diagnostic.update(publication_state='failed', last_error='publish rejected locally')
                    return False
                mid = getattr(info, 'mid', None)
                if isinstance(mid, int):
                    self._rejected_ack.discard(mid)
                    if len(self._pending_ack) >= 64:
                        self._pending_ack.pop(next(iter(self._pending_ack)))
                    self._pending_ack[mid] = True
                self._diagnostic['publication_state'] = 'awaiting PUBACK'
            info.wait_for_publish(timeout=self.publish_timeout_seconds)
            is_published = getattr(info, 'is_published', None)
            complete = bool(is_published()) if callable(is_published) else False
            if complete:
                # All publications here are QoS1: Paho marks completion only
                # after PUBACK. Queue admission/timeout is never an ACK.
                with self._diagnostic_lock:
                    if mid in self._rejected_ack:
                        self._rejected_ack.discard(mid)
                        return False
                    self._pending_ack.pop(mid, None)
                    self._diagnostic.update(last_ack=datetime.now(timezone.utc).isoformat(), publication_state='acknowledged', last_error=None)
            else:
                with self._diagnostic_lock:
                    self._diagnostic.update(publication_state='awaiting PUBACK', last_error='PUBACK timeout')
            return complete
        except Exception:
            with self._diagnostic_lock:
                self._diagnostic.update(publication_state='failed', last_error='publish failed')
            return False

    @staticmethod
    def _validate_problem_id(problem_id: str) -> str:
        if not isinstance(problem_id, str) or _PROBLEM_ID.fullmatch(problem_id) is None:
            raise ValueError(f"invalid problem id: {problem_id!r}")
        return problem_id

    def _problem_topic(self, problem_id: str, suffix: str) -> str:
        problem_id = self._validate_problem_id(problem_id)
        return f"{self.topics.base}/problems/{problem_id}/{suffix}"

    def _ups_problem_topic(self, problem_id: str, suffix: str) -> str:
        problem_id = self._validate_problem_id(problem_id)
        if self.ups_topics is None:
            raise RuntimeError("UPS MQTT topics are not configured")
        return f"{self.ups_topics.base}/problems/{problem_id}/{suffix}"

    def publish_discovery(self) -> bool:
        return self._publish(
            self.topics.discovery,
            json.dumps(self.discovery_payload, ensure_ascii=False, separators=(",", ":")),
            retain=True,
        )

    def publish_ups_setup_state(self, payload: dict[str, object]) -> bool:
        """Retained setup status remains available before NUT/UPS selection."""
        return self._publish(
            f"{self.topics.base}/ups/setup/state",
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            retain=True,
        )

    def publish_nfs_diagnostics(self, payload: dict[str, object]) -> bool:
        """Retained NFS incident status; no guest or NFS mount operations."""
        return self._publish(
            f"{self.topics.base}/nfs/diagnostics",
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            retain=True,
        )

    def publish_backup_history(self, payload: dict[str, object]) -> bool:
        return self._publish(
            f"{self.topics.base}/backup/history",
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            retain=True,
        )

    def publish_backup_history_limit(self, limit: int) -> bool:
        return self._publish(
            f"{self.topics.base}/backup/history_limit/state", str(limit), retain=True,
        )

    def publish_backup_event(self, payload: dict[str, object]) -> bool:
        return self._publish(
            f"{self.topics.base}/backup/event",
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            retain=False,
        )

    def publish_memory_diagnostics(self, payload: dict[str, object]) -> bool:
        """Publish bounded read-only memory history as retained MQTT state."""
        return self._publish(
            f"{self.topics.base}/memory/diagnostics",
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            retain=True,
        )

    def publish_host_identity(self, payload: dict[str, str]) -> bool:
        return self._publish(f'{self.topics.base}/host_identity', json.dumps(payload), retain=True)

    def publish_agent_process_cpu(self, payload: dict[str, object]) -> bool:
        return self._publish(
            f"{self.topics.base}/agent/process_cpu/state",
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            retain=True,
        )

    def publish_state(self, payload: dict[str, object]) -> bool:
        return self._publish(
            self.topics.state,
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            retain=True,
        )

    def publish_diagnostic_event(self, payload: dict[str, object]) -> bool:
        return self._publish(
            self.topics.diagnostic_event,
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            retain=False,
        )

    def publish_problem_metric(
        self,
        problem_id: str,
        payload: dict[str, object],
    ) -> bool:
        return self._publish(
            self._problem_topic(problem_id, "metric"),
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            retain=True,
        )

    def publish_problem_state(self, problem_id: str, active: bool) -> bool:
        if not isinstance(active, bool):
            raise ValueError("problem state must be bool")
        return self._publish(
            self._problem_topic(problem_id, "state"),
            "ON" if active else "OFF",
            retain=True,
        )

    def publish_problem_aggregate(self, count: int) -> bool:
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ValueError("problem aggregate count must be a non-negative integer")
        return self._publish(
            f"{self.topics.base}/problems/aggregate",
            str(count),
            retain=True,
        )

    def publish_problem_presentation(self, payload: dict[str, object]) -> bool:
        return self._publish(
            f"{self.topics.base}/problems/presentation",
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            retain=True,
        )

    def clear_legacy_pve_discovery(self) -> bool:
        ok = True
        for topic in self.topics.legacy_discoveries:
            published = self._publish(topic, "", retain=True)
            ok = published and ok
        return ok

    def clear_legacy_state(self) -> bool:
        discovery_ok = self.clear_legacy_pve_discovery()
        state_ok = self._publish(self.topics.state, "", retain=True)
        return discovery_ok and state_ok

    def publish_state_group(self, group: str, payload: dict[str, object]) -> bool:
        return self._publish(
            state_group_topic(self.topics, group),
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            retain=True,
        )

    def clear_retained_topics(self, topics: tuple[str, ...]) -> bool:
        """Delete only retained topics owned by this PVE Agent instance."""
        base = self.topics.base.rstrip("/")
        ok = True
        for topic in sorted(set(topics)):
            if not topic:
                continue
            if topic != base and not topic.startswith(f"{base}/"):
                self.log.warning("Refusing retained cleanup outside owned namespace: %s", topic)
                continue
            published = self._publish(topic, "", retain=True)
            ok = published and ok
        return ok

    def publish_ups_scan_state(self, payload: dict[str, object]) -> bool:
        return self._publish(
            self.topics.ups_scan_state,
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            retain=True,
        )

    def publish_agent_card(self, payload: dict[str, object]) -> bool:
        return self._publish(
            self.topics.agent_card_state,
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            retain=True,
        )

    def publish_update_state(self, payload: dict[str, object]) -> bool:
        return self._publish(
            self.topics.update_state,
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            retain=True,
        )

    def publish_refresh_operation(self, payload: dict[str, object]) -> bool:
        return self._publish(
            self.topics.refresh_operation,
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            retain=True,
        )

    def publish_ups_scan_operation(self, payload: dict[str, object]) -> bool:
        return self._publish(
            self.topics.ups_scan_operation,
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            retain=True,
        )

    def publish_ups_refresh_operation(self, payload: dict[str, object]) -> bool:
        if self.ups_topics is None:
            return False
        return self._publish(
            self.ups_topics.refresh_operation,
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            retain=True,
        )

    def publish_setting_value(self, key: str, value: float) -> bool:
        return self._publish(
            f"{self.topics.settings_prefix}/{key}/state",
            f"{value:g}",
            retain=True,
        )

    def publish_ups_discovery(self, payload: dict[str, object]) -> bool:
        if self.ups_topics is None:
            return False
        return self._publish(
            self.ups_topics.discovery,
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            retain=True,
        )

    def clear_legacy_ups_discovery(self) -> bool:
        if self.ups_topics is None:
            return False
        ok = True
        for topic in self.ups_topics.legacy_discoveries:
            published = self._publish(topic, "", retain=True)
            ok = published and ok
        return ok

    def clear_legacy_ups_state(self) -> bool:
        if self.ups_topics is None:
            return False
        return self._publish(self.ups_topics.state, "", retain=True)

    def publish_ups_debug_state(self, enabled: bool) -> bool:
        if self.ups_topics is None:
            return False
        return self._publish(
            self.ups_topics.debug_state,
            "ON" if enabled else "OFF",
            retain=True,
        )

    def publish_ups_state(self, payload: dict[str, object]) -> bool:
        if self.ups_topics is None:
            return False
        return self._publish(
            self.ups_topics.state,
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            retain=True,
        )

    def publish_ups_diagnostic_event(self, payload: dict[str, object]) -> bool:
        if self.ups_topics is None:
            return False
        return self._publish(
            self.ups_topics.diagnostic_event,
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            retain=False,
        )

    def publish_ups_problem_state(self, problem_id: str, active: bool) -> bool:
        if self.ups_topics is None:
            return False
        if not isinstance(active, bool):
            raise ValueError("UPS problem state must be bool")
        return self._publish(
            self._ups_problem_topic(problem_id, "state"),
            "ON" if active else "OFF",
            retain=True,
        )

    def publish_ups_problem_aggregate(self, count: int) -> bool:
        if self.ups_topics is None:
            return False
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ValueError("UPS problem aggregate count must be a non-negative integer")
        return self._publish(
            f"{self.ups_topics.base}/problems/aggregate",
            str(count),
            retain=True,
        )

    def publish_ups_problem_presentation(self, payload: dict[str, object]) -> bool:
        if self.ups_topics is None:
            return False
        return self._publish(
            f"{self.ups_topics.base}/problems/presentation",
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            retain=True,
        )

    def publish_ups_state_group(self, group: str, payload: dict[str, object]) -> bool:
        if self.ups_topics is None:
            return False
        return self._publish(
            ups_state_group_topic(self.ups_topics, group),
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            retain=True,
        )

    def publish_ups_availability(self, online: bool) -> bool:
        if self.ups_topics is None:
            return False
        return self._publish(
            self.ups_topics.availability,
            "online" if online else "offline",
            retain=True,
        )
