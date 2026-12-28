from __future__ import annotations

from typing import Any

from .config import MqttConfig
from .discovery_ups_test_schedule import build_test_schedule_components
from .identity import HostIdentity
from .topics import build_topics, build_ups_topics
from .ups_control import UpsCapabilities
from .ups_nut import UpsSnapshot
from .ups_shutdown_policy import UpsShutdownPolicy


def beeper_switch_discoverable(
    capabilities: UpsCapabilities | None,
    snapshot: UpsSnapshot | None,
) -> bool:
    """A switch requires both ON/OFF commands and readable feedback."""
    return bool(
        capabilities is not None
        and capabilities.supports_beeper_switch()
        and snapshot is not None
        and snapshot.beeper_status is not None
    )


def _availability(topic: str) -> dict[str, str]:
    return {
        "topic": topic,
        "payload_available": "online",
        "payload_not_available": "offline",
    }


def _nut_availability(state_topic: str) -> dict[str, str]:
    return {
        "topic": state_topic,
        "value_template": "{{ 'online' if value_json.available | default(false) else 'offline' }}",
        "payload_available": "online",
        "payload_not_available": "offline",
    }


def build_ups_discovery_payload(
    config: MqttConfig,
    identity: HostIdentity,
    *,
    version: str,
    snapshot: UpsSnapshot | None,
    capabilities: UpsCapabilities | None = None,
    shutdown_policy: UpsShutdownPolicy | None = None,
    secondary: bool = False,
) -> dict[str, Any]:
    pve_topics = build_topics(config, identity)
    topics = build_ups_topics(config, identity)

    def uid(component: str) -> str:
        return f"{topics.device_id}_{component}"

    app_availability = _availability(pve_topics.availability)
    telemetry_availability = [
        app_availability,
        _nut_availability(topics.state),
    ]

    components: dict[str, Any] = {
        "status": {
            "platform": "sensor",
            "name": "Status",
            "unique_id": uid("status"),
            "default_entity_id": "sensor.dh_pve_agent_ups_status",
            "state_topic": topics.state,
            "value_template": "{{ value_json.status | default('unknown') }}",
            "availability": telemetry_availability,
            "availability_mode": "all",
            "icon": "mdi:power-plug-battery",
            "json_attributes_topic": topics.state,
            "json_attributes_template": (
                "{{ {'raw_status': value_json.status_raw | default(''), "
                "'raw_status_tokens': value_json.raw_status_tokens | default([]), "
                "'status_set': value_json.status_set | default([])} | tojson }}"
            ),
        },
        "battery_charger_status": {
            "platform": "sensor",
            "name": "Battery charger status",
            "unique_id": uid("battery_charger_status"),
            "default_entity_id": "sensor.dh_pve_agent_ups_battery_charger_status",
            "state_topic": topics.state,
            "value_template": (
                "{{ value_json.battery_charger_status | default('unknown') }}"
            ),
            "availability": telemetry_availability,
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "icon": "mdi:battery-sync-outline",
        },
        "problems": {
            "platform": "sensor",
            "name": "Problems",
            "unique_id": uid("problems"),
            "default_entity_id": "sensor.dh_pve_agent_ups_problems",
            "state_topic": topics.state,
            "value_template": "{{ value_json.problems_count | default(0) }}",
            "availability": [app_availability],
            "availability_mode": "all",
            "icon": "mdi:alert-circle-check-outline",
            "json_attributes_topic": topics.state,
            "json_attributes_template": (
                "{{ {'severity': value_json.problems_severity | default('ok')} | tojson }}"
            ),
        },
        "available": {
            "platform": "binary_sensor",
            "name": "NUT data available",
            "unique_id": uid("available"),
            "default_entity_id": "binary_sensor.dh_pve_agent_ups_available",
            "state_topic": topics.state,
            "value_template": "{{ 'ON' if value_json.available | default(false) else 'OFF' }}",
            "payload_on": "ON",
            "payload_off": "OFF",
            "availability": [app_availability],
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "icon": "mdi:lan-connect",
        },
        "autonomous_output": {
            "platform": "switch",
            "name": "Autonomous UPS output",
            "unique_id": uid("autonomous_output"),
            "default_entity_id": "switch.dh_pve_agent_ups_autonomous_output",
            "state_topic": topics.state,
            "command_topic": topics.autonomous_output_set,
            "value_template": "{{ 'ON' if value_json.autonomous_output | default(false) else 'OFF' }}",
            "payload_on": "ON",
            "payload_off": "OFF",
            "state_on": "ON",
            "state_off": "OFF",
            "retain": False,
            "optimistic": False,
            "qos": 1,
            "availability": [app_availability],
            "availability_mode": "all",
            "entity_category": "config",
            "icon": "mdi:power-plug-battery",
        },
        "debug_logging": {
            "platform": "switch",
            "name": "UPS Debug Logging",
            "unique_id": uid("debug_logging"),
            "default_entity_id": "switch.dh_pve_agent_ups_debug",
            "state_topic": topics.debug_state,
            "command_topic": topics.debug_set,
            "payload_on": "ON",
            "payload_off": "OFF",
            "state_on": "ON",
            "state_off": "OFF",
            "availability": [app_availability],
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "icon": "mdi:file-document-outline",
        },
        "last_refresh": {
            "platform": "sensor",
            "name": "Last refresh",
            "unique_id": uid("last_refresh"),
            "default_entity_id": "sensor.dh_pve_agent_ups_last_refresh",
            "state_topic": topics.state,
            "value_template": "{{ value_json.last_refresh | default(none) }}",
            "availability": [app_availability],
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "device_class": "timestamp",
            "icon": "mdi:refresh",
        },
        "refresh": {
            "platform": "button",
            "name": "Refresh",
            "unique_id": uid("refresh"),
            "default_entity_id": "button.dh_pve_agent_ups_refresh",
            "command_topic": topics.refresh,
            "payload_press": "PRESS",
            "availability": [app_availability],
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "icon": "mdi:refresh",
        },
        "refresh_state": {
            "platform": "sensor",
            "name": "Refresh state",
            "unique_id": uid("refresh_state"),
            "default_entity_id": "sensor.dh_pve_agent_ups_refresh_state",
            "state_topic": topics.refresh_operation,
            "value_template": "{{ value_json.state | default('idle') }}",
            "availability": [app_availability],
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "icon": "mdi:progress-clock",
            "json_attributes_topic": topics.refresh_operation,
            "json_attributes_template": (
                "{{ {'started_at': value_json.started_at | default(none), "
                "'finished_at': value_json.finished_at | default(none), "
                "'duration_seconds': value_json.duration_seconds | default(none), "
                "'error': value_json.error | default(none)} | tojson }}"
            ),
        },
        "capabilities": {
            "platform": "sensor",
            "name": "Capabilities",
            "unique_id": uid("capabilities"),
            "default_entity_id": "sensor.dh_pve_agent_ups_capabilities",
            "state_topic": topics.state,
            "value_template": (
                "{{ (value_json.capabilities.count | default(0) | string) ~ ' commands' "
                "if value_json.capabilities.available | default(false) else 'Unavailable' }}"
            ),
            "availability": [app_availability],
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "icon": "mdi:application-cog-outline",
            "json_attributes_topic": topics.state,
            "json_attributes_template": (
                "{{ {'commands': value_json.capabilities.commands | default([]), "
                "'battery_tests': value_json.capabilities.battery_tests | default([]), "
                "'beeper_control': value_json.capabilities.beeper_control | default(false), "
                "'load_control': value_json.capabilities.load_control | default(false), "
                "'shutdown_control': value_json.capabilities.shutdown_control | default(false), "
                "'supported_features': value_json.capabilities.supported_features | default([])} | tojson }}"
            ),
        },
        "standard_test_supported": {
            "platform": "binary_sensor",
            "name": "Standard battery test supported",
            "unique_id": uid("standard_test_supported"),
            "default_entity_id": "binary_sensor.dh_pve_agent_ups_standard_test_supported",
            "state_topic": topics.state,
            "value_template": (
                "{{ 'ON' if value_json.capabilities.standard_test_supported | default(false) else 'OFF' }}"
            ),
            "payload_on": "ON",
            "payload_off": "OFF",
            "availability": [app_availability],
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "icon": "mdi:battery-check",
        },
        "quick_test_supported": {
            "platform": "binary_sensor",
            "name": "Quick battery test supported",
            "unique_id": uid("quick_test_supported"),
            "default_entity_id": "binary_sensor.dh_pve_agent_ups_quick_test_supported",
            "state_topic": topics.state,
            "value_template": (
                "{{ 'ON' if value_json.capabilities.quick_test_supported | default(false) else 'OFF' }}"
            ),
            "payload_on": "ON",
            "payload_off": "OFF",
            "availability": [app_availability],
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "icon": "mdi:battery-sync",
        },
        "deep_test_supported": {
            "platform": "binary_sensor",
            "name": "Deep battery test supported",
            "unique_id": uid("deep_test_supported"),
            "default_entity_id": "binary_sensor.dh_pve_agent_ups_deep_test_supported",
            "state_topic": topics.state,
            "value_template": (
                "{{ 'ON' if value_json.capabilities.deep_test_supported | default(false) else 'OFF' }}"
            ),
            "payload_on": "ON",
            "payload_off": "OFF",
            "availability": [app_availability],
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "icon": "mdi:battery-heart-variant",
        },
        "stop_test_supported": {
            "platform": "binary_sensor",
            "name": "Stop battery test supported",
            "unique_id": uid("stop_test_supported"),
            "default_entity_id": "binary_sensor.dh_pve_agent_ups_stop_test_supported",
            "state_topic": topics.state,
            "value_template": (
                "{{ 'ON' if value_json.capabilities.stop_test_supported | default(false) else 'OFF' }}"
            ),
            "payload_on": "ON",
            "payload_off": "OFF",
            "availability": [app_availability],
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "icon": "mdi:stop-circle-outline",
        },
        "beeper_control_supported": {
            "platform": "binary_sensor",
            "name": "Beeper control supported",
            "unique_id": uid("beeper_control_supported"),
            "default_entity_id": "binary_sensor.dh_pve_agent_ups_beeper_control_supported",
            "state_topic": topics.state,
            "value_template": (
                "{{ 'ON' if value_json.capabilities.beeper_control_supported | default(false) else 'OFF' }}"
            ),
            "payload_on": "ON",
            "payload_off": "OFF",
            "availability": [app_availability],
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "icon": "mdi:application-cog-outline",
        },
        "shutdown_policy": {
            "platform": "sensor",
            "name": "Shutdown policy",
            "unique_id": uid("shutdown_policy"),
            "default_entity_id": "sensor.dh_pve_agent_ups_shutdown_policy",
            "state_topic": topics.state,
            "value_template": "{{ value_json.shutdown_policy.state | default('Unknown') }}",
            "availability": [app_availability],
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "icon": "mdi:power-settings",
            "json_attributes_topic": topics.state,
            "json_attributes_template": (
                "{{ {'role': value_json.shutdown_policy.role | default('unknown'), "
                "'nut_monitor': value_json.shutdown_policy.nut_monitor | default('unknown'), "
                "'shutdown_enabled': value_json.shutdown_policy.shutdown_enabled | default(false), "
                "'shutdown_command': value_json.shutdown_policy.shutdown_command | default(none), "
                "'min_supplies': value_json.shutdown_policy.min_supplies | default(none), "
                "'pollfreq_seconds': value_json.shutdown_policy.pollfreq_seconds | default(none), "
                "'pollfreqalert_seconds': value_json.shutdown_policy.pollfreqalert_seconds | default(none), "
                "'deadtime_seconds': value_json.shutdown_policy.deadtime_seconds | default(none), "
                "'hostsync_seconds': value_json.shutdown_policy.hostsync_seconds | default(none), "
                "'finaldelay_seconds': value_json.shutdown_policy.finaldelay_seconds | default(none), "
                "'upssched_present': value_json.shutdown_policy.upssched_present | default(false), "
                "'upssched_rules': value_json.shutdown_policy.upssched_rules | default(0), "
                "'upssched_active': value_json.shutdown_policy.upssched_active | default(false), "
                "'guest_shutdown_budget_seconds': value_json.shutdown_policy.guest_shutdown_budget_seconds | default(none), "
                "'power_restore_behavior': value_json.shutdown_policy.power_restore_behavior | default('Not configured'), "
                "'on_battery_delay_minutes': value_json.shutdown_policy.on_battery_delay_minutes | default(none), "
                "'power_restore_delay_seconds': value_json.shutdown_policy.power_restore_delay_seconds | default(none)} | tojson }}"
            ),
        },
        "policy_on_battery_delay_observed": {
            "platform": "sensor",
            "name": "Shutdown wait after power loss",
            "unique_id": uid("policy_on_battery_delay_observed"),
            "default_entity_id": "sensor.dh_pve_agent_ups_policy_on_battery_delay",
            "state_topic": topics.state,
            "value_template": "{{ value_json.shutdown_policy.on_battery_delay_minutes | default(none) }}",
            "unit_of_measurement": "min",
            "availability": [app_availability],
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "icon": "mdi:timer-outline",
        },
        "policy_power_restore_delay_observed": {
            "platform": "sensor",
            "name": "Power restore delay",
            "unique_id": uid("policy_power_restore_delay_observed"),
            "default_entity_id": "sensor.dh_pve_agent_ups_policy_power_restore_delay",
            "state_topic": topics.state,
            "value_template": "{{ value_json.shutdown_policy.power_restore_delay_seconds | default(none) }}",
            "unit_of_measurement": "s",
            "device_class": "duration",
            "availability": [app_availability],
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "icon": "mdi:power-cycle",
        },
        "policy_charge_threshold": {
            "platform": "number",
            "name": "Shutdown battery charge threshold",
            "unique_id": uid("policy_charge_threshold"),
            "default_entity_id": (
                "number.dh_pve_agent_ups_shutdown_battery_charge_threshold"
            ),
            "state_topic": topics.state,
            "command_topic": topics.policy_charge_threshold_set,
            "value_template": (
                "{{ value_json.policy.draft.shutdown_battery_charge_threshold_percent "
                "| default(none) }}"
            ),
            "min": 10,
            "max": 30,
            "step": 5,
            "unit_of_measurement": "%",
            "mode": "slider",
            "availability": [app_availability],
            "availability_mode": "all",
            "entity_category": "config",
            "icon": "mdi:battery-arrow-down-outline",
        },
        "policy_runtime_reserve": {
            "platform": "number",
            "name": "Shutdown runtime reserve",
            "unique_id": uid("policy_runtime_reserve"),
            "default_entity_id": "number.dh_pve_agent_ups_shutdown_runtime_reserve",
            "state_topic": topics.state,
            "command_topic": topics.policy_runtime_reserve_set,
            "value_template": (
                "{{ value_json.policy.draft.runtime_reserve_seconds | default(none) }}"
            ),
            "min": 60,
            "max": 900,
            "step": 60,
            "unit_of_measurement": "s",
            "device_class": "duration",
            "mode": "slider",
            "availability": [app_availability],
            "availability_mode": "all",
            "entity_category": "config",
            "icon": "mdi:timer-sand",
        },
        "policy_apply": {
            "platform": "button",
            "name": "Apply trigger policy",
            "unique_id": uid("policy_apply"),
            "default_entity_id": "button.dh_pve_agent_ups_apply_trigger_policy",
            "command_topic": topics.policy_apply,
            "payload_press": "PRESS",
            "availability": [app_availability],
            "availability_mode": "all",
            "entity_category": "config",
            "icon": "mdi:check-decagram-outline",
        },
    }

    components.update(
        build_test_schedule_components(
            topics,
            uid=uid,
            app_availability=app_availability,
        )
    )

    def add_sensor(
        key: str,
        name: str,
        entity_id: str,
        field: str,
        *,
        unit: str | None = None,
        device_class: str | None = None,
        entity_category: str | None = None,
        icon: str | None = None,
    ) -> None:
        component: dict[str, Any] = {
            "platform": "sensor",
            "name": name,
            "unique_id": uid(key),
            "default_entity_id": entity_id,
            "state_topic": topics.state,
            "value_template": f"{{{{ value_json.{field} }}}}",
            "availability": telemetry_availability,
            "availability_mode": "all",
        }
        if unit is not None:
            component["unit_of_measurement"] = unit
        if device_class is not None:
            component["device_class"] = device_class
        if entity_category is not None:
            component["entity_category"] = entity_category
        if icon is not None:
            component["icon"] = icon
        components[key] = component

    def add_binary(
        key: str,
        name: str,
        entity_id: str,
        field: str,
        icon: str,
        *,
        entity_category: str | None = None,
    ) -> None:
        component: dict[str, Any] = {
            "platform": "binary_sensor",
            "name": name,
            "unique_id": uid(key),
            "default_entity_id": entity_id,
            "state_topic": topics.state,
            "value_template": f"{{{{ 'ON' if value_json.{field} | default(false) else 'OFF' }}}}",
            "payload_on": "ON",
            "payload_off": "OFF",
            "availability": telemetry_availability,
            "availability_mode": "all",
            "icon": icon,
        }
        if entity_category is not None:
            component["entity_category"] = entity_category
        components[key] = component

    def add_charger_binary(
        key: str,
        name: str,
        entity_id: str,
        active_status: str,
        icon: str,
    ) -> None:
        charger_known = {
            "topic": topics.state,
            "value_template": (
                "{{ 'online' if value_json.battery_charger_status | default('unknown') "
                "!= 'unknown' else 'offline' }}"
            ),
            "payload_available": "online",
            "payload_not_available": "offline",
        }
        components[key] = {
            "platform": "binary_sensor",
            "name": name,
            "unique_id": uid(key),
            "default_entity_id": entity_id,
            "state_topic": topics.state,
            "value_template": (
                "{{ 'ON' if value_json.battery_charger_status | default('unknown') == '"
                + active_status
                + "' else 'OFF' }}"
            ),
            "payload_on": "ON",
            "payload_off": "OFF",
            "availability": telemetry_availability + [charger_known],
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "icon": icon,
        }

    def add_button(key: str, name: str, entity_id: str, command_topic: str, icon: str) -> None:
        components[key] = {
            "platform": "button",
            "name": name,
            "unique_id": uid(key),
            "default_entity_id": entity_id,
            "command_topic": command_topic,
            "payload_press": "PRESS",
            "availability": telemetry_availability,
            "availability_mode": "all",
            "icon": icon,
        }

    if capabilities is not None:
        if capabilities.supports_test("standard"):
            add_button(
                "test_standard", "Standard battery test",
                "button.dh_pve_agent_ups_test_standard",
                topics.test_standard, "mdi:battery-check",
            )
        if capabilities.supports_test("quick"):
            add_button(
                "test_quick", "Quick battery test", "button.dh_pve_agent_ups_test_quick",
                topics.test_quick, "mdi:battery-sync",
            )
        if capabilities.supports_test("deep"):
            add_button(
                "test_deep", "Deep battery test", "button.dh_pve_agent_ups_test_deep",
                topics.test_deep, "mdi:battery-heart-variant",
            )
        if capabilities.supports_test("stop"):
            add_button(
                "test_stop", "Stop battery test", "button.dh_pve_agent_ups_test_stop",
                topics.test_stop, "mdi:stop-circle-outline",
            )
        if beeper_switch_discoverable(capabilities, snapshot):
            components["beeper"] = {
                "platform": "switch",
                "name": "Beeper",
                "unique_id": uid("beeper"),
                "default_entity_id": "switch.dh_pve_agent_ups_beeper",
                "state_topic": topics.state,
                "command_topic": topics.beeper_set,
                "value_template": (
                    "{{ 'ON' if (value_json.beeper_status | default('') | lower) "
                    "in ['enabled', 'on'] else 'OFF' }}"
                ),
                "payload_on": "ON",
                "payload_off": "OFF",
                "availability": telemetry_availability,
                "availability_mode": "all",
                "icon": "mdi:volume-high",
            }

    if snapshot is not None:
        if snapshot.battery_charge_percent is not None:
            add_sensor(
                "battery_charge", "Battery charge", "sensor.dh_pve_agent_ups_battery_charge",
                "battery_charge_percent", unit="%", device_class="battery",
            )
        if snapshot.runtime_seconds is not None:
            add_sensor(
                "battery_runtime_minutes", "Battery runtime",
                "sensor.dh_pve_agent_ups_battery_runtime_minutes", "battery_runtime_minutes",
                unit="min", device_class="duration",
            )
            add_sensor(
                "battery_runtime", "Battery runtime (seconds)",
                "sensor.dh_pve_agent_ups_battery_runtime", "runtime_seconds",
                unit="s", device_class="duration", entity_category="diagnostic",
            )
        if snapshot.battery_voltage_v is not None:
            add_sensor(
                "battery_voltage", "Battery voltage", "sensor.dh_pve_agent_ups_battery_voltage",
                "battery_voltage_v", unit="V", device_class="voltage",
                entity_category="diagnostic",
            )
        if snapshot.load_percent is not None:
            add_sensor("load", "Load", "sensor.dh_pve_agent_ups_load", "load_percent", unit="%")
        if snapshot.nominal_real_power_w is not None:
            add_sensor(
                "nominal_real_power", "Nominal real power",
                "sensor.dh_pve_agent_ups_nominal_real_power", "nominal_real_power_w",
                unit="W", device_class="power", entity_category="diagnostic",
            )
        if snapshot.input_voltage_v is not None:
            add_sensor(
                "input_voltage", "Input voltage", "sensor.dh_pve_agent_ups_input_voltage",
                "input_voltage_v", unit="V", device_class="voltage",
            )
        if snapshot.output_voltage_v is not None:
            add_sensor(
                "output_voltage", "Output voltage", "sensor.dh_pve_agent_ups_output_voltage",
                "output_voltage_v", unit="V", device_class="voltage",
            )
        if snapshot.input_frequency_hz is not None:
            add_sensor(
                "input_frequency", "Input frequency", "sensor.dh_pve_agent_ups_input_frequency",
                "input_frequency_hz", unit="Hz", device_class="frequency",
            )
        if snapshot.output_frequency_hz is not None:
            add_sensor(
                "output_frequency", "Output frequency", "sensor.dh_pve_agent_ups_output_frequency",
                "output_frequency_hz", unit="Hz", device_class="frequency",
            )
        if snapshot.warning_charge_percent is not None:
            add_sensor(
                "battery_charge_warning", "Battery warning threshold",
                "sensor.dh_pve_agent_ups_battery_charge_warning", "warning_charge_percent",
                unit="%", entity_category="diagnostic",
            )
        if snapshot.low_charge_percent is not None:
            add_sensor(
                "battery_charge_low", "Battery low threshold",
                "sensor.dh_pve_agent_ups_battery_charge_low", "low_charge_percent",
                unit="%", entity_category="diagnostic",
            )
        if snapshot.low_runtime_seconds is not None:
            add_sensor(
                "battery_runtime_low", "Low runtime threshold",
                "sensor.dh_pve_agent_ups_battery_runtime_low", "low_runtime_seconds",
                unit="s", device_class="duration", entity_category="diagnostic",
            )
        if snapshot.ups_shutdown_delay_seconds is not None:
            add_sensor(
                "ups_shutdown_delay", "UPS output shutdown delay",
                "sensor.dh_pve_agent_ups_shutdown_delay", "ups_shutdown_delay_seconds",
                unit="s", device_class="duration", entity_category="diagnostic",
            )
        if snapshot.ups_start_delay_seconds is not None:
            add_sensor(
                "ups_start_delay", "UPS output restore delay",
                "sensor.dh_pve_agent_ups_start_delay", "ups_start_delay_seconds",
                unit="s", device_class="duration", entity_category="diagnostic",
            )
        if snapshot.test_result is not None:
            add_sensor(
                "test_result", "Last test result", "sensor.dh_pve_agent_ups_test_result",
                "test_result", entity_category="diagnostic", icon="mdi:clipboard-check-outline",
            )
        if snapshot.beeper_status is not None:
            add_sensor(
                "beeper_status", "Beeper status", "sensor.dh_pve_agent_ups_beeper_status",
                "beeper_status", entity_category="diagnostic", icon="mdi:volume-high",
            )

        if "ups.status" in snapshot.raw:
            add_binary(
                "on_battery", "On battery", "binary_sensor.dh_pve_agent_ups_on_battery",
                "on_battery", "mdi:battery-arrow-down",
            )
            add_binary(
                "low_battery", "Low battery", "binary_sensor.dh_pve_agent_ups_low_battery",
                "low_battery", "mdi:battery-alert",
            )
            add_binary(
                "replace_battery", "Replace battery", "binary_sensor.dh_pve_agent_ups_replace_battery",
                "replace_battery", "mdi:battery-sync-outline",
            )
            add_binary(
                "overload", "Overload", "binary_sensor.dh_pve_agent_ups_overload",
                "overload", "mdi:alert-octagon-outline",
            )
            add_binary(
                "bypass", "Bypass", "binary_sensor.dh_pve_agent_ups_bypass",
                "bypass", "mdi:transit-connection-variant",
            )
            add_charger_binary(
                "charging", "Charging", "binary_sensor.dh_pve_agent_ups_charging",
                "charging", "mdi:battery-charging",
            )
            add_charger_binary(
                "discharging", "Discharging", "binary_sensor.dh_pve_agent_ups_discharging",
                "discharging", "mdi:battery-minus",
            )

    if secondary or (shutdown_policy is not None and shutdown_policy.role == "secondary"):
        # Local telemetry refresh and debug logging do not control the UPS.
        components = {key: component for key, component in components.items()
                      if key in {"refresh", "debug_logging"} or not component.get("command_topic")}

    device: dict[str, Any] = {
        "identifiers": [topics.device_id],
        "name": "DH PVE UPS",
        "manufacturer": (snapshot.manufacturer if snapshot and snapshot.manufacturer else "DigitalHouses"),
        "model": (snapshot.model if snapshot and snapshot.model else "NUT UPS"),
        "sw_version": version,
    }
    if snapshot is not None and snapshot.serial:
        device["serial_number"] = snapshot.serial

    return {
        "device": device,
        "origin": {
            "name": "DigitalHouses PVE Agent",
            "sw_version": version,
            "support_url": (
                "https://github.com/DigitalHouses/home-assistant-apps/"
                "tree/main/digitalhouses_pve_agent"
            ),
        },
        "components": components,
    }
