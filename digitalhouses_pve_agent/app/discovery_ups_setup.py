"""HA MQTT entities for guided NUT setup, available before UPS selection."""
from __future__ import annotations

from .ups_setup import driver_options
from .ups_nut_settings import NUMBER_FIELDS, READ_ONLY_FIELDS

STAGES = {
    "install": ("Установить NUT", "mdi:package-variant-closed"),
    "driver": ("Настроить драйвер NUT", "mdi:usb"),
    "server": ("Исправить NUT Server", "mdi:server"),
    "primary": ("Исправить NUT PRIMARY", "mdi:server-security"),
    "monitor": ("Исправить NUT Monitor", "mdi:shield-sync"),
    "activate": ("Активировать Shutdown PVE", "mdi:power"),
}


def components(topics) -> dict[str, dict[str, object]]:
    topic = f"{topics.base}/ups/setup"
    availability = [{"topic": topics.availability,
                     "payload_available": "online", "payload_not_available": "offline"}]
    uid = lambda suffix: f"{topics.device_id}_ups_setup_{suffix}"
    result: dict[str, dict[str, object]] = {
        "ups_setup": {
            "platform": "sensor",
            "name": "UPS setup",
            "unique_id": uid("status"),
            "default_entity_id": "sensor.dh_pve_agent_ups_setup",
            "state_topic": f"{topic}/state",
            "value_template": "{{ value_json.state | default('unknown') }}",
            "json_attributes_topic": f"{topic}/state",
            "json_attributes_template": (
                "{{ {'ready':value_json.ready | default(false), "
                "'usb':value_json.usb | default({}), "
                "'driver':value_json.driver | default({}), "
                "'nut':value_json.nut | default({}), "
                "'primary':value_json.primary | default({}), "
                "'monitor':value_json.monitor | default({}), "
                "'shutdown':value_json.shutdown | default({}), "
                "'ups':value_json.ups | default({}), "
                "'checks':value_json.checks | default({}), "
                "'issues':value_json.issues | default([]), "
                "'actions':value_json.actions | default({}), "
                "'operation':value_json.operation | default({}), "
                "'transport':value_json.transport | default('unknown'), "
                "'configured':value_json.configured | default({}), "
                "'actual':value_json.actual | default({}), "
                "'pending':value_json.pending | default({}), "
                "'editable':value_json.editable | default([]), "
                "'repair_missing':value_json.repair_missing | default({}), "
                "'flag_repair':value_json.flag_repair | default(false)} | tojson }}"
            ),
            "availability": availability, "availability_mode": "all",
            "entity_category": "diagnostic", "icon": "mdi:shield-home",
        },
        "ups_setup_driver_select": {
            "platform": "select", "name": "UPS NUT driver",
            "unique_id": uid("driver"),
            "default_entity_id": "select.dh_pve_agent_ups_driver",
            "state_topic": f"{topic}/state",
            "value_template": "{{ value_json.driver.selected | default('Выберите драйвер') }}",
            "command_topic": f"{topic}/driver/set",
            "options": ["Выберите драйвер", *driver_options()],
            "availability": availability, "availability_mode": "all",
            "entity_category": "config", "icon": "mdi:usb",
        },
    }
    all_stages = {**STAGES, "configure": ("Apply NUT settings", "mdi:check"),
                  "configure_maintenance": ("Apply NUT settings and restart driver", "mdi:restart"),
                  "repair_driver": ("Complete missing USB driver settings", "mdi:wrench")}
    for stage, (label, icon) in all_stages.items():
        result[f"ups_setup_can_{stage}"] = {
            "platform": "binary_sensor",
            "name": f"UPS setup can {stage}",
            "unique_id": uid("can_" + stage),
            "default_entity_id": f"binary_sensor.dh_pve_agent_ups_setup_can_{stage}",
            "state_topic": f"{topic}/state",
            "value_template": (
                "{{ 'ON' if value_json.actions." + stage + " | default(false) else 'OFF' }}"
            ),
            "payload_on": "ON", "payload_off": "OFF",
            "availability": availability, "availability_mode": "all",
            "entity_category": "diagnostic",
            "entity_registry_visible_default": False,
            "icon": "mdi:check-circle-outline",
        }
        result[f"ups_setup_{stage}"] = {
            "platform": "button", "name": label,
            "unique_id": uid(stage),
            "default_entity_id": f"button.dh_pve_agent_ups_setup_{stage}",
            "command_topic": f"{topic}/{stage}",
            "payload_press": "PRESS",
            "availability": availability,
            "availability_mode": "all",
            "entity_category": "config", "icon": icon,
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
    for key, (minimum, maximum) in NUMBER_FIELDS.items():
        result[f"ups_nut_number_{key}"] = {
            "platform": "number", "name": f"NUT pending {key}",
            "unique_id": uid("pending_" + key),
            "default_entity_id": f"number.dh_pve_agent_ups_nut_{key}",
            "state_topic": state,
            "value_template": "{{ (value_json.pending | default({})).get('" + key +
                              "', (value_json.configured | default({})).get('" + key + "')) }}",
            "command_topic": f"{topic}/settings/{key}/set",
            "optimistic": False, "retain": False, "qos": 1,
            "min": minimum, "max": maximum, "step": 1, "mode": "box",
            "unit_of_measurement": "s", "entity_category": "config",
            "availability": [*availability, {
                "topic": state,
                "value_template": "{{ 'online' if '" + key + "' in (value_json.editable | default([])) else 'offline' }}",
                "payload_available": "online", "payload_not_available": "offline",
            }], "availability_mode": "all",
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
    result["ups_nut_settings_editable"] = {
        "platform": "binary_sensor", "name": "NUT settings editable",
        "unique_id": uid("nut_settings_editable"),
        "default_entity_id": "binary_sensor.dh_pve_agent_ups_nut_settings_editable",
        "state_topic": state,
        "value_template": "{{ 'ON' if value_json.editable | default([]) else 'OFF' }}",
        "payload_on": "ON", "payload_off": "OFF", "availability": availability,
        "entity_category": "diagnostic",
    }
    result["ups_nut_settings_discard"] = {
        "platform": "button", "name": "Discard NUT settings",
        "unique_id": uid("discard_settings"), "default_entity_id": "button.dh_pve_agent_ups_nut_discard",
        "command_topic": f"{topic}/discard", "payload_press": "PRESS",
        "retain": False, "availability": availability, "entity_category": "config",
    }
    return result
