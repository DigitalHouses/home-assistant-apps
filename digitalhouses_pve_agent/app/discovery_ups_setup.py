"""Read-only HA MQTT diagnostics, available before UPS selection."""
from __future__ import annotations

from .ups_nut_settings import NUMBER_FIELDS, READ_ONLY_FIELDS

def components(topics) -> dict[str, dict[str, object]]:
    topic = f"{topics.base}/ups/setup"
    availability = [{"topic": topics.availability,
                     "payload_available": "online", "payload_not_available": "offline"}]
    uid = lambda suffix: f"{topics.device_id}_ups_setup_{suffix}"
    result: dict[str, dict[str, object]] = {
        "ups_setup": {
            "platform": "sensor",
            "name": "UPS diagnostics",
            "unique_id": uid("status"),
            "default_entity_id": "sensor.dh_pve_agent_ups_setup",
            "state_topic": f"{topic}/state",
            "value_template": "{{ value_json.state | default('unknown') }}",
            "json_attributes_topic": f"{topic}/state",
            "json_attributes_template": (
                "{{ {'ready':value_json.ready | default(false), "
                "'telemetry_available':value_json.telemetry_available | default(none), "
                "'native_ready':value_json.native_ready | default(none), "
                "'agent_commands_configured':value_json.agent_commands_configured | default(none), "
                "'agent_command_auth_source':value_json.agent_command_auth_source | default(none), "
                "'trigger_policy_ready':value_json.trigger_policy_ready | default(none), "
                "'native_issues':value_json.native_issues | default([]), "
                "'usb':value_json.usb | default({}), "
                "'driver':value_json.driver | default({}), "
                "'nut':value_json.nut | default({}), "
                "'primary':value_json.primary | default({}), "
                "'monitor':value_json.monitor | default({}), "
                "'shutdown':value_json.shutdown | default({}), "
                "'ups':value_json.ups | default({}), "
                "'checks':value_json.checks | default({}), "
                "'issues':value_json.issues | default([]), "
                "'transport':value_json.transport | default('unknown'), "
                "'role':value_json.role | default('unknown'), "
                "'configured':value_json.configured | default({}), "
                "'actual':value_json.actual | default({})} | tojson }}"
            ),
            "availability": availability, "availability_mode": "all",
            "entity_category": "diagnostic", "icon": "mdi:shield-home",
        },
    }
    state = f"{topic}/state"
    for key in (*READ_ONLY_FIELDS, *NUMBER_FIELDS):
        result[f"ups_nut_configured_{key}"] = {
            "platform": "sensor", "name": f"NUT configured {key}",
            "unique_id": uid("configured_" + key),
            "default_entity_id": f"sensor.dh_pve_agent_ups_nut_{key}",
            "state_topic": state,
            "value_template": "{{ (value_json.configured | default({})).get('" + key + "') }}",
            "availability": availability, "availability_mode": "all",
            "entity_category": "diagnostic",
            **({"unit_of_measurement": "s"} if key in NUMBER_FIELDS else {}),
        }
    result["ups_nut_settings_available"] = {
        "platform": "binary_sensor", "name": "NUT settings available",
        "unique_id": uid("nut_settings_available"),
        "default_entity_id": "binary_sensor.dh_pve_agent_ups_nut_settings_available",
        "state_topic": state,
        "value_template": "{{ 'ON' if value_json.configured | default({}) else 'OFF' }}",
        "payload_on": "ON", "payload_off": "OFF", "availability": availability,
        "entity_category": "diagnostic",
    }
    return result
