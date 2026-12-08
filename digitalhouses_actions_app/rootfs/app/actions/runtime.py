"""MQTT runtime: Aqara button input, selective Mode Keeper and Z2M light output.

No unverified relay writes or individual blind toggles; six LAB lights use HA WebSocket.
"""
from __future__ import annotations
from collections.abc import Mapping
from copy import deepcopy
from datetime import datetime, timezone
import json
import logging
import math
import os
from pathlib import Path
import queue
import re
import threading
import time

from . import cover_rules, climate_rules, media_rules, profiles, sensor_rules, lights
from .catalog import (CatalogError, candidate_from_mqtt, decode_bridge_devices,
                      resolve_hardware, has_event_actions, has_device_power)
from .actions import ActionError
from .event_log import EventLog
from .diagnostics import record_action_change
from .sensor_engine import SensorEngine
from .relay_timers import RelayTimers
from .schedule_engine import ScheduleEngine
from . import readiness
from .control import HAClient, light_commands, verified_adopted_switch
from .mqtt_lights import plan_batch
from . import profile_feedback
from .lab_lights import (LAB_LIGHTS, authorized_ha_light_ids,
                         partition_commands, plan_lab, SHADOW_SECONDS as HA_SHADOW_SECONDS)
from .light_routes import current_route, group_observed_state
from .keeper_runtime import run_keeper
from .mode_keeper import (capabilities, global_policy, maintained_switch,
                          mode_action_allowed, desired_mode, held_relay, action_channels)
from .configuration import parse_configuration
from .ha_registry import HARegistryClient
from .mqtt_ui import (
    AVAILABILITY, DISCOVERY_TOPIC, ROOT, SCAN_REQUEST,
    AUTO_DAY_NIGHT_STATE, AUTO_DAY_NIGHT_COMMAND, PRODUCT_ID,
    sync_announcement, wire_payload,
)
from .scan import scan_once
from dh_lib_runtime import Operations, AppLifecycle
from dh_lib_ha import SupervisorAPI, HATimezone, HAClient as CoreConnection, HAUnavailable, HAOutcomeUnknown
from .supervisor import SupervisorOptions
from .telemetry import TelemetryClient, TelemetryRunner

LOG = logging.getLogger(__name__)
_IEEE = re.compile(r"^0x[0-9a-f]{16}$")
_BASE_FORBIDDEN = {"homeassistant", "DigitalHouses", "$SYS"}
_FILTERS = tuple(
    "/".join(["+"] * levels) + "/bridge/" + suffix
    for levels in (1, 2, 3) for suffix in ("info", "devices", "state", "groups")
)


def bridge_path(topic: str) -> tuple[str, str] | None:
    base, sep, suffix = topic.rpartition("/bridge/")
    if not sep or suffix not in ("info", "devices", "state", "groups"):
        return None
    parts = base.split("/")
    if not 1 <= len(parts) <= 3 or parts[0] in _BASE_FORBIDDEN or any(
        not segment or segment in {"+", "#", ".", ".."} for segment in parts
    ):
        return None
    return base, suffix


def verified_snapshots(networks: Mapping) -> list[dict]:
    """Require complete, mutually consistent MQTT bridge info+inventory."""
    ready = []
    for base, info in sorted(networks.items()):
        if not isinstance(info, Mapping):
            continue
        raw_info, raw_devices = info.get("info"), info.get("devices")
        if not isinstance(raw_info, bytes) or not isinstance(raw_devices, bytes):
            continue
        try:
            decoded = json.loads(raw_info)
            coord = decoded["coordinator"]["ieee_address"]
            if not isinstance(coord, str) or not _IEEE.fullmatch(coord.lower()):
                continue
            devices = decode_bridge_devices(raw_devices)
            peers = [d.get("ieee_address") for d in devices
                     if d.get("type") == "Coordinator"]
            if len(peers) != 1 or not isinstance(peers[0], str) or peers[0].lower() != coord.lower():
                continue
        except (KeyError, ValueError, TypeError, AttributeError, CatalogError):
            continue
        ready.append({
            "base_topic": base,
            "coordinator_ieee": coord.lower(),
            "devices": raw_devices,
            "groups": info.get("groups"),
            "states": deepcopy(info.get("states", {})),
        })
    return ready


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_previous(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        raw = path.read_bytes()
        if len(raw) > 262144:
            raise ValueError("Last scan file exceeds limit")
        record = json.loads(raw)
    except (OSError, ValueError) as exc:
        LOG.warning("Unable to load prior scan record: %s", exc)
        return None
    return record if isinstance(record, dict) else None


def _save_previous(path: Path, report: dict) -> None:
    encoded = json.dumps(report, ensure_ascii=False, separators=(",", ":"))
    if len(encoded.encode("utf-8")) > 262144:
        raise CatalogError("Scan report exceeds persistent size limit")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(encoded, encoding="utf-8")
    tmp.replace(path)


class Application:
    """Single MQTT client, manual adopt, narrow light control, settings keeper."""
    def __init__(self, mqtt_module, *, options: SupervisorOptions | None = None,
                 registry: HARegistryClient | None = None,
                 last_scan_path: Path = Path("/data/last_scan.json"),
                 version: str | None = None, ha_client: HAClient | None = None,
                 event_log_path: Path | None = None, journal=None, telemetry_authorized=None):
        self.version = version if version is not None else os.environ["APP_VERSION"]
        self.options = options or SupervisorOptions()
        self._ha_transport = CoreConnection(registries=True) if registry is None else None
        self.registry = registry if registry is not None else HARegistryClient(self._ha_transport)
        self._ha_events = queue.Queue(maxsize=8192)
        self._ha_overflow = threading.Event()
        self._ha_generation = None
        self._ha_status = None
        self._ha_metadata_ready = False
        self._ha_status_serial = 0
        self._ha_applied_status_serial = 0
        self._ha_unsubscribe = []
        options_snapshot = self.options.read()
        self.config = parse_configuration(options_snapshot)
        self.globals = global_policy(options_snapshot)
        self.auto_scan_interval = options_snapshot.get("auto_scan_interval", 60)
        # The activation gate is at the App entry point. The runtime keeps
        # telemetry failure independent of equipment control.
        self.telemetry = None
        self.telemetry_runner = None
        if options_snapshot.get("telemetry_enabled") is True and telemetry_authorized is not False:
            try:
                self.telemetry = TelemetryClient(product=PRODUCT_ID, enabled=True, version=self.version, released=False)
                self.telemetry_runner = TelemetryRunner(self.telemetry)
            except (OSError, ValueError) as exc:
                # A failed telemetry identity must never interrupt light
                # control or be silently replaced with a fresh identifier.
                LOG.error(
                    "Actions telemetry unavailable (persistent state error): %s; "
                    "lighting remains operational; saved identity preserved", exc
                )
                self.telemetry = None
                self.telemetry_runner = None
        self._previous = _load_previous(last_scan_path)
        self._previous_path = last_scan_path
        self._stop = threading.Event()
        self._ha_client = ha_client if ha_client is not None else HAClient(self._ha_transport, metadata_epoch=lambda:self._ha_status_serial if self._ha_metadata_current() else None)
        self._jobs = queue.Queue(maxsize=64)
        self.event_log = EventLog(event_log_path, on_change=(
            lambda row, previous: record_action_change(journal, row, previous))
            if journal is not None else None)
        self.journal = journal
        self._diagnostic_mqtt = None
        self._diagnostic_scan = None
        self.ha_timezone = HATimezone(last_scan_path.with_name("ha_timezone")) if journal is not None else None
        if self.ha_timezone is not None:
            zone, fallback = self.ha_timezone.snapshot()
            if not fallback:
                self.event_log.set_timezone(zone)
        self._last_action = {"state": "idle", "at": None, "switch": None,
                             "action": None, "target": None, "error": None}
        self._last_action_at = {}
        self._last_mode_request = {}
        self._mode_pending = {}
        self._mode_probes = {}
        self._fresh_fields = set()
        self._light_availability = {}
        self._input_availability = {}
        self._last_details_payload = None
        self._last_problems_payload = None
        self._target_registries = None
        self._temperature_unit = None
        self._home_profile = None
        self._lights_path = last_scan_path.with_name("lights.json")
        self.light_settings_error = None
        try:
            self.light_settings = lights.read(self._lights_path)
        except (OSError, ValueError, TypeError) as exc:
            LOG.error("Lights settings unavailable; adaptation disabled: %s", exc)
            self.light_settings = {}
            self.light_settings_error = str(exc)
        self.solar_clock = lights.SolarClock()
        self._next_adaptive = 0.
        self._adaptive_block = None
        self._global_mode = None
        self._global_profiles = None
        self._global_schedule = None
        self._last_refresh = None
        self._light_shadows = {}
        self._ha_shadows = {}
        self._light_observed_at = {}
        self._light_probe_at = {}
        self._mutex = threading.RLock()
        self._scan_lock = threading.Lock()
        self._settings_lock = threading.Lock()
        self.target_catalog = {}
        self._lighting_snapshot = {}
        self._lighting_snapshot_at = None
        self.sensor_catalog = {}
        self.sensor_engine = SensorEngine(self,last_scan_path.with_name("sensor_timers.json"))
        self.relay_timers = RelayTimers(self)
        self.readiness = readiness.Readiness()
        self.schedule_engine = ScheduleEngine(self,last_scan_path.with_name("schedule_history.json"))
        if self._ha_transport is not None and self.ha_timezone is not None:
            zone,fallback=self.ha_timezone.snapshot()
            if not fallback:self.schedule_engine.baseline(zone,None)
        self.device_details = []
        self._key_observations = {}
        self._networks: dict[str, dict] = {}
        self._subscribed: set[str] = set()
        self._scan = {"state": "idle", "started_at": None,
                      "finished_at": None, "duration_seconds": None, "error": None}
        self._operations = Operations(names=("refresh",))
        self._operation_guard = threading.Lock()
        token = os.environ.get("SUPERVISOR_TOKEN")
        self.lifecycle = AppLifecycle(PRODUCT_ID, self.version, SupervisorAPI(token, timeout=10)) if token else None
        self._refresh_state = {"state":"idle","started_at":None,"finished_at":None,
                               "duration_seconds":None,"error":None}
        if hasattr(mqtt_module, "CallbackAPIVersion"):
            self.client = mqtt_module.Client(
                mqtt_module.CallbackAPIVersion.VERSION1,
                client_id="dh-actions-app",
            )
        else:
            self.client = mqtt_module.Client(client_id="dh-actions-app")
        user = os.getenv("MQTT_USER", "")
        if user:
            self.client.username_pw_set(user, os.getenv("MQTT_PASSWORD", ""))
        self.client.will_set(AVAILABILITY, "offline", qos=1, retain=True)
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

    def _publish(self, path: str, data, retain: bool = True) -> None:
        payload = data if isinstance(data, str) else json.dumps(
            data, ensure_ascii=False, separators=(",", ":")
        )
        result = self.client.publish(path, payload, qos=1, retain=retain)
        if getattr(result, "rc", 1) != 0:
            LOG.error("MQTT publication failed: %s", path)
            return False
        return True

    def _subscribe(self, topic: str) -> None:
        with self._mutex:
            if topic in self._subscribed:
                return
            result = self.client.subscribe(topic, qos=1)
            if result[0] == 0:
                self._subscribed.add(topic)
            else:
                LOG.error("MQTT subscription failed: %s", topic)

    def sensitivity_routes(self):
        from .sensitivity import routes
        result=routes(self._networks,getattr(self,"_target_registries",None),self.sensor_catalog,self._fresh_fields,self._input_availability)
        if not self.sensor_engine.ready:
            for route in result.values():
                route["online"]=False
                for feature in route["fields"].values():feature["actual"]=None
        return result

    def _sync_light_topics(self):
        """Subscribe to verified route availability and Z2M state topics."""
        for route in self.config.get("light_routes", {}).values():
            base, name = route["base_topic"], route["friendly_name"]
            if base not in self._networks:
                continue
            self._subscribe(base + "/" + name)
            self._subscribe(base + "/" + name + "/availability")

    def _publish_all(self):
        self._publish(DISCOVERY_TOPIC, wire_payload(self.version))
        self._publish(ROOT + "/version", self.version)
        self._publish_auto_day_night()
        self._publish(ROOT + "/scan_state", dict(self._scan))
        self._publish(ROOT + "/scan_details", {"state": "ready" if self._previous else "unknown",
                                               **(self._previous or {})})
        self._publish_details(force=True)
        self._publish(ROOT + "/last_action", dict(self._last_action))
        self._publish_card()
        self._publish(ROOT + "/refresh_state", self._refresh_state)
        self._publish(ROOT + "/last_refresh", self._last_refresh or "unknown")

    def _publish_auto_day_night(self):
        with self._mutex:
            self._publish(AUTO_DAY_NIGHT_STATE, "ON" if self.globals["auto_day_night"] else "OFF")

    def _apply_global_policy(self, policy):
        # Caller holds _mutex. Invalidate queued adaptations on a real flag
        # change without replaying the current mode or changing its value.
        changed = self.globals["auto_day_night"] != policy["auto_day_night"]
        old_interval=self.globals.get("adaptive_interval_minutes",lights.DEFAULT_INTERVAL_MINUTES)
        new_interval=policy.get("adaptive_interval_minutes",lights.DEFAULT_INTERVAL_MINUTES)
        if old_interval!=new_interval and self._next_adaptive:
            self._next_adaptive+=(new_interval-old_interval)*60
        self.globals = policy
        if changed:
            self._home_profile = deepcopy(self._home_profile)
        return changed

    def set_auto_day_night(self, enabled):
        if type(enabled) is not bool:
            raise CatalogError("auto_day_night must be boolean")
        with self._settings_lock:
            # Do not hold the MQTT/state lock across Supervisor HTTP I/O.
            self.options.set_auto_day_night(enabled)
            with self._mutex:
                self._apply_global_policy({**self.globals, "auto_day_night": enabled})
                self._publish_auto_day_night()
            LOG.info("Automatic Day/Night application: %s", "enabled" if enabled else "disabled")
        return {"auto_day_night": enabled}

    def set_adaptive_interval(self, minutes):
        minutes=lights.interval_minutes(minutes)
        with self._settings_lock:
            self.options.set_adaptive_interval(minutes)
            with self._mutex:
                self._apply_global_policy({**self.globals,"adaptive_interval_minutes":minutes})
            LOG.info("Adaptive CCT interval: %d minutes",minutes)
        return {"adaptive_interval_minutes":minutes}

    def set_adaptive_cct_step(self, kelvin):
        kelvin=lights.cct_step(kelvin)
        with self._settings_lock:
            self.options.set_adaptive_cct_step(kelvin)
            with self._mutex:
                self._apply_global_policy({**self.globals,"adaptive_cct_step_k":kelvin})
            LOG.info("Adaptive CCT minimum step: %d K",kelvin)
        return {"adaptive_cct_step_k":kelvin}

    def _publish_action(self, *, state, switch, action, target, error=None):
        self._last_action = {"state": state, "at": _iso_now(),
                             "switch": switch, "action": action,
                             "target": target, "error": error}
        self._publish(ROOT + "/last_action", dict(self._last_action))

    def _publish_card(self):
        self._publish(ROOT + "/card", self._operations.snapshot()["card"])

    def _publish_details(self, force=False):
        """Publish device identity/fingerprint problems without relay writes."""
        with self._mutex:
            config = deepcopy(self.config)
            networks = verified_snapshots(self._networks)
            bridge_states = {base: net.get("bridge_state") for base,net in self._networks.items()}
            availability = dict(self._input_availability)
            target_catalog = deepcopy(self.target_catalog)
            routes = dict(config.get("light_routes", {}))
            light_availability = dict(self._light_availability)
            fresh = set(self._fresh_fields)
        problems = list(config.get("binding_problems", []))
        observed_targets = {}
        key_observations = {}
        for room in config["rooms"]:
            for switch in room["switches"]:
                peers = []
                unverified = []
                verified_power = False
                for network in networks:
                    if network["coordinator_ieee"] != switch["coordinator_ieee"]:
                        continue
                    for device in decode_bridge_devices(network["devices"]):
                        if device.get("friendly_name") != switch["logical_name"]:
                            continue
                        try:
                            candidate = candidate_from_mqtt(
                                device,
                                coordinator_ieee=network["coordinator_ieee"],
                                base_topic=network["base_topic"],
                                reported_state=network["states"].get(
                                    device["friendly_name"]
                                ),
                            )
                            if candidate is None:
                                raise CatalogError("Unsupported Aqara input profile")
                            peers.append(candidate)
                            if (candidate["ieee"] == switch["ieee"] and
                                    candidate["base_topic"] == switch["base_topic"] and
                                    has_device_power(device)):
                                verified_power = True
                        except (CatalogError, KeyError) as exc:
                            unverified.append(str(exc))
                if not switch.get("enabled", True):
                    result = {"status": "disabled"}
                elif unverified:
                    result = {"status": "unverified", "reason": "; ".join(unverified)}
                else:
                    result = resolve_hardware(switch, peers)
                    # Only explicit keep_mode is a contract. Captured
                    # non-managed factory settings must never be compared
                    # against the current state as an error.
                    if (result["status"] == "same" and switch.get("keep_mode")
                            and not maintained_switch(switch, self.globals)):
                        current = next((n["states"].get(switch["logical_name"], {})
                                        for n in networks
                                        if n["coordinator_ieee"] == switch["coordinator_ieee"]
                                        and n["base_topic"] == switch["base_topic"]), {})
                        from .mode_keeper import MODE_TO_RELAY
                        mismatches = [key for key in switch["keep_mode"]
                                      if current.get(MODE_TO_RELAY[key][0]) not in
                                         (None, desired_mode(switch["keep_mode"][key])) or
                                         (held_relay(switch["keep_mode"][key]) and
                                          current.get(MODE_TO_RELAY[key][1]) not in
                                          (None, held_relay(switch["keep_mode"][key])))]
                        if mismatches:
                            result = {"status":"keep_mode_mismatch",
                                      "reason":"Protected keys drifted: " + ", ".join(mismatches)}
                bridge_status = bridge_states.get(switch["base_topic"])
                input_status = availability.get((switch["base_topic"], switch["logical_name"]), "unknown")
                if result["status"] == "same" and (bridge_status == "offline" or input_status == "offline"):
                    result = {"status":"offline","reason":"Zigbee2MQTT or input reports offline"}
                elif result["status"] == "missing" and not any(
                        n["coordinator_ieee"] == switch["coordinator_ieee"] for n in networks):
                    result = {"status":"offline" if bridge_status == "offline" else "unknown",
                              "reason":"No current inventory for this coordinator"}
                if switch.get("power_meter"):
                    ident = (switch["base_topic"], switch["logical_name"])
                    reading = next((n["states"].get(ident[1],{}).get("power")
                                    for n in networks
                                    if n["base_topic"] == ident[0]
                                    and n["coordinator_ieee"] == switch["coordinator_ieee"]), None)
                    verified = resolve_hardware(switch, peers)["status"] == "same"
                    switch["power_w"] = (reading if verified and verified_power and
                        bridge_status == "online" and input_status != "offline" and
                        (*ident, "power") in fresh and type(reading) in (int,float) and
                        math.isfinite(reading) else None)
                # Ingress-only readout: never confuse the configured keeper
                # policy with the actual relay or reported operation mode.
                ident = (switch["base_topic"],switch["logical_name"])
                if (resolve_hardware(switch,peers)["status"] == "same" and not unverified
                        and bridge_status == "online" and input_status != "offline"):
                    from .mode_keeper import MODE_TO_RELAY
                    current=next((n["states"].get(ident[1],{}) for n in networks
                                  if n["base_topic"]==ident[0] and n["coordinator_ieee"]==switch["coordinator_ieee"]),{})
                    for key in switch.get("mode_channels",[]):
                        if key not in MODE_TO_RELAY:continue
                        mode_field,relay_field=MODE_TO_RELAY[key]
                        actual={}
                        if (*ident,mode_field) in fresh and current.get(mode_field) in ("control_relay","decoupled"):
                            actual["mode"]=current[mode_field]
                        if (*ident,relay_field) in fresh and current.get(relay_field) in ("ON","OFF"):
                            actual["relay"]=current[relay_field]
                        if actual:key_observations.setdefault(switch["entity_id"],{})[key]=actual
                result["availability"] = input_status
                switch["runtime"] = result
                # The public tree shows the saved choices, including disabled
                # or invalid actions; the execution tree remains fail-closed.
                effective = switch.get("bindings", {})
                switch["bindings"] = switch.get("configured_bindings",effective)
                for action, rule in switch["bindings"].items():
                    rule["enabled"] = action in effective and switch.get("enabled",False)
                    for eid in rule.get("targets",[]):
                        target = target_catalog.get(eid, {})
                        state = target.get("state", "unknown")
                        route = routes.get(eid)
                        if route:
                            ident = (route["base_topic"],route["friendly_name"])
                            if bridge_states.get(ident[0]) != "online" or light_availability.get(ident) != "online":
                                state = "unavailable" if bridge_states.get(ident[0]) == "offline" or light_availability.get(ident) == "offline" else "unknown"
                            elif route.get("kind")=="group":
                                live=next((n for n in networks if n["base_topic"]==ident[0]),{})
                                reported=group_observed_state(route,live,fresh)
                                state=reported.lower() if reported else "unknown"
                            elif (*ident,"state") in fresh:
                                reported = next((n["states"].get(ident[1],{}).get("state")
                                                 for n in networks if n["base_topic"]==ident[0]),None)
                                state = reported.lower() if reported in ("ON","OFF") else "unknown"
                        observed_targets[eid] = state
                        if state in (None,"unknown","unavailable",""):
                            problems.append({"object_name":eid,"category":"target_unavailable",
                                             "reason":"Target not found" if not target and not route else state})
                if result["status"] not in ("same", "disabled"):
                    problems.append({
                        "object_name": switch["logical_name"],
                        "category": result["status"],
                        "reason": result.get("reason"),
                    })
        from .light_rules import parse_rule
        orphan_devices = []
        for row in config.get("orphan_bindings",[]):
            bindings = {k:parse_rule(v) for k,v in row["actions"].items()}
            for rule in bindings.values():
                rule["enabled"] = False
                for eid in rule["targets"]:
                    observed_targets[eid] = target_catalog.get(eid,{}).get("state","unknown")
            orphan_devices.append({"entity_id":row["entity_id"],"logical_name":row["entity_id"],
                "base_topic":"—","fingerprint":{"model":"—","actions":[]},"settings":{},
                "bindings":bindings,"runtime":{"status":"missing","reason":"Not adopted"}})
        if orphan_devices:
            config["rooms"].append({"area_id":None,"name":"Не обнаружены","switches":orphan_devices})
        details = {"state":"ready","rooms":config["rooms"],"target_states":observed_targets}
        # Deduplicate diagnostics and avoid a 15-second Recorder event when
        # nothing changed. MQTT/HA reconnect republish is explicit.
        problems = list({(x["object_name"],x["category"],x.get("reason")):x for x in problems}.values())
        diagnostic = {"state":"ready","active":problems[:100],"count":len(problems)}
        with self._mutex:
            self.device_details = deepcopy(config["rooms"])
            self._key_observations = key_observations
            if force or details != self._last_details_payload:
                if self._publish(ROOT + "/devices",details):
                    self._last_details_payload = details
            if force or diagnostic != self._last_problems_payload:
                if self._publish(ROOT + "/problems",diagnostic):
                    self._last_problems_payload = diagnostic

    def diagnostic(self, level, code, **params):
        if self.journal is not None:
            try:
                self.journal.record(level, code, **params)
            except Exception:
                LOG.warning("Actions diagnostic journal unavailable")

    def _mqtt_diagnostic(self, state, rc=None):
        if state == self._diagnostic_mqtt:
            return
        self._diagnostic_mqtt = state
        if state == "connected":
            self.diagnostic("success", "mqtt_connected")
        elif state == "disconnected":
            self.diagnostic("warning", "mqtt_disconnected")
        else:
            self.diagnostic("warning", "mqtt_connect_failed", rc=int(rc))

    def _on_connect(self, client, userdata, flags, rc):
        del client, userdata, flags
        if rc != 0:
            LOG.error("MQTT connect failed: %s", rc)
            self._mqtt_diagnostic("failed", rc)
            return
        self._mqtt_diagnostic("connected")
        with self._mutex:
            self._subscribed.clear()
            self._networks.clear()
            self._last_action_at.clear()
            self._last_mode_request.clear()
            self._mode_pending.clear()
            self._mode_probes.clear()
            self._fresh_fields.clear()
            self._key_observations.clear()
            self._light_availability.clear()
            self._input_availability.clear()
            self._light_shadows.clear()
            self._ha_shadows.clear()
            self._light_observed_at.clear()
            self._light_probe_at.clear()
            self._home_profile = None
            self._global_mode = None
            self._global_profiles = None
            self._global_schedule = None
            self.relay_timers.reset()
            self.readiness.reset()
            self.schedule_engine.recovery.disconnect()
        for topic in (*_FILTERS, SCAN_REQUEST, AUTO_DAY_NIGHT_COMMAND, ROOT + "/command/refresh",
                      "homeassistant/status", *profiles.TOPICS, *readiness.TOPICS):
            self._subscribe(topic)
        self._publish(AVAILABILITY, "online")
        self._publish(*sync_announcement(self.version))
        self._publish_all()

    def _on_disconnect(self, client, userdata, rc):
        self.event_log.disconnect()
        del client, userdata
        if rc:
            LOG.warning("MQTT disconnected: %s", rc)
            self._mqtt_diagnostic("disconnected")
        with self._mutex:
            self._subscribed.clear()
            self._networks.clear()
            self._fresh_fields.clear()
            self._key_observations.clear()
            self._light_availability.clear()
            self._input_availability.clear()
            self._light_shadows.clear()
            self._ha_shadows.clear()
            self._light_observed_at.clear()
            self._light_probe_at.clear()
            self._home_profile = None
            self._global_mode = None
            self._global_profiles = None
            self._global_schedule = None
            self.relay_timers.reset()
            self.readiness.reset()
            self.schedule_engine.recovery.disconnect()

    def _on_message(self, client, userdata, message):
        del client, userdata
        if message.topic in readiness.TOPICS:
            with self._mutex:
                self.readiness.receive(message.topic,bytes(message.payload),getattr(message,"retain",False))
                for kind in self.schedule_engine.recovery.closed:
                    if not self.readiness.ready(kind=="zigbee"):
                        self.schedule_engine.recovery.closed[kind]=True
            return
        if message.topic in profiles.TOPICS:
            from .binding_store import decode_json
            raw=bytes(message.payload)
            with self._mutex:
                if message.topic==profiles.CONFIG_TOPIC:
                    try:
                        if len(raw)>4096:raise CatalogError("Global schedule too large")
                        self._global_schedule=profiles.validate_schedule(decode_json(raw))
                    except (CatalogError,ValueError,TypeError,KeyError,OverflowError) as exc:
                        self._global_schedule=None
                        LOG.warning("System Globals schedule rejected: %s",type(exc).__name__)
                    return
                if message.topic==profiles.STATE_TOPIC:
                    self._global_mode=profiles.state_mode(raw)
                else:
                    try:
                        if len(raw)>16384:raise CatalogError("Global profiles too large")
                        self._global_profiles=profiles.validate_profiles(decode_json(raw))
                    except (CatalogError,ValueError,TypeError,KeyError,OverflowError) as exc:
                        self._global_profiles=None
                        LOG.warning("System Globals profiles rejected: %s",type(exc).__name__)
                self._accept_home_profile(
                    profiles.snapshot(self._global_mode,self._global_profiles),
                    retained=message.retain or message.topic==profiles.PROFILES_TOPIC)
            return
        if message.topic == AUTO_DAY_NIGHT_COMMAND:
            raw = bytes(message.payload)
            if not message.retain and not getattr(message, "dup", False) and raw in (b"ON", b"OFF"):
                try:
                    self._jobs.put_nowait((None, None, "Параметры", "SET_AUTO_DAY_NIGHT", [], None, raw == b"ON"))
                except queue.Full:
                    LOG.warning("Day/Night setting rejected: action queue full")
                    self._publish_auto_day_night()
            return
        if message.topic == ROOT + "/command/refresh":
            if not message.retain and bytes(message.payload) == b"REFRESH":
                self.request_operation("refresh")
            return
        if message.topic == SCAN_REQUEST:
            # No startup scan; no retained command replay.
            if not message.retain and bytes(message.payload) == b"SCAN":
                self.request_scan()
            return
        if message.topic == "homeassistant/status":
            if bytes(message.payload)==b"offline":
                with self._mutex:
                    self.readiness.values={}
                    # MQTT HA birth status is a readiness hint, not an
                    # authority on the authenticated Core socket.
                    if self.schedule_engine.recovery:self.schedule_engine.recovery.disconnect()
            if bytes(message.payload) == b"online":
                self._publish_all()
            return
        if message.topic.endswith("/availability"):
            from .sensitivity import features as sensitivity_features
            with self._mutex:
                for base, net in self._networks.items():
                    if not message.topic.startswith(base+"/"):
                        continue
                    name = message.topic[len(base)+1:-len("/availability")]
                    try:
                        inventory = decode_bridge_devices(net["devices"])
                        if not any(d.get("friendly_name")==name and
                                   (has_event_actions(d) or sensitivity_features(d))
                                   for d in inventory):
                            continue
                        raw = bytes(message.payload).decode().strip()
                        value = json.loads(raw).get("state","unknown") if raw.startswith("{") else raw
                        self._input_availability[(base,name)] = value if value in ("online","offline") else "unknown"
                        if value != "online":
                            self._fresh_fields.difference_update(
                                {field for field in self._fresh_fields if field[:2] == (base,name)})
                            self.relay_timers.invalidate(base,name)
                    except (KeyError,CatalogError,ValueError,TypeError,UnicodeError):
                        self._input_availability[(base,name)] = "unknown"
                for route in self.config.get("light_routes", {}).values():
                    base, name = route["base_topic"], route["friendly_name"]
                    if message.topic != base + "/" + name + "/availability":
                        continue
                    try:
                        payload = bytes(message.payload).decode("utf-8")
                        status = payload.strip().lower()
                        if status.startswith("{"):
                            status = str(json.loads(payload).get("state", "")).lower()
                        if status not in ("online", "offline"):
                            status = "unknown"
                    except (UnicodeDecodeError, ValueError, TypeError):
                        status = "unknown"
                    ident = (base, name)
                    self._light_availability[ident] = status
                    if status != "online":
                        self._light_shadows.pop(ident, None)
                        self._light_observed_at.pop(ident, None)
                        self._fresh_fields.discard((base, name, "state"))
                        self.event_log.invalidate(("z2m",*ident))
            return
        parsed = bridge_path(message.topic)
        if parsed:
            base, suffix = parsed
            with self._mutex:
                node = self._networks.setdefault(base, {"states": {}})
                if suffix == "state":
                    try:
                        reported = json.loads(bytes(message.payload))
                        node["bridge_state"] = (
                            reported.get("state") if isinstance(reported, dict)
                            else reported if isinstance(reported, str) else "unknown")
                    except (TypeError, ValueError):
                        node["bridge_state"] = "unknown"
                    if node["bridge_state"] != "online":
                        self._fresh_fields.difference_update(
                            {field for field in self._fresh_fields if field[0] == base})
                        for route in self.config.get("light_routes", {}).values():
                            if route["base_topic"] == base:
                                ident = (base, route["friendly_name"])
                                self._light_availability.pop(ident, None)
                                self._light_shadows.pop(ident, None)
                                self._fresh_fields.discard((base, ident[1], "state"))
                                self.event_log.invalidate(("z2m",*ident))
                        self.relay_timers.invalidate(base)
                    return
                if suffix=="groups":
                    if node.get("groups")!=bytes(message.payload):
                        updated={**node,"groups":bytes(message.payload)}
                        for route in self.config.get("light_routes",{}).values():
                            if (route.get("kind")=="group" and route["base_topic"]==base
                                    and not current_route(route,updated)):
                                ident=(base,route["friendly_name"])
                                self._fresh_fields.discard((*ident,"state"))
                                self._light_shadows.pop(ident,None)
                                self._light_observed_at.pop(ident,None)
                                node["states"].pop(ident[1],None)
                                self.event_log.invalidate(("z2m",*ident))
                    node[suffix]=bytes(message.payload)
                    self._sync_light_topics()
                else:
                    if suffix=="devices" and node.get("devices")!=bytes(message.payload):
                        try:
                            old=decode_bridge_devices(node.get("devices",b"[]"))
                            new=decode_bridge_devices(bytes(message.payload))
                            before={d.get("friendly_name"):d.get("ieee_address") for d in old}
                            after={d.get("friendly_name"):d.get("ieee_address") for d in new}
                            for name in set(before)|set(after):
                                if before.get(name)!=after.get(name):
                                    node["states"].pop(name,None)
                                    self._input_availability.pop((base,name),None)
                                    self._fresh_fields.difference_update({f for f in self._fresh_fields if f[:2]==(base,name)})
                        except (CatalogError,ValueError,TypeError):pass
                    node[suffix] = bytes(message.payload)
                if suffix == "devices":
                    from .sensitivity import features as sensitivity_features
                    try:
                        devices = decode_bridge_devices(node["devices"])
                    except CatalogError:
                        LOG.warning("Invalid Zigbee2MQTT inventory: %s", base)
                        return
                    for device in devices:
                        name = device.get("friendly_name")
                        if isinstance(name, str) and name and device.get("type") != "Coordinator":
                            self._subscribe(base + "/" + name)
                            if has_event_actions(device) or sensitivity_features(device):
                                self._subscribe(base + "/" + name + "/availability")
                    self._sync_light_topics()
            self._publish_details()
            return
        # Only explicit fresh Zigbee2MQTT device actions can trigger a binding.
        # Retained states and replayed frames must never toggle a lamp.
        with self._mutex:
            for base, net in self._networks.items():
                if not message.topic.startswith(base + "/") or message.topic.endswith(("/set", "/get")):
                    continue
                name = message.topic[len(base) + 1:]
                try:
                    devices = decode_bridge_devices(net["devices"])
                    device = next((d for d in devices if d.get("friendly_name") == name
                                   and d.get("type") != "Coordinator"), None)
                    if device is None:
                        # Never interpret group data as an input action.
                        group=next((r for r in self.config.get("light_routes",{}).values()
                                    if r.get("kind")=="group" and r["base_topic"]==base
                                    and r["friendly_name"]==name and current_route(r,net)),None)
                        if group is None:
                            continue
                    data = json.loads(bytes(message.payload))
                    if not isinstance(data, dict):
                        continue
                    previous = net["states"].get(name, {})
                    if not isinstance(previous, dict):
                        previous = {}
                    # Action is transient, never persist it as a future current state.
                    net["states"][name] = {**{k: v for k, v in previous.items()
                                               if k != "action"},
                                           **{k: v for k, v in data.items()
                                              if k != "action"}}
                    if not getattr(message, "retain", False):
                        for field in data:
                            if field != "action":
                                self._fresh_fields.add((base, name, field))
                        if data.get("state") in ("ON", "OFF"):
                            ident = (base, name)
                            self._light_observed_at[ident] = time.monotonic()
                            if not getattr(message, "dup", False):
                                self.event_log.observe(("z2m", *ident), data["state"])
                                if (self.event_log.profile_pending(("z2m",*ident))
                                        and self._light_availability.get(ident)=="online"
                                        and net.get("bridge_state")=="online"
                                        and any(r["base_topic"]==base and r["friendly_name"]==name and current_route(r,net)
                                                for r in self.config.get("light_routes",{}).values())):
                                    self.event_log.observe_light(("z2m",*ident),data)
                            shadow = self._light_shadows.get(ident)
                            if shadow and shadow["value"] == data["state"]:
                                self._light_shadows.pop(ident, None)
                    if device is not None and not getattr(message, "retain", False) and not getattr(message, "dup", False):
                        self.relay_timers.observe(base,name,device,data)
                        for _,relay in capabilities(device).values():
                            if data.get(relay) in ("ON","OFF"):
                                self.event_log.observe(("relay",base,name,relay),data[relay])
                        if any(sw.get("relay_timers") and sw["base_topic"]==base and sw["logical_name"]==name
                               for room in self.config["rooms"] for sw in room["switches"]):
                            self.relay_timers.tick(enqueue=False)
                        self._process_adopted_event(base, net, device, data)
                except (KeyError, CatalogError, ValueError, UnicodeDecodeError, TypeError) as exc:
                    LOG.warning("Invalid Z2M state %s: %s", message.topic, exc)
                break

    def _input_mode_allowed(self, sw, action, net, device, maintenance):
        """Use the same observed-mode gate before queueing and dispatch."""
        base, name = sw["base_topic"], sw["logical_name"]
        if (net.get("bridge_state") == "offline" or
                self._input_availability.get((base,name)) == "offline"):
            return False
        features = capabilities(device)
        if not mode_action_allowed(sw, action, net.get("states", {}).get(name, {}),
                                   features, maintenance):
            return False
        return all((base, name, field) in self._fresh_fields
                   for key in action_channels(action, features) if key in features
                   for field in (features[key] if held_relay(sw.get("keep_mode",{}).get(key))
                                 else (features[key][0],)))

    def _process_adopted_event(self, base, net, device, data):
        """Requires exact logical identity and observed compatible hardware."""
        raw_info = net.get("info")
        if not isinstance(raw_info, bytes):
            return
        try:
            coordinator = json.loads(raw_info)["coordinator"]["ieee_address"].lower()
            devices = decode_bridge_devices(net["devices"])
            actual_coordinators = [d.get("ieee_address", "").lower() for d in devices
                                   if d.get("type") == "Coordinator"]
            if actual_coordinators != [coordinator]:
                return
        except (KeyError, TypeError, ValueError, UnicodeDecodeError, CatalogError):
            return
        for room in self.config["rooms"]:
            for saved in room["switches"]:
                if not verified_adopted_switch(saved, device, coordinator, base):
                    continue
                name = saved["logical_name"]
                # Old generic baseline restoration is intentionally disabled.
                # Only keys explicitly present in user keep_mode are repaired.
                now = time.monotonic()
                action = data.get("action")
                if not isinstance(action, str) or not action:
                    continue
                if not saved.get("enabled", True):
                    if action in saved.get("fingerprint", {}).get("actions", []):
                        rid = self.event_log.press(base,name,action)
                        self.event_log.finish(rid,"Устройство отключено")
                    continue
                maintenance = maintained_switch(saved, self.globals)
                if not self._input_mode_allowed(saved, action, net, device, maintenance):
                    if action in saved.get("fingerprint", {}).get("actions", []):
                        rid = self.event_log.press(base,name,action)
                        self.event_log.finish(rid,"Maintenance / режим клавиши не подтверждён или не разрешён")
                    continue
                dedupe_key = (coordinator, name, action)
                if now - self._last_action_at.get(dedupe_key, -1e9) < 0.35:
                    LOG.debug("Ignored duplicate action from %s: %s", name, action)
                    continue
                self._last_action_at[dedupe_key] = now
                try:
                    commands = light_commands(saved, action)
                except ActionError as exc:
                    LOG.error("Invalid binding %s / %s: %s", name, action, exc)
                    self._publish_action(state="error", switch=name, action=action,
                                         target=None, error=str(exc))
                    continue
                if commands is None:
                    if action in saved.get("fingerprint", {}).get("actions", []):
                        rid = self.event_log.press(base,name,action)
                        self.event_log.finish(rid,"Нет активной привязки")
                    continue
                targets = [eid for command in commands for eid in command["target"]["entity_id"]]
                self.sensor_engine.manual_control(targets)
                target_label = ", ".join(targets)
                rid = self.event_log.press(base,name,action,targets)
                try:
                    self._jobs.put_nowait((base, coordinator, name, action, commands, rid,self.sensor_engine.key_token(saved,action,targets)))
                    self._publish_action(state="queued", switch=name, action=action,
                                         target=target_label)
                except queue.Full:
                    self.event_log.finish(rid,"Очередь заполнена",targets)
                    self._publish_action(state="error", switch=name, action=action,
                                         target=target_label, error="Action queue is full")

    def _run_light_probes(self):
        """Rate-limited Z2M state reads so restart never trusts retained state.

        At most two GET requests per Zigbee network per second. Only mapped
        online lights with a verified read capability may be queried.
        """
        while not self._stop.wait(1):
            with self._mutex:
                per_network = {}
                now = time.monotonic()
                for route in self.config.get("light_routes", {}).values():
                    base, name = route["base_topic"], route["friendly_name"]
                    ident = (base, name)
                    if (per_network.get(base, 0) >= 2 or
                            self._light_availability.get(ident) != "online" or
                            (base, name, "state") in self._fresh_fields or
                            not route.get("features", {}).get("state", {}).get("readable") or
                            now - self._light_probe_at.get(ident, -1e9) < 30):
                        continue
                    net = self._networks.get(base, {})
                    if (net.get("bridge_state") != "online" or
                            not current_route(route, net)):
                        continue
                    self._light_probe_at[ident] = now
                    if self._publish(base + "/" + name + "/get",
                                     {"state": ""}, retain=False):
                        per_network[base] = per_network.get(base, 0) + 1

    def _ha_native_targets(self, requested: set[str]) -> set[str]:
        """Registry-verifiable HA-native light candidates with bounded caching.

        An inaccessible registry never grants the HA fallback path.
        Zigbee2MQTT devices remain MQTT-only, even when offline/unmapped.
        """
        if not requested or not self._ha_metadata_current():
            return set()
        try:
            return authorized_ha_light_ids(self.registry.fetch_entities(), requested)
        except Exception:
            return set()

    def _ha_current(self):
        if self._ha_transport is None:  # injected test dependencies
            return True
        status=self._ha_transport.status()
        return (status["ready"] and status["generation"]==self._ha_generation
                and not self._ha_overflow.is_set())

    def _ha_metadata_current(self):
        if not self._ha_current():return False
        if self._ha_transport is None:return True
        return self._ha_metadata_ready and self._ha_status_serial==self._ha_applied_status_serial and all(self._ha_transport.status()["resources"].get(k,{}).get("fresh")
                   for k in ("devices","areas","entities","config"))

    def _lighting_catalog(self):
        if self._ha_metadata_current():
            return self.target_catalog
        catalog={}
        for eid,route in self.config.get("light_routes",{}).items():
            net=self._networks.get(route["base_topic"],{})
            if net.get("bridge_state")!="online" or not current_route(route,net):
                continue
            features=route.get("features",{})
            bounds=features.get("color_temp",{})
            lo,hi=bounds.get("value_min"),bounds.get("value_max")
            cct=(type(lo) in (int,float) and type(hi) in (int,float) and 0<lo<=hi)
            catalog[eid]={"brightness":"brightness" in features,
                          "rgb":bool({"color_xy","color_hs"} & features.keys()),
                          "cct":cct,"min_kelvin":math.ceil(1_000_000/hi) if cct else None,
                          "max_kelvin":math.floor(1_000_000/lo) if cct else None,
                          "transition":"transition" in features}
        return catalog

    def observed_target_state(self, eid, *, verify_route=False):
        """Read cached observed state under _mutex; no new HA/Z2M I/O."""
        route = self.config.get("light_routes", {}).get(eid)
        if not route:
            return self.target_catalog.get(eid, {}).get("state", "unknown") if self._ha_current() else "unknown"
        base, name = route["base_topic"], route["friendly_name"]
        net = self._networks.get(base, {})
        if (net.get("bridge_state") != "online" or
                self._light_availability.get((base,name)) != "online" or
                (verify_route and not current_route(route, net))):
            return "unavailable"
        if route.get("kind") == "group":
            value = group_observed_state(route, net, self._fresh_fields)
        elif (base,name,"state") in self._fresh_fields:
            value = net.get("states", {}).get(name, {}).get("state")
        else:
            value = None
        return value.lower() if value in ("ON","OFF") else "unknown"

    def _test_light_allowed(self, eid):
        return (not self._stop.is_set() and not self.globals["maintenance_mode"]
                and isinstance(eid, str) and re.fullmatch(r"light\.[a-z0-9_]+", eid)
                and eid in self.target_catalog
                and self.observed_target_state(eid, verify_route=True) in ("on","off"))

    def request_light_test(self, eid):
        """Queue exactly one engineer-requested light toggle, not a fake press."""
        with self._mutex:
            if not self._test_light_allowed(eid):
                raise CatalogError("Светильник недоступен или Maintenance активен")
            if self.event_log.active_target(eid):
                raise CatalogError("Ожидается результат предыдущей команды")
            self.sensor_engine.manual_control([eid])
            rid = self.event_log.press("ingress", "Инженер", "TEST", [eid])
            try:
                self._jobs.put_nowait((None, None, "Инженер", "TEST",
                    [{"service":"light.toggle","target":{"entity_id":[eid]}}], rid))
            except queue.Full as exc:
                self.event_log.finish(rid, "Очередь заполнена", [eid])
                raise CatalogError("Очередь заполнена") from exc
            return rid

    def _accept_home_profile(self,snapshot,*,retained=False):
        """Transport-independent normalized input, called under _mutex.
        First/replayed snapshot initializes only. Never schedule home mode here.
        """
        previous=self._home_profile
        if previous==snapshot:return
        self._home_profile=snapshot
        if snapshot:
            ready="day" in snapshot and "night" in snapshot
            was_ready=bool(previous and "day" in previous and "night" in previous)
            if not previous or ready!=was_ready:
                LOG.info("System Globals snapshot: mode=%s profiles=%s",
                         snapshot.get("mode") or "unknown","ready" if ready else "missing")
        if (retained or not previous or not snapshot or previous.get("mode") not in ("day","night")
                or snapshot.get("mode") not in ("day","night")
                or previous["mode"]==snapshot["mode"]):
            return
        before,after=previous["mode"],snapshot["mode"]
        names={"day":"День","night":"Ночь"}
        rid=self.event_log.press("global","Режим дома",names[before]+" → "+names[after])
        if not self.globals.get("auto_day_night"):
            self.event_log.finish(rid,"Автоприменение отключено (auto_day_night)")
            LOG.info("Day/Night transition %s -> %s: automatic application disabled",before,after)
            return
        if self.globals["maintenance_mode"]:
            self.event_log.finish(rid,"Режим обслуживания")
            LOG.info("Day/Night transition %s -> %s: maintenance mode",before,after)
            return
        if after not in snapshot:
            self.event_log.finish(rid,"Глобальные профили отсутствуют или некорректны")
            LOG.warning("Day/Night transition %s -> %s: global profiles missing or invalid",before,after)
            return
        try:
            self._jobs.put_nowait((None,None,"Режим дома","AUTO_PROFILE",[],rid,snapshot))
            self.event_log.finish(rid,"Применение профиля в очереди")
            LOG.info("Day/Night transition %s -> %s: profile application queued",before,after)
        except queue.Full:
            self.event_log.finish(rid,"Очередь заполнена")
            LOG.warning("Day/Night transition skipped: queue full")

    def _tick_adaptive(self):
        """One bounded periodic job on the existing serialized worker."""
        now=time.monotonic()
        if now < self._next_adaptive:
            return
        if not any(lights.has_mode(r,"adaptive") for r in self.light_settings.values()):
            self._adaptive_block=None
            return
        reason=None
        if self.globals["maintenance_mode"]:reason="maintenance mode"
        elif not self._ha_metadata_current():reason="HA metadata unavailable"
        elif not self.sensor_engine.ready:reason="HA state baseline unavailable"
        elif not self._home_profile or not {"day","night"} <= self._home_profile.keys():reason="global profiles unavailable"
        elif any(type(self._home_profile[m].get("color_temp_kelvin")) is not int for m in ("day","night")):reason="global CCT unset"
        elif self.solar_clock.factor() is None:reason="solar parameters unavailable"
        if reason:
            self._adaptive_status(reason)
            return
        try:
            self._jobs.put_nowait((None,None,"Lights","ADAPTIVE_CCT",[],None,self._home_profile))
            self._next_adaptive=now+self.globals.get("adaptive_interval_minutes",lights.DEFAULT_INTERVAL_MINUTES)*60
            self._adaptive_status(None)
        except queue.Full:
            self._adaptive_status("action queue full")

    def _adaptive_status(self,reason):
        if reason==self._adaptive_block:return
        self._adaptive_block=reason
        if reason:
            LOG.warning("Adaptive CCT paused: %s",reason)
            self.diagnostic("warning","adaptive_paused",reason=reason)
        else:
            LOG.info("Adaptive CCT scheduler resumed")
            self.diagnostic("success","adaptive_resumed")

    def _adaptive_step_matches(self,eid,desired,ha_state=None):
        step=self.globals.get("adaptive_cct_step_k",lights.DEFAULT_CCT_STEP_K)
        route=self.config.get("light_routes",{}).get(eid)
        if route:
            base=route["base_topic"]
            net=self._networks.get(base,{})
            members=[m["friendly_name"] for m in route["members"]] if route.get("kind")=="group" else [route["friendly_name"]]
            return bool(members) and all(
                self._light_availability.get((base,name))=="online"
                and (base,name,"color_temp") in self._fresh_fields
                and lights.cct_within_step(net.get("states",{}).get(name,{}),desired,step,zigbee=True)
                for name in members)
        state=ha_state if ha_state is not None else self.sensor_engine.states.get(eid,{})
        return self._ha_metadata_current() and lights.cct_within_step(state,desired,step)

    def _adapt_home_profile(self,snapshot,transition_rid=None,*,adaptive_only=False):
        """Shared verified dispatcher; light profiles come from Lights, not keys."""
        with self._mutex:
            if adaptive_only and not self._ha_metadata_current():return
            factor=self.solar_clock.factor() if self._ha_metadata_current() else None
            selected=deepcopy(self.light_settings)
        def adaptation():
            settings=self.light_settings
            conflicts=lights.overlaps(settings,self.config.get("light_routes",{}))
            policies={}
            if not adaptive_only and self._ha_metadata_current():
                # Existing media adaptation is outside the Lights domain.
                policies,media_conflicts=profiles.adaptation_plan(self.config,
                    self.sensor_engine.dynamic_owner,mode=snapshot["mode"],domains={"media_player"})
                conflicts.update(media_conflicts)
                # Presence-owned mode-specific actions are independent of global
                # adaptation. Explicit Lights Day/Night takes precedence.
                for eid,data in self.sensor_engine.mode_parameters(snapshot["mode"]).items():
                    if not lights.has_mode(settings.get(eid,{}),"day_night") and eid not in conflicts:
                        policies[eid]=data
            for eid,row in settings.items():
                phase="adaptive" if adaptive_only else "day_night"
                if not lights.has_mode(row,phase) or eid in conflicts:
                    continue
                target=self._lighting_catalog().get(eid,{})
                try:lights.validate_target(eid,row,target)
                except CatalogError:
                    continue
                data=lights.parameters(row,target,snapshot,factor,phase=phase,step=self.globals.get("adaptive_cct_step_k",lights.DEFAULT_CCT_STEP_K))
                if data:policies[eid]=data
            return policies,sorted(conflicts if not adaptive_only else conflicts & settings.keys())
        def eligible(eid):
            return ((self._ha_metadata_current() or (not adaptive_only and eid in self._lighting_catalog())) and self._home_profile is snapshot and (adaptive_only or self.globals.get("auto_day_night"))
                    and not self.globals["maintenance_mode"]
                    and (not adaptive_only or (self._ha_current() and self.sensor_engine.ready))
                    and (not adaptive_only or self.solar_clock.factor() is not None)
                    and self.light_settings.get(eid)==selected.get(eid)
                    and adaptation()[0].get(eid)==policies.get(eid)
                    and eid in policies and not self.event_log.active_target(eid,exclude=rid))
        def resolve(eid,target):
            row=self.light_settings.get(eid,{})
            phase="adaptive" if adaptive_only else "day_night"
            if lights.has_mode(row,phase):
                lights.validate_target(eid,row,target)
                data=lights.parameters(row,target,snapshot,factor,phase=phase,step=self.globals.get("adaptive_cct_step_k",lights.DEFAULT_CCT_STEP_K))
                if not data:raise ActionError("Lighting policy parameters unavailable")
                return data
            data=profiles.resolve(policies[eid],target,snapshot,eid.split(".")[0])
            if row and eid.startswith("light."):
                data=lights.without_managed(data,row,target)
                if not set(data)-{"transition"}:raise ActionError("No unmanaged Day/Night parameters")
            return data
        with self._mutex:
            if (self._home_profile is not snapshot or (not adaptive_only and not self.globals.get("auto_day_night"))
                    or self.globals["maintenance_mode"] or (adaptive_only and not self.sensor_engine.ready)):
                if transition_rid is not None:
                    self.event_log.finish(transition_rid,"Режим, профиль или настройки изменились до выполнения")
                return
            mode_off_count=0 if adaptive_only or not self._ha_metadata_current() else self.sensor_engine.mode_transition(snapshot)
            policies,conflicts=adaptation()
            candidates=list(policies)
            LOG.info("%s: %d eligible assignments, %d conflicts",
                     "Adaptive CCT" if adaptive_only else "Day/Night profile "+snapshot["mode"],len(candidates),len(conflicts))
            if transition_rid is not None:
                self.event_log.finish(transition_rid,f"Целей: {len(candidates)} · конфликтов: {len(conflicts)}"
                                      + (f" · OFF по режиму: {mode_off_count}" if mode_off_count else "")
                                      if candidates or conflicts or mode_off_count else "Нет назначений День/Ночь")
            candidates.sort(key=lambda eid:(self.config.get("light_routes",{}).get(eid,{}).get("kind")!="group",eid))
        handled=set()
        for eid in candidates+conflicts:
            # Periodic jobs skip OFF targets quietly; do not flood the journal.
            if adaptive_only:
                with self._mutex:
                    state=(self.observed_target_state(eid,verify_route=True)
                           if eid in self.config.get("light_routes",{}) else self.sensor_engine.state(eid))
                    if state!="on":continue
                    # Routine sub-threshold corrections are not action events.
                    desired=policies.get(eid,{}).get("color_temp_kelvin")
                    if desired is not None and self._adaptive_step_matches(eid,desired):
                        continue
            def record():
                return self.event_log.press("global","Lights" if adaptive_only else "Режим дома",
                    "Adaptive CCT" if adaptive_only else "Профиль: "+({"day":"День","night":"Ночь"}[snapshot["mode"]]),[eid])
            rid=None if adaptive_only else record()
            try:
                if eid in conflicts:raise ActionError("Overlapping Lights targets or conflicting media assignments")
                with self._mutex:
                    if not eligible(eid):raise ActionError("Profile, assignment or pending command changed")
                    route=deepcopy(self.config.get("light_routes",{}).get(eid))
                    target=self._lighting_catalog().get(eid,{})
                    data=resolve(eid,target)
                    if eid.startswith("light.") and route:
                        base,name=route["base_topic"],route["friendly_name"]
                        ident=(base,name)
                        net=self._networks.get(base,{})
                        if ident in self._light_shadows or self.observed_target_state(eid,verify_route=True)!="on":
                            raise ActionError("Light off, unavailable or unconfirmed")
                        group=route.get("kind")=="group"
                        members={(base,m["friendly_name"]) for m in route["members"]} if group else {ident}
                        if members & handled:raise ActionError("Already covered by profile command")
                        if group and not profiles.group_already_on(route,net,self._light_availability,self._fresh_fields,self._light_shadows):
                            raise ActionError("Not all group members confirmed ON")
                        plans,skipped=plan_batch([{"service":"light.turn_on","target":{"entity_id":[eid]},"data":data}],
                            self.config["light_routes"],self._networks,self._light_availability,
                            self._fresh_fields,self._light_shadows,self._light_observed_at,time.monotonic())
                        if not plans:raise ActionError(skipped[0]["reason"] if skipped else "No verified route")
                        plan=plans[0]
                        # Do not send a separate ON command during adaptation.
                        zero=data.get("brightness_pct")==0
                        payload=({"state":"OFF",**{k:v for k,v in plan["payload"].items() if k=="transition"}} if zero
                                 else {k:v for k,v in plan["payload"].items() if k!="state"})
                        expected=profile_feedback.z2m_expected(payload)
                        if eid in self.light_settings and not zero and expected:
                            reports=[net.get("states",{}).get(member,{}) for _,member in members]
                            if (self._adaptive_step_matches(eid,data["color_temp_kelvin"]) if adaptive_only else
                                    reports and all(profile_feedback.match_z2m(expected,report) is not None for report in reports)):
                                if rid is not None:self.event_log.skip(rid,eid,"Parameters already match")
                                continue
                        if rid is None:rid=record()
                        self.sensor_engine.expect_profile(eid,data)
                        if not payload or not self._publish(plan["topic"],payload,retain=False):
                            self.sensor_engine.profile_changes.pop(eid,None)
                            raise ActionError("MQTT profile command rejected")
                        handled.update(members)
                        self.event_log.sent(rid,eid,("z2m",*ident),"on","off" if zero else "on",accepted_only=not zero,parameters=data,
                                            expected_parameters=profile_feedback.z2m_expected(payload) if not zero else None)
                        continue

                if eid.startswith("light."):
                    # Positive registry verification; unknown HA groups are
                    # not adapted because their ON may mean only one member ON.
                    entities=self.registry.fetch_entities()
                    if eid not in LAB_LIGHTS and eid not in authorized_ha_light_ids(entities,{eid}):
                        raise ActionError("HA-native route not verified")
                    state=self._ha_client.read_domain_state(eid)
                    attrs=state.get("attributes",{})
                    if state.get("state")!="on" or attrs.get("entity_id") or any(e.get("entity_id")==eid and e.get("platform")=="group" for e in entities):
                        raise ActionError("Light off/unavailable or HA group membership not verified")
                    # Check fresh HA capability, not only cached UI metadata.
                    from .ingress_catalog import target_catalog
                    with self._mutex:
                        regs=self._target_registries
                    if regs is None:raise ActionError("HA catalog unavailable")
                    live=target_catalog(regs,[state],self.config).get(eid,{})
                    data=resolve(eid,live)
                    if "profile" not in policies[eid]:
                        from .ingress import validate_assignment
                        validate_assignment({"entity_id":eid,"operation":"on","data":data},{eid:live})
                    with self._mutex:
                        shadow=self._ha_shadows.get(eid)
                        if (not eligible(eid) or eid in self.config.get("light_routes",{})
                                or (adaptive_only and self.sensor_engine.state(eid)!="on")
                                or (not adaptive_only and not lights.has_mode(self.light_settings.get(eid,{}),"day_night") and eid in self.sensor_engine.mode_parameters(snapshot["mode"]) and not self.sensor_engine.live_owned(eid,state))
                                or (shadow and time.monotonic()-shadow["at"]<=HA_SHADOW_SECONDS)):
                            raise ActionError("Light route or profile changed")
                        expected=profile_feedback.ha_expected(data)
                        if eid in self.light_settings and data.get("brightness_pct")!=0 and expected and (
                                self._adaptive_step_matches(eid,data["color_temp_kelvin"],state) if adaptive_only else
                                profile_feedback.match_ha(expected,state) is not None):
                            if rid is not None:self.event_log.skip(rid,eid,"Parameters already match")
                            continue
                        if rid is None:rid=record()
                        self.sensor_engine.expect_profile(eid,data)
                    zero=data.get("brightness_pct")==0
                    at=_iso_now()
                    self._ha_client.execute({"service":"light.turn_off" if zero else "light.turn_on","target":{"entity_id":[eid]},"data":{k:v for k,v in data.items() if k=="transition"} if zero else data})
                    self.event_log.sent(rid,eid,("ha",eid),"on","off" if zero else "on",sent_at=at,accepted_only=not zero,parameters=data,
                                        expected_parameters=profile_feedback.ha_expected(data) if not zero else None)
                    self._confirm_ha_from_cache(eid)
                else:
                    entities=self.registry.fetch_entities()
                    matches=[e for e in entities if e.get("entity_id")==eid]
                    if len(matches)!=1 or matches[0].get("disabled_by") is not None:
                        raise ActionError("Media player registry unverified")
                    state=self._ha_client.read_domain_state(eid)
                    op,data,desired=media_rules.plan("volume",data,state)
                    with self._mutex:
                        if not eligible(eid):raise ActionError("Media profile changed")
                    at=_iso_now()
                    self._ha_client.execute_media(eid,op,data)
                    self.event_log.sent_ha_domain(rid,eid,state,desired,at,operation=op)
                    self._confirm_ha_from_cache(eid)
            except Exception as exc:
                with self._mutex:self.sensor_engine.profile_changes.pop(eid,None)
                if rid is None:rid=record()
                self.event_log.skip(rid,eid,str(exc))
            finally:
                if rid is not None:self.event_log.finish(rid)

    def _confirm_ha_from_cache(self,eid):
        if self._ha_transport is None:return
        try:
            self._ha_client._fresh()
            state=self._ha_transport.state(eid)
        except HAUnavailable:return
        if state:
            self.event_log.ha_observations([state])
            if not self.event_log.active_target(eid):self._ha_shadows.pop(eid,None)

    def _ha_domain_commands(self, commands, base, coordinator, name, action, all_commands, rid):
        """Shared serialized HA dispatch for cover, climate and media players."""
        from collections import Counter
        sent, skipped = [], []
        try:
            entities = self.registry.fetch_entities()
            counts = Counter(e.get("entity_id") for e in entities)
            approved = {e["entity_id"] for e in entities if e.get("disabled_by") is None
                        and counts[e.get("entity_id")]==1}
        except Exception:
            approved = set()
        for call in commands:
            for eid in call["target"]["entity_id"]:
                try:
                    if eid not in approved:
                        raise ActionError("Target not verified in HA registry")
                    is_cover = eid.startswith("cover.")
                    rules = cover_rules if is_cover else media_rules if eid.startswith("media_player.") else climate_rules
                    operation = next(op for op,service in rules.SERVICES.items()
                                     if service==call["service"])
                    if is_cover:
                        with self._mutex:
                            guard_ids = cover_rules.guard_ids(self.config,eid)
                        state = self._ha_client.read_cover_or_window(eid)
                        guards = {}
                        if operation!="stop":
                            for sensor in guard_ids:
                                if sensor not in approved:
                                    raise ActionError("Window guard missing: "+sensor)
                                guards[sensor] = self._ha_client.read_cover_or_window(sensor)
                        op,data,desired = rules.plan(operation,call.get("data",{}),state,guards)
                    elif rules is media_rules:
                        state = self._ha_client.read_domain_state(eid)
                        op,data,desired = rules.plan(operation,call.get("data",{}),state)
                    else:
                        unit = self.registry.fetch_temperature_unit() if operation=="temperature" else None
                        state = self._ha_client.read_domain_state(eid)
                        op,data,desired = rules.plan(operation,call.get("data",{}),state,unit)
                    with self._mutex:
                        if base is None and action=="SCHEDULE":
                            if (not self.schedule_engine.allowed(coordinator,eid)
                                or self.event_log.active_target(eid,exclude=rid)
                                or (is_cover and cover_rules.guard_ids(self.config,eid)!=guard_ids)):
                                raise ActionError("Schedule, target or guard changed")
                        else:
                            sw = next((x for room in self.config["rooms"] for x in room["switches"]
                                       if x["logical_name"]==name and x["base_topic"]==base
                                       and x["coordinator_ieee"]==coordinator),None)
                            net=self._networks.get(base,{})
                            device=next((d for d in decode_bridge_devices(net["devices"])
                                         if d.get("friendly_name")==name),None)
                            if (not sw or not device or not sw.get("enabled",False)
                                    or maintained_switch(sw,self.globals)
                                    or light_commands(sw,action)!=all_commands
                                    or not verified_adopted_switch(sw,device,coordinator,base)
                                    or not self._input_mode_allowed(sw,action,net,device,False)
                                    or (is_cover and cover_rules.guard_ids(self.config,eid)!=guard_ids)):
                                raise ActionError("Input, binding or guard changed")
                    dispatched_at=_iso_now()
                    if is_cover:
                        self._ha_client.execute_cover(eid,op,data)
                    elif rules is media_rules:
                        self._ha_client.execute_media(eid,op,data)
                    else:
                        self._ha_client.execute_climate(eid,op,data)
                    self.event_log.sent_ha_domain(rid,eid,state,desired,dispatched_at,operation=op)
                    self._confirm_ha_from_cache(eid)
                    sent.append(eid)
                except Exception as exc:
                    skipped.append({"light":eid,"reason":str(exc)[:160]})
        return sent, skipped

    def _run_actions(self):
        """Dispatch verified Z2M lights via MQTT and HA-native lights via REST."""
        while not self._stop.is_set():
            if self._operations.tick():
                self._publish_card()
            try:
                job = self._jobs.get(timeout=1)
                base, coordinator, name, action, commands = job[:5]
                rid = job[5] if len(job)>5 else None
            except queue.Empty:
                try:
                    with self._mutex:
                        if self._ha_metadata_current():self.sensor_engine.tick()
                        self.relay_timers.tick()
                        self.schedule_engine.tick()
                        self._tick_adaptive()
                except Exception:
                    LOG.exception("Sensor timer tick failed")
                    with self._mutex:self.sensor_engine.disconnect()
                continue
            targets = [eid for cmd in commands for eid in cmd["target"]["entity_id"]]
            sensor_job = base is None and action in ("SENSOR_ON","SENSOR_OFF")
            schedule_job = base is None and action=="SCHEDULE"
            key_token=job[6] if base is not None and len(job)>6 else None
            try:
                if self._ha_transport is not None:self._ha_client.begin()
                if base is None and action=="RELAY_OFF":
                    with self._mutex:sent_relay=self.relay_timers.dispatch(job[6],rid)
                    self._publish_action(state="sent" if sent_relay else "skipped",switch=name,action=action,target=job[6][0][0])
                    continue
                if base is None and action=="SET_AUTO_DAY_NIGHT":
                    try:
                        self.set_auto_day_night(job[6])
                    except Exception:
                        LOG.exception("Failed to save Day/Night setting")
                        self._publish_auto_day_night()
                    continue
                if base is None and action in ("AUTO_PROFILE","ADAPTIVE_CCT"):
                    self._adapt_home_profile(job[6],rid,adaptive_only=action=="ADAPTIVE_CCT")
                    continue
                all_commands = commands
                with self._mutex:
                    catalog=self._lighting_catalog()
                    commands,profile_skipped,unresolved_toggles=profiles.resolve_commands(commands,catalog,self._home_profile)
                policy_lights=set()
                if self.light_settings and not (base is None and action=="TEST"):
                    with self._mutex:
                        merged=[]
                        conflicts=lights.overlaps(self.light_settings,self.config.get("light_routes",{}))
                        factor=self.solar_clock.factor() if self._ha_metadata_current() else None
                        profile_refs={eid:c["data"]["profile"] for c in all_commands if c.get("data",{}).get("profile") in ("current","day","night")
                                      for eid in c["target"]["entity_id"]}
                        for call in commands:
                            if call["service"] not in ("light.turn_on","light.toggle"):
                                merged.append(call);continue
                            for eid in call["target"]["entity_id"]:
                                data=call.get("data",{})
                                row=self.light_settings.get(eid)
                                target=catalog.get(eid,{})
                                # Never introduce an ambiguous group/member policy.
                                if row and eid not in conflicts and target:
                                    try:
                                        lights.validate_target(eid,row,target)
                                        params=lights.parameters(row,target,self._home_profile,factor,step=self.globals.get("adaptive_cct_step_k",lights.DEFAULT_CCT_STEP_K))
                                        ref=profile_refs.get(eid)
                                        explicit=lights.without_managed(data,row,target) if ref=="current" else data
                                        # Named global profiles still select their own brightness.
                                        # Adaptive CCT owns inherited color, never explicit custom data.
                                        if ref in ("day","night"):
                                            if data.get("brightness_pct")==0:
                                                params={k:v for k,v in params.items() if k in ("brightness_pct","transition")}
                                            elif lights.has_mode(row,"adaptive"):
                                                adaptive=lights.parameters(row,target,self._home_profile,factor,phase="adaptive",step=self.globals.get("adaptive_cct_step_k",lights.DEFAULT_CCT_STEP_K))
                                                if "color_temp_kelvin" in adaptive:
                                                    params.update(adaptive)
                                                    explicit={k:v for k,v in data.items() if k not in ("color_temp_kelvin","rgb_color","xy_color","hs_color")}
                                        combined=lights.with_defaults(explicit,params)
                                        if combined!=data:
                                            data=combined;policy_lights.add(eid)
                                    except CatalogError:
                                        pass
                                merged.append({**call,"target":{"entity_id":[eid]},"data":data})
                        commands=merged
                profile_lights={eid for c in all_commands if c["service"].startswith("light.")
                                and "profile" in c.get("data",{}) for eid in c["target"]["entity_id"]}
                profile_lights.update(policy_lights)
                if sensor_job and action=="SENSOR_ON":
                    profile_lights.update(a["entity_id"] for a in coordinator["row"]["assignments"]
                        if a["entity_id"].startswith("light.") and sensor_rules.conditional(a)
                        and profile_feedback.ha_expected(sensor_rules.mode_data(a,coordinator.get("mode"))))
                profile_parameters={eid:dict(c.get("data",{})) for c in commands
                                    for eid in c["target"]["entity_id"] if eid in profile_lights}
                zero_profile_lights={eid for c in commands if c["service"].startswith("light.")
                    and c.get("data",{}).get("brightness_pct")==0 for eid in c["target"]["entity_id"] if eid in profile_lights}
                is_test = base is None and action == "TEST"
                switch_commands = [c for c in commands if c["service"].startswith("switch.")]
                domain_commands = [c for c in commands if c["service"].startswith(("cover.","climate.","media_player."))]
                commands = [c for c in commands if c["service"].startswith("light.")]
                # A missing route is NOT permission for HA fallback.
                # HA registry platform must positively identify a native light.
                with self._mutex:
                    routes = dict(self.config.get("light_routes", {}))
                candidates = {eid for eid in targets if eid.startswith("light.")} - set(routes) - LAB_LIGHTS
                ha_approved = self._ha_native_targets(candidates)
                # Read HA states outside the MQTT lock, before ANY Z2M publish.
                z2m_commands, lab_commands = partition_commands(
                    commands, routes, ha_approved)
                mixed_toggle = bool(
                    z2m_commands and lab_commands
                    and any(cmd["service"] == "light.toggle" for cmd in z2m_commands)
                    and any(cmd["service"] == "light.toggle" for cmd in lab_commands))
                original_z2m, original_lab = z2m_commands, lab_commands
                lab_state_cache = {}
                def read_lab_once(entity):
                    if entity not in lab_state_cache:
                        try:
                            lab_state_cache[entity] = (
                                True, (self._ha_client.read_lab_state(entity)
                                       if entity in LAB_LIGHTS else
                                       self._ha_client.read_light_state(entity)))
                        except Exception as exc:
                            lab_state_cache[entity] = (False, exc)
                    ok, result = lab_state_cache[entity]
                    if not ok:
                        raise result
                    return result
                lab_preview = []
                if mixed_toggle:
                    lab_preview, _ = plan_lab(
                        [c for c in lab_commands if c["service"] == "light.toggle"],
                        read_lab_once, self._ha_shadows,
                        time.monotonic(), allowed_lights=ha_approved)

                group_live=[]
                if sensor_job and action=="SENSOR_OFF" and any(routes.get(eid,{}).get("kind")=="group" for eid in targets):
                    try:group_live=self.registry.fetch_states()
                    except Exception:pass
                with self._mutex:
                    if sensor_job:
                        if not self._ha_metadata_current() or not any(self.sensor_engine.allowed(name,action,coordinator,eid,rid) for eid in targets):
                            self.event_log.finish(rid,"Sensor state, ownership or binding changed",targets)
                            self._publish_action(state="skipped",switch=name,action=action,target="",error="Sensor state, ownership or binding changed")
                            continue
                    elif schedule_job:
                        if not self.schedule_engine.allowed(coordinator):
                            self.event_log.finish(rid,"Расписание изменилось или время пропущено",targets)
                            self._publish_action(state="skipped",switch=name,action=action,target="",error="Schedule expired or changed")
                            continue
                    elif is_test:
                        if (len(targets) != 1 or not self._test_light_allowed(targets[0])
                                or self.event_log.active_target(targets[0], exclude=rid)):
                            raise ActionError("Test target unavailable or command pending")
                    else:
                        sw = next((x for room in self.config["rooms"]
                                   for x in room["switches"]
                                   if (x["logical_name"] == name and
                                       x["base_topic"] == base and
                                       x["coordinator_ieee"] == coordinator)), None)
                        if (sw is None or not sw.get("enabled", False) or
                                maintained_switch(sw, self.globals)):
                            raise ActionError("Disabled switch or Maintenance active")
                        if light_commands(sw, action) != all_commands:
                            raise ActionError("Binding changed while command was queued")
                        net = self._networks.get(base, {})
                        raw = net.get("devices")
                        if not isinstance(raw, bytes):
                            raise ActionError("Zigbee2MQTT input inventory unavailable")
                        device = next((d for d in decode_bridge_devices(raw)
                                       if d.get("friendly_name") == name), None)
                        if (device is None or not verified_adopted_switch(
                                sw, device, coordinator, base) or not self._input_mode_allowed(
                                sw, action, net, device, False)):
                            raise ActionError("Aqara key not verified in decoupled operating mode")
                    # Repartition after a possible Scan; no guessed light routes.
                    z2m_commands, lab_commands = partition_commands(
                        commands, self.config.get("light_routes", {}),
                        ha_approved)
                    if (any(cmd["service"] == "light.toggle" for cmd in commands)
                            and (z2m_commands != original_z2m
                                 or lab_commands != original_lab)):
                        raise ActionError("Light routes changed during toggle; retry")
                    toggle_override = None
                    if mixed_toggle:
                        z2m_preview, _ = plan_batch(
                            [c for c in z2m_commands if c["service"] == "light.toggle"],
                            self.config.get("light_routes", {}),
                            self._networks, self._light_availability,
                            self._fresh_fields, self._light_shadows,
                            self._light_observed_at, time.monotonic())
                        # Only eligible, state-known targets influence the decision.
                        if z2m_preview or lab_preview:
                            toggle_override = (
                                "ON" if (
                                    any(p["state"] == "ON" for p in z2m_preview)
                                    or any(p["service"] == "light.turn_on"
                                           for p in lab_preview)
                                ) else "OFF")
                    if is_test:
                        test_route = self.config.get("light_routes", {}).get(targets[0])
                        if test_route and (test_route["base_topic"],test_route["friendly_name"]) in self._light_shadows:
                            raise ActionError("Previous Zigbee command not yet observed")
                    plans, skipped = plan_batch(
                        z2m_commands, self.config.get("light_routes", {}),
                        self._networks, self._light_availability,
                        self._fresh_fields, self._light_shadows,
                        self._light_observed_at, time.monotonic(),
                        toggle_state_override=toggle_override)
                    skipped.extend(profile_skipped)
                    sent = []
                    for plan in plans:
                        if schedule_job:
                            eid=plan["light"]
                            if (not self.schedule_engine.allowed(coordinator,eid)
                                or self.observed_target_state(eid,verify_route=True) not in ("on","off")
                                or self.event_log.active_target(eid,exclude=rid)):
                                skipped.append({"light":eid,"reason":"Schedule target unavailable or changed"})
                                continue
                        if sensor_job:
                            eid=plan["light"]
                            group=self.config.get("light_routes",{}).get(eid,{}).get("kind")=="group"
                            if (not self.sensor_engine.allowed(name,action,coordinator,eid,rid)
                                    or (group and action=="SENSOR_OFF" and not self.sensor_engine.live_group_owned(eid,group_live))
                                    or (not group and self.observed_target_state(eid,verify_route=True)!=("off" if action=="SENSOR_ON" else "on"))):
                                skipped.append({"light":eid,"reason":"Sensor state or observed Zigbee target changed"})
                                continue
                        if plan["state"]=="ON" and plan["light"] in unresolved_toggles:
                            skipped.append({"light":plan["light"],"reason":unresolved_toggles[plan["light"]]})
                            continue
                        if plan["state"]=="ON" and plan["light"] in zero_profile_lights:
                            plan={**plan,"state":"OFF","payload":{"state":"OFF",**{k:v for k,v in plan["payload"].items() if k=="transition"}}}
                        if schedule_job and coordinator.get("recovery") and self.schedule_engine.already_zigbee(plan["light"],plan["state"].lower()):
                            skipped.append({"light":plan["light"],"reason":"Уже в требуемом состоянии"})
                            continue
                        if schedule_job:self.sensor_engine.manual_control([plan["light"]])
                        key_arm=self._ha_metadata_current() and self.sensor_engine.key_can_start(key_token,plan["light"])
                        if self._publish(plan["topic"], plan["payload"],
                                         retain=False):
                            ident = plan["ident"]
                            route=self.config.get("light_routes",{}).get(plan["light"],{})
                            net=self._networks.get(ident[0],{})
                            previous = (group_observed_state(route,net,self._fresh_fields)
                                        if route.get("kind")=="group" else net.get("states",{}).get(ident[1],{}).get("state"))
                            self.event_log.sent(rid,plan["light"],("z2m",*ident),previous,plan["state"],
                                accepted_only=plan["light"] in profile_lights and plan["state"]=="ON",
                                parameters=profile_parameters.get(plan["light"]) if plan["state"]=="ON" or plan["light"] in zero_profile_lights else None,
                                expected_parameters=profile_feedback.z2m_expected(plan["payload"]) if plan["light"] in profile_lights and plan["state"]=="ON" else None)
                            self._light_shadows[ident] = {
                                "value": plan["state"], "at": time.monotonic()}
                            if sensor_job:self.sensor_engine.dispatched(name,action,coordinator,plan["light"],plan["state"].lower())
                            elif key_arm:
                                self.sensor_engine.key_dispatched(key_token,plan["light"],plan["state"].lower(),str(previous).lower())
                            sent.append(plan["light"])
                        else:
                            skipped.append({"light":plan["light"],
                                            "reason":"MQTT publish rejected"})
                # HA-native entities and six LAB lamps use shared HA WebSocket only.
                # Do not hold the MQTT lock during network requests.
                if lab_commands:
                    lab_plans, lab_skipped = plan_lab(
                        lab_commands,
                        read_lab_once, {} if is_test else self._ha_shadows, time.monotonic(),
                        toggle_state_override=toggle_override,
                        allowed_lights=ha_approved)
                    skipped.extend(lab_skipped)
                    for call in profiles.apply_zero_to_ha_plans(lab_plans,zero_profile_lights):
                        ids = call["target"]["entity_id"]
                        if call["service"]=="light.turn_on":
                            for eid in ids:
                                if eid in unresolved_toggles:
                                    skipped.append({"light":eid,"reason":unresolved_toggles[eid]})
                            ids=[eid for eid in ids if eid not in unresolved_toggles]
                            if not ids:continue
                            call={**call,"target":{"entity_id":ids}}
                        live_off={}
                        if sensor_job and action=="SENSOR_OFF":
                            for eid in ids:
                                try:live_off[eid]=self._ha_client.read_domain_state(eid)
                                except Exception:pass
                        with self._mutex:
                            if sensor_job:
                                valid_ids=[eid for eid in ids if self.sensor_engine.allowed(name,action,coordinator,eid,rid)
                                    and eid not in self.config.get("light_routes",{})
                                    and (action!="SENSOR_OFF" or self.sensor_engine.live_owned(eid,live_off.get(eid)))
                                    and lab_state_cache.get(eid,(False,None))==(True,"off" if action=="SENSOR_ON" else "on")]
                                skipped.extend({"light":eid,"reason":"Sensor state or target changed"} for eid in ids if eid not in valid_ids)
                                ids=valid_ids
                                if not ids:continue
                                call={**call,"target":{"entity_id":ids}}
                                authorized=True
                            elif schedule_job:
                                valid_ids=[eid for eid in ids if self.schedule_engine.allowed(coordinator,eid)
                                    and eid not in self.config.get("light_routes",{})
                                    and lab_state_cache.get(eid,(False,None))[0]
                                    and lab_state_cache[eid][1] in ("on","off")
                                    and not self.event_log.active_target(eid,exclude=rid)]
                                skipped.extend({"light":eid,"reason":"Schedule target unavailable or changed"} for eid in ids if eid not in valid_ids)
                                if coordinator.get("recovery"):
                                    desired="on" if call["service"]=="light.turn_on" else "off"
                                    same=[eid for eid in valid_ids if lab_state_cache[eid][1]==desired]
                                    skipped.extend({"light":eid,"reason":"Уже в требуемом состоянии"} for eid in same)
                                    valid_ids=[eid for eid in valid_ids if eid not in same]
                                ids=valid_ids
                                if not ids:continue
                                call={**call,"target":{"entity_id":ids}}
                                self.sensor_engine.manual_control(ids)
                                authorized=True
                            elif is_test:
                                authorized = (len(ids) == 1 and self._test_light_allowed(ids[0])
                                              and ids[0] not in self.config.get("light_routes", {})
                                              and not self.event_log.active_target(ids[0], exclude=rid))
                            else:
                                current_sw = next(
                                    (x for room in self.config["rooms"]
                                     for x in room["switches"]
                                     if x["logical_name"] == name and
                                     x["base_topic"] == base and
                                     x["coordinator_ieee"] == coordinator), None)
                                net = self._networks.get(base, {})
                                device = None
                                if isinstance(net.get("devices"), bytes):
                                    device = next(
                                        (d for d in decode_bridge_devices(net["devices"])
                                         if d.get("friendly_name") == name), None)
                                authorized = (
                                    current_sw is not None and device is not None
                                    and current_sw.get("enabled", False)
                                    and light_commands(current_sw, action) == all_commands
                                    and not maintained_switch(current_sw, self.globals)
                                    and verified_adopted_switch(
                                        current_sw, device, coordinator, base)
                                    and self._input_mode_allowed(
                                        current_sw, action, net, device, False))
                        if not authorized:
                            skipped.extend({"light":eid,
                                            "reason":"Test target changed or unavailable" if is_test else "Aqara key or Maintenance changed"}
                                           for eid in ids)
                            continue
                        with self._mutex:
                            key_arms={eid for eid in ids if self._ha_metadata_current() and self.sensor_engine.key_can_start(key_token,eid)}
                        dispatched_at = _iso_now()
                        try:
                            self._ha_client.execute(call)
                        except Exception as exc:
                            LOG.warning("Actions HA-native light call failed: %s", exc)
                            skipped.extend({"light":eid,
                                            "reason":"HA command outcome unknown; not retried" if isinstance(exc,HAOutcomeUnknown) else "HA light service call failed"}
                                           for eid in ids)
                            continue
                        value = "on" if call["service"] == "light.turn_on" else "off"
                        with self._mutex:
                            for eid in ids:
                                self.event_log.sent(rid,eid,("ha",eid),lab_state_cache.get(eid,(False,None))[1] if lab_state_cache.get(eid,(False,None))[0] else None,value, sent_at=dispatched_at,
                                    accepted_only=eid in profile_lights and value=="on",
                                    parameters=(call.get("data",{}) if value=="on" else profile_parameters.get(eid)) if eid in profile_lights and (value=="on" or eid in zero_profile_lights) else None,
                                    expected_parameters=profile_feedback.ha_expected(call.get("data",{})) if eid in profile_lights and value=="on" else None)
                                self._ha_shadows[eid] = {
                                    "state":value, "at": time.monotonic()}
                                if sensor_job:self.sensor_engine.dispatched(name,action,coordinator,eid,value)
                                elif eid in key_arms:self.sensor_engine.key_dispatched(key_token,eid,value,lab_state_cache.get(eid,(False,None))[1])
                        for eid in ids:self._confirm_ha_from_cache(eid)
                        sent.extend(ids)
                if switch_commands:
                    from .ingress_catalog import safe_switch_targets
                    try:
                        approved = safe_switch_targets(self.registry.fetch(), self.config)
                    except Exception:
                        approved = set()
                    pending_switches = []
                    for call in switch_commands:
                        for eid in call["target"]["entity_id"]:
                            try:
                                if eid not in approved:
                                    raise ActionError("Switch not verified or is an Aqara input relay")
                                state = self._ha_client.read_switch_state(eid)
                                if state not in ("on", "off"):
                                    raise ActionError("Switch unavailable")
                                pending_switches.append((eid, call["service"], state))
                            except Exception as exc:
                                skipped.append({"light":eid,"reason":str(exc)[:120]})
                    switch_toggle = "on" if any(c == "switch.toggle" and st == "off"
                                                 for _, c, st in pending_switches) else "off"
                    for eid, service, state in pending_switches:
                        try:
                            live_off=self._ha_client.read_domain_state(eid) if sensor_job and action=="SENSOR_OFF" else None
                            with self._mutex:
                                if sensor_job:
                                    if (not self.sensor_engine.allowed(name,action,coordinator,eid,rid)
                                            or state!=("off" if action=="SENSOR_ON" else "on")
                                            or (action=="SENSOR_OFF" and not self.sensor_engine.live_owned(eid,live_off))):
                                        raise ActionError("Sensor state or ownership changed")
                                elif schedule_job:
                                    if not self.schedule_engine.allowed(coordinator,eid) or self.event_log.active_target(eid,exclude=rid):
                                        raise ActionError("Schedule target unavailable or changed")
                                else:
                                    sw = next((x for room in self.config["rooms"] for x in room["switches"]
                                               if x["logical_name"] == name and x["base_topic"] == base
                                               and x["coordinator_ieee"] == coordinator), None)
                                    net = self._networks.get(base, {})
                                    device = next((d for d in decode_bridge_devices(net["devices"])
                                                   if d.get("friendly_name") == name), None)
                                    if (not sw or not device or not sw.get("enabled", False)
                                        or maintained_switch(sw, self.globals)
                                        or light_commands(sw, action) != all_commands
                                        or not verified_adopted_switch(sw, device, coordinator, base)
                                        or not self._input_mode_allowed(sw, action, net, device, False)):
                                        raise ActionError("Input or binding changed")
                            with self._mutex:key_arm=self._ha_metadata_current() and self.sensor_engine.key_can_start(key_token,eid)
                            desired = switch_toggle if service == "switch.toggle" else service.rsplit("_", 1)[-1]
                            if schedule_job and coordinator.get("recovery") and state==desired:
                                skipped.append({"light":eid,"reason":"Уже в требуемом состоянии"})
                                continue
                            if schedule_job:
                                with self._mutex:self.sensor_engine.manual_control([eid])
                            dispatched_at = _iso_now()
                            self._ha_client.execute_switch(eid, desired)
                            self.event_log.sent(rid,eid,("ha",eid),state,desired,sent_at=dispatched_at)
                            if sensor_job:
                                with self._mutex:self.sensor_engine.dispatched(name,action,coordinator,eid,desired)
                            elif key_arm:
                                with self._mutex:self.sensor_engine.key_dispatched(key_token,eid,desired,state)
                            self._confirm_ha_from_cache(eid)
                            sent.append(eid)
                        except Exception as exc:
                            skipped.append({"light":eid,"reason":str(exc)[:120]})
                if domain_commands:
                    domain_sent, domain_skipped = self._ha_domain_commands(
                        domain_commands,base,coordinator,name,action,all_commands,rid)
                    sent.extend(domain_sent)
                    skipped.extend(domain_skipped)
                for item in skipped:
                    self.event_log.skip(rid,item["light"],item["reason"])
                self.event_log.finish(rid)
                if skipped:
                    LOG.warning("Actions %s %s skipped: %s", name, action, skipped)
                note = "; ".join(x["light"]+": "+x["reason"] for x in skipped)
                status = ("partial" if sent and skipped else
                          "sent" if sent else "skipped")
                self._publish_action(state=status, switch=name, action=action,
                                     target=", ".join(sent),
                                     error=note[:300] if note else None)
                LOG.info("Actions %s/%s delivered=%d skipped=%d "
                         "(Z2M physical + authorized HA lights)",
                         name, action, len(sent), len(skipped))
            except Exception as exc:
                self.event_log.finish(rid,str(exc),targets)
                LOG.exception("Actions MQTT light action failed")
                self._publish_action(state="error", switch=name, action=action,
                                     target=", ".join(targets), error=str(exc)[:300])
            finally:
                try:
                    with self._mutex:
                        if sensor_job:self.sensor_engine.finished(action,targets)
                        if self._ha_metadata_current():self.sensor_engine.tick()
                        self.relay_timers.tick()
                        self.schedule_engine.tick()
                        self._tick_adaptive()
                except Exception:
                    LOG.exception("Sensor timer tick failed")
                    with self._mutex:self.sensor_engine.disconnect()
                finally:self._jobs.task_done()

    def request_scan(self, foreground=True) -> bool:
        if not self._scan_lock.acquire(blocking=False):
            return False
        threading.Thread(target=self._run_scan, args=(foreground,), daemon=True,
                         name="dh-actions-manual-scan").start()
        return True

    def _run_scan(self, foreground=True) -> None:
        start = time.monotonic()
        now = _iso_now()
        with self._mutex:
            snapshots = verified_snapshots(self._networks)
        self._scan = {"state": "updating", "started_at": now,
                      "finished_at": None, "duration_seconds": None, "error": None}
        self._publish(ROOT + "/scan_state", self._scan)
        error = None
        report = {}
        try:
            if not snapshots:
                raise CatalogError("No confirmed Zigbee2MQTT network snapshot available")
            merged, report = scan_once(snapshots, self.options, self.registry)
            _save_previous(self._previous_path, report)
            with self._mutex:
                routes_changed = self.config.get("light_routes",{}) != merged.get("light_routes",{})
                self.config = merged
                if self._apply_global_policy(global_policy(self.options.read())):
                    self._publish_auto_day_night()
                if routes_changed:
                    self._light_shadows.clear()
                    self._ha_shadows.clear()
                    self._light_observed_at.clear()
                    self._light_probe_at.clear()
                self._sync_light_topics()
                self._previous = report
            try:
                self.refresh_targets()
            except Exception:
                LOG.warning("HA target catalog refresh after scan failed")
                self._publish_details()
            self._publish(ROOT + "/scan_details", {"state": "ready", **report})
            error = None
        except Exception as exc:
            LOG.exception("Manual Actions scan failed")
            error = str(exc)
        finally:
            duration = round(time.monotonic() - start, 3)
            finished = _iso_now()
            self._scan = {"state": "error" if error else "idle", "started_at": now,
                          "finished_at": finished, "duration_seconds": duration,
                          "error": error}
            self._publish(ROOT + "/scan_state", self._scan)
            self._scan_lock.release()
            outcome = ("failed",) if error else ("ok", report.get("scanned", 0), len(report.get("problems", [])))
            if foreground or outcome != self._diagnostic_scan:
                self._diagnostic_scan = outcome
                if error:
                    self.diagnostic("warning", "scan_failed")
                else:
                    self.diagnostic("success", "scan_completed", count=outcome[1], problems=outcome[2])

    def request_operation(self, operation):
        if operation != "refresh":
            return False
        with self._operation_guard:
            if self.lifecycle and self.lifecycle.snapshot()["operation"] != "idle":
                return False
            if not self._operations.begin(operation):
                return False
            self._publish_card()
            threading.Thread(target=self._run_operation, args=(operation,), daemon=True).start()
            return True

    def _run_operation(self, operation):
        error = None
        self._refresh_state = self._operations.snapshot()["operations"]["refresh"]
        self._publish(ROOT + "/refresh_state", self._refresh_state)
        try:
            self.refresh_targets()
            with self._mutex:
                if not verified_snapshots(self._networks):
                    raise CatalogError("No verified Z2M inventory")
        except Exception:
            LOG.exception("Actions refresh failed")
            error = "Refresh failed"
        finally:
            with self._operation_guard:
                self._operations.finish(operation, error=error)
                self._refresh_state = self._operations.snapshot()["operations"]["refresh"]
                self._publish(ROOT + "/refresh_state", self._refresh_state)
                if not error:
                    self._last_refresh = self._refresh_state["finished_at"]
                    self._publish(ROOT + "/last_refresh", self._last_refresh)
                self._publish_card()
            self.diagnostic("warning" if error else "success", "refresh_failed" if error else "refresh_completed")

    def restart_app(self, *, confirmed):
        if confirmed is not True:
            raise CatalogError("Explicit restart confirmation required")
        if self.lifecycle is None:
            raise CatalogError("Supervisor unavailable")
        with self._operation_guard:
            if self._operations.snapshot()["card"]["state"] == "running":
                raise CatalogError("Refresh is running")
            if not self._scan_lock.acquire(blocking=False):
                raise CatalogError("Scan or save is running")
            try:
                return self.lifecycle.restart(confirmed=True)
            finally:
                self._scan_lock.release()

    def refresh_targets(self, refresh_registry=True):
        from .ingress_catalog import target_catalog
        if self._ha_transport is not None:
            catalog=self._ha_transport.catalog()
            registry=(catalog["devices"],catalog["areas"],catalog["entities"])
            states=catalog["states"]
        else:
            registry=self.registry.fetch()
            states=self.registry.fetch_states()
        try:
            unit = self.registry.fetch_temperature_unit()
        except Exception:
            unit = None
        try:
            zone = self.registry.fetch_timezone()
        except Exception:
            zone = None
        with self._mutex:
            self._target_registries = registry
            self._temperature_unit = unit
            self.target_catalog = target_catalog(registry,states,self.config,unit)
            self.sensor_catalog = sensor_rules.discover(registry,states)
            if self.ha_timezone is not None and zone:
                effective, fallback = self.ha_timezone.update(zone)
                if not fallback:self.event_log.set_timezone(effective)
            elif isinstance(zone,str):
                self.event_log.set_timezone(zone)
        self._publish_details()

    def _ha_state_changed(self,eid,state):
        with self._mutex:
            if isinstance(state,dict) and state.get("entity_id")==eid:
                if eid.startswith(("light.","switch.")):
                    confirmed=(eid.startswith("light.") and self.event_log.observe_light(("ha",eid),state))
                    confirmed=confirmed or self.event_log.observe(("ha",eid),state.get("state"),state.get("last_changed"))
                    if confirmed:self._ha_shadows.pop(eid,None)
                elif eid.startswith(("cover.","climate.","media_player.")):
                    self.event_log.observe_ha_domain(state)
            self.sensor_engine.changed(eid,state)
            if eid=="sun.sun":
                self.schedule_engine.observe_sun(state)
                self.solar_clock.observe(state)
            if eid in self.target_catalog:
                self.target_catalog[eid]["state"]=(state or {}).get("state","unavailable")
                attrs=(state or {}).get("attributes",{})
                if eid.startswith("cover."):
                    self.target_catalog[eid]["position"]=attrs.get("current_position")
                elif eid.startswith("climate."):
                    self.target_catalog[eid].update(climate_rules.capabilities(attrs,self._temperature_unit))
                elif eid.startswith("media_player."):
                    self.target_catalog[eid].update(media_rules.capabilities(attrs))
            if eid in self.sensor_catalog:
                self.sensor_catalog[eid]["state"]=(state or {}).get("state","unavailable")
            if eid.startswith("sensor."):
                for sensor in self.sensor_catalog.values():
                    for source in sensor.get("lux_sources",[]):
                        if source["entity_id"]==eid:source["state"]=(state or {}).get("state","unavailable")

    def _queue_ha(self, kind, payload):
        # Runs on library reader: no locks held by the Actions worker, no I/O.
        if kind=="status":
            self._ha_status_serial+=1
            payload=(self._ha_status_serial,payload)
        try:self._ha_events.put_nowait((kind,payload))
        except queue.Full:self._ha_overflow.set()

    def _invalidate_ha(self):
        with self._mutex:
            if self.sensor_engine.ready:
                self._lighting_snapshot={eid:state for eid,state in self.sensor_engine.states.items()
                                         if eid.startswith("light.") or eid=="sun.sun"}
                self._lighting_snapshot_at=time.monotonic()
            self._ha_generation=None
            self._ha_metadata_ready=False
            self.sensor_engine.disconnect()
            self.schedule_engine.ha_disconnected()
            self.solar_clock.invalidate()
            self._ha_shadows.clear()
            for entry in (*self.target_catalog.values(),*self.sensor_catalog.values()):
                entry["state"]="unknown"

    def _sync_ha_status(self,status):
        previous=self._ha_status
        self._ha_status=status
        if not status["ready"]:
            if self._ha_generation is not None:self._invalidate_ha()
            if status["phase"]=="RECONNECTING" and (not previous or previous["phase"]!="RECONNECTING" or previous.get("reason")!=status.get("reason")):
                self.diagnostic("warning","ha_disconnected",reason=status.get("reason") or "—")
            return
        resources=status["resources"]
        for key,info in resources.items():
            if info.get("error") and (not previous or previous["resources"].get(key,{}).get("error")!=info["error"]):
                self.diagnostic("warning","ha_resource_error",resource=key,reason=info["error"])
        if not all(resources.get(key,{}).get("fresh") for key in ("devices","entities","areas","config")):
            self._ha_metadata_ready=False
            return
        # One coherent fresh snapshot. A delayed status callback from an
        # earlier connection must not install an obsolete generation.
        current=self._ha_transport.status()
        if not current["ready"] or current["generation"]!=status["generation"]:return
        new_generation=self._ha_generation!=status["generation"]
        if not (new_generation or not self._ha_metadata_ready or not previous or previous["resources"]!=resources):return
        catalog=self._ha_transport.catalog()
        zone=self.registry.fetch_timezone()
        unit=self.registry.fetch_temperature_unit()
        current=self._ha_transport.status()
        if not current["ready"] or current["generation"]!=status["generation"] or not all(v["fresh"] for v in current["resources"].values()):return
        from .ingress_catalog import target_catalog
        registry=(catalog["devices"],catalog["areas"],catalog["entities"])
        states=catalog["states"]
        with self._mutex:
            self._target_registries=registry
            self._temperature_unit=unit
            self.target_catalog=target_catalog(registry,states,self.config,unit)
            self.sensor_catalog=sensor_rules.discover(registry,states)
            if self.ha_timezone is not None and zone:
                effective,fallback=self.ha_timezone.update(zone)
                if not fallback:self.event_log.set_timezone(effective)
            elif isinstance(zone,str):self.event_log.set_timezone(zone)
            if new_generation:
                self.sensor_engine.baseline(states)
                self._ha_generation=status["generation"]
            if new_generation or zone!=getattr(self.schedule_engine.zone,"key",None) or not self.schedule_engine.ready:
                # Retain the already running clock schedule cursor on an
                # unchanged timezone; never replay missed solar triggers.
                previous_clock=self.schedule_engine.previous if zone==getattr(self.schedule_engine.zone,"key",None) else None
                self.schedule_engine.baseline(zone,self.sensor_engine.states.get("sun.sun"))
                if previous_clock is not None:
                    self.schedule_engine.previous=previous_clock
                    # Only clock occurrences use this cursor; solar events
                    # after reconnect must not replay before baseline.
                    self.schedule_engine.solar_resume=datetime.now(timezone.utc)
                self.solar_clock.reset(zone)
                self.solar_clock.observe(self.sensor_engine.states.get("sun.sun"))
            self._ha_metadata_ready=True
        if new_generation:self.diagnostic("success","ha_connected",generation=status["generation"])

    def _start_ha(self):
        if self._ha_transport is None:return
        self._ha_unsubscribe=[
            self._ha_transport.on_status(lambda status:self._queue_ha("status",status)),
            self._ha_transport.subscribe(lambda *event:self._queue_ha("event",event))]
        self._ha_worker=threading.Thread(target=self._process_ha_events,daemon=True,
                                         name="dh-actions-ha-events")
        self._ha_worker.start()
        self._ha_transport.start()

    def _stop_ha(self):
        for unsubscribe in self._ha_unsubscribe:unsubscribe()
        if self._ha_transport is not None:self._ha_transport.stop()
        worker=getattr(self,"_ha_worker",None)
        if worker is not None:worker.join(timeout=2)

    def _process_ha_events(self):
        """Existing observer worker, now event-driven. Never opens sockets."""
        while not self._stop.is_set():
            try:
                if self._ha_overflow.is_set():
                    self._invalidate_ha()
                    while True:
                        try:self._ha_events.get_nowait()
                        except queue.Empty:break
                    self._ha_overflow.clear()
                    self._ha_status=None
                    self.diagnostic("warning","ha_event_overflow")
                    serial=self._ha_status_serial
                    self._sync_ha_status(self._ha_transport.status())
                    self._ha_applied_status_serial=serial
                kind,payload=self._ha_events.get(timeout=1)
                if kind=="status":
                    serial,status=payload
                    self._sync_ha_status(status)
                    self._ha_applied_status_serial=serial
                    self._publish_details()
                elif self._ha_current():
                    eid,old,new=payload
                    with self._mutex:
                        # A reconnect baseline may already include queued deltas.
                        # Do not synthesize edges from older snapshots.
                        observed=self.sensor_engine.states.get(eid)
                        if self._ha_current() and (observed==old or (not observed and old is None)):
                            self._ha_state_changed(eid,new)
                    if eid.startswith(("light.","switch.","cover.","climate.","media_player.","binary_sensor.","sensor.")):
                        # Rebuild metadata only on membership or capability changes.
                        metadata={"friendly_name","supported_color_modes","supported_features","device_class","unit_of_measurement","min_color_temp_kelvin","max_color_temp_kelvin","entity_id","hvac_modes","min_temp","max_temp","target_temp_step","temperature_unit","source_list","sound_mode_list"}
                        attrs=lambda v:{k:x for k,x in (v or {}).get("attributes",{}).items() if k in metadata}
                        if old is None or new is None or attrs(old)!=attrs(new):
                            try:self.refresh_targets()
                            except HAUnavailable:pass
                        elif (old or {}).get("state")!=(new or {}).get("state") or eid.startswith(("cover.","climate.","media_player.")):
                            self._publish_details()
            except queue.Empty:
                continue
            except HAUnavailable:
                continue
            except Exception:
                LOG.exception("HA event processing failed")
                self._invalidate_ha()
                self.diagnostic("warning","ha_projection_failed")

    def _auto_scan(self):
        """Startup scan after a complete inventory; later scans use a minute interval."""
        next_due = 0.0
        completed = False
        while not self._stop.wait(5):
            try:
                interval = self.auto_scan_interval
                if type(interval) is not int or not 0 <= interval <= 1440:
                    raise ValueError("Invalid auto_scan_interval")
                if completed and (interval == 0 or time.monotonic() < next_due):
                    continue
                with self._mutex:
                    ready = bool(verified_snapshots(self._networks))
                if ready and self.request_scan(foreground=False):
                    # Allow retained inventories and states to arrive; retry a
                    # failed first scan without interrupting existing bindings.
                    while not self._stop.wait(1) and self._scan_lock.locked():
                        pass
                    completed = self._scan["state"] == "idle"
                    next_due = time.monotonic() + (interval * 60 if completed else 30)
                    if not completed:
                        self._stop.wait(30)
            except Exception:
                LOG.exception("Automatic Actions scan scheduling failed")
                self._stop.wait(30)

    def run(self) -> None:
        host, port = os.environ["MQTT_HOST"], int(os.environ["MQTT_PORT"])
        LOG.info("Starting DigitalHouses Actions App %s: MQTT input, Mode Keeper, verified Z2M and HA control", self.version)
        LOG.info("Automatic Day/Night application: %s", "enabled" if self.globals["auto_day_night"] else "disabled")
        threading.Thread(target=self._run_actions, daemon=True,
                         name="dh-actions-action-worker").start()
        threading.Thread(target=run_keeper, args=(self,), daemon=True,
                         name="dh-actions-mode-keeper").start()
        threading.Thread(target=self._run_light_probes, daemon=True,
                         name="dh-actions-light-state-probes").start()
        from .ingress import start_ingress
        web = start_ingress(self)
        threading.Thread(target=web.serve_forever, daemon=True,
                         name="dh-actions-ingress").start()
        self._start_ha()
        threading.Thread(target=self._auto_scan, daemon=True,
                         name="dh-actions-auto-scan").start()
        if self.telemetry_runner is None:
            LOG.warning('Telemetry unavailable; equipment runtime remains active')
        else:
            self.telemetry_runner.start()
        try:
            self.client.connect(host, port, keepalive=60)
            self.client.loop_forever(retry_first_connection=True)
        finally:
            self._stop.set()
            self._stop_ha()
            web.shutdown()
            web.server_close()
            self.event_log.close()
            if self.telemetry_runner is not None:
                self.telemetry_runner.stop()
