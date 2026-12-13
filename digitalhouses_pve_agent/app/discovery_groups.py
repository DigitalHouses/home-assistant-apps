from __future__ import annotations

import json
import re
from collections.abc import Mapping

from .collectors.cpu import CPU_BREAKDOWN_FIELDS
from .discovery_identity import canonicalize_component_unique_ids
from .topics import state_group_topic

_ENTITY_SEGMENT = re.compile(r"[^a-z0-9]+")
_STATE_SEGMENT = re.compile(r"[^a-z0-9_.-]+")
_KNOWN_DISK_TYPES = frozenset({"HDD", "SSD", "NVME"})


def _entity_slug(value: object) -> str:
    text = _ENTITY_SEGMENT.sub("_", str(value).lower()).strip("_")
    return re.sub(r"_+", "_", text) or "unknown"


def _state_slug(value: object) -> str:
    text = _STATE_SEGMENT.sub("_", str(value).casefold()).strip("_.-")
    return text or "unknown"


def _mapping(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def _drop_json_attribute(component: object, key: str) -> None:
    if not isinstance(component, dict):
        return
    template = component.get("json_attributes_template")
    if not isinstance(template, str):
        return
    component["json_attributes_template"] = re.sub(
        rf',"{re.escape(key)}":[^,}}]+',
        "",
        template,
    )


def _component_groups(inventory: Mapping[str, object]) -> dict[str, str]:
    groups = {
        "system": "host",
        "last_boot": "host",
        "previous_shutdown": "shutdown",
        "shutdown_history": "shutdown",
        "cpu_usage": "cpu",
        **{f"cpu_{name}": "cpu" for name in CPU_BREAKDOWN_FIELDS},
        "cpu_temperature": "cpu",
        "cpu_package_power": "cpu",
        "cpu_frequency": "cpu",
        "cpu_throttling": "cpu",
        "memory_usage": "memory",
        "swap_usage": "memory",
        "fans_status": "fans",
        "last_refresh": "diagnostics",
        "refresh": "diagnostics",
        "vms_summary": "guest/summary",
        "lxcs_summary": "guest/summary",
    }

    for subsystem in ("host", "cpu", "memory", "storage", "smart", "gpu", "fans"):
        groups[f"collector_{subsystem}"] = f"collector/{subsystem}"

    for key in tuple(inventory):
        if str(key).startswith("setting_"):
            groups[str(key)] = "diagnostics"

    for storage_id in _mapping(inventory.get("storage")):
        entity = _entity_slug(storage_id)
        groups[f"storage_{entity}_usage"] = f"storage/{_state_slug(storage_id)}"

    for disk_id in _mapping(inventory.get("smart")):
        entity = _entity_slug(disk_id)
        runtime = _state_slug(disk_id)
        prefix = f"disk_{entity}_"
        for key in (
            "health",
            "smart_problem",
            "wear",
            "power_on_hours",
            "media_errors",
            "reallocated",
            "pending",
            "uncorrectable",
            "unsafe_shutdowns",
            "data_written",
            "daily_max_temperature",
        ):
            groups[prefix + key] = f"disk/{runtime}/status"
        groups[prefix + "temperature"] = f"disk/{runtime}/telemetry"

    for gpu_id in _mapping(inventory.get("gpu")):
        entity = _entity_slug(gpu_id)
        runtime = _state_slug(gpu_id)
        groups[f"gpu_{entity}_owner"] = f"gpu/{runtime}/status"
        groups[f"gpu_{entity}_temperature"] = f"gpu/{runtime}/telemetry"

    for fan_id, raw in _mapping(inventory.get("fans")).items():
        if not isinstance(raw, Mapping):
            continue
        entity = _entity_slug(fan_id)
        group = f"fan/{_state_slug(fan_id)}"
        for suffix in (
            "speed",
            "rpm",
            "rpm_percent",
            "max_rpm_input",
        ):
            groups[f"fan_{entity}_{suffix}"] = group

    guests = _mapping(inventory.get("guests"))
    for plural, singular in (("vms", "vm"), ("lxcs", "lxc")):
        for guest_id in _mapping(guests.get(plural)):
            entity = _entity_slug(guest_id)
            groups[f"{singular}_{entity}_status"] = f"guest/{singular}/{_state_slug(guest_id)}"
            groups[f"{singular}_{entity}_shutdown"] = "shutdown"

    topology = _mapping(inventory.get("topology"))
    for assignment_id in _mapping(topology.get("assignments")):
        groups[f"passthrough_{_entity_slug(assignment_id)}"] = "topology"
    for usb_id in _mapping(topology.get("host_usb")):
        groups[f"host_usb_{_entity_slug(usb_id)}"] = "topology"

    return groups


def _route_disk_temperature_object_availability(
    components: Mapping[str, object],
    topics,
    inventory: Mapping[str, object],
) -> None:
    """Keep per-disk availability on the discrete status topic."""
    for disk_id in _mapping(inventory.get("smart")):
        entity = _entity_slug(disk_id)
        runtime = _state_slug(disk_id)
        component = components.get(f"disk_{entity}_temperature")
        if not isinstance(component, dict):
            continue
        availability = component.get("availability")
        if not isinstance(availability, list):
            continue
        status_topic = state_group_topic(topics, f"disk/{runtime}/status")
        for entry in availability:
            if not isinstance(entry, dict):
                continue
            template = entry.get("value_template")
            if (
                isinstance(template, str)
                and "subsystems.smart.data" in template
                and ".available" in template
            ):
                entry["topic"] = status_topic


def _diagnostic_components(topics) -> dict[str, dict[str, object]]:
    diagnostics = state_group_topic(topics, "diagnostics")
    availability = [
        {
            "topic": topics.availability,
            "payload_available": "online",
            "payload_not_available": "offline",
        }
    ]
    uid = lambda suffix: f"{topics.device_id}_{suffix}"
    return {
        "app_version": {
            "platform": "sensor",
            "name": "App version",
            "unique_id": uid("app_version"),
            "default_entity_id": "sensor.dh_pve_agent_version",
            "state_topic": diagnostics,
            "value_template": "{{ value_json.app_version }}",
            "availability": availability,
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "icon": "mdi:tag-outline",
        },
        "agent_started": {
            "platform": "sensor",
            "name": "Agent started",
            "unique_id": uid("agent_started"),
            "default_entity_id": "sensor.dh_pve_agent_started",
            "state_topic": diagnostics,
            "value_template": "{{ value_json.agent_started_at }}",
            "availability": availability,
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "device_class": "timestamp",
            "icon": "mdi:clock-start",
        },
        "ups_configured": {
            "platform": "binary_sensor",
            "name": "UPS configured",
            "unique_id": uid("ups_configured"),
            "default_entity_id": "binary_sensor.dh_pve_agent_ups_configured",
            "state_topic": diagnostics,
            "value_template": (
                "{{ 'ON' if value_json.ups_configured | default(false) else 'OFF' }}"
            ),
            "payload_on": "ON",
            "payload_off": "OFF",
            "availability": availability,
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "icon": "mdi:power-plug-battery-outline",
        },
        "app_profile": {
            "platform": "sensor",
            "name": "App profile",
            "unique_id": uid("app_profile"),
            "default_entity_id": "sensor.dh_pve_agent_profile",
            "state_topic": diagnostics,
            "value_template": "{{ value_json.app_profile.state | default('normal') }}",
            "availability": availability,
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "icon": "mdi:speedometer-medium",
            "json_attributes_topic": diagnostics,
            "json_attributes_template": (
                "{{ {'resources': value_json.app_profile.resources | default({}), "
                "'reason': value_json.app_profile.reason | default(none)} | tojson }}"
            ),
        },
        "last_publication": {
            "platform": "sensor",
            "name": "Last publication",
            "unique_id": uid("last_publication"),
            "default_entity_id": "sensor.dh_pve_agent_last_publication",
            "state_topic": diagnostics,
            "value_template": "{{ value_json.last_publication.timestamp | default(none) }}",
            "availability": availability,
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "device_class": "timestamp",
            "icon": "mdi:publish",
            "json_attributes_topic": diagnostics,
            "json_attributes_template": (
                "{{ {'group': value_json.last_publication.group | default(none), "
                "'reason': value_json.last_publication.reason | default(none), "
                "'profile': value_json.last_publication.profile | default(none), "
                "'group_count': value_json.last_publication.group_count | default(0)} | tojson }}"
            ),
        },
    }


def _canonical_entity_id(entity_id: object) -> object:
    if not isinstance(entity_id, str) or "." not in entity_id:
        return entity_id
    domain, object_id = entity_id.split(".", 1)
    if object_id.startswith("dh_pve_agent_"):
        return entity_id
    if object_id.startswith("dh_app_pve_"):
        object_id = "dh_pve_agent_" + object_id.removeprefix("dh_app_pve_")
    elif object_id.startswith("dh_pve_"):
        object_id = "dh_pve_agent_" + object_id.removeprefix("dh_pve_")
    return f"{domain}.{object_id}"


def _canonicalize_entity_ids(components: Mapping[str, object]) -> None:
    for component in components.values():
        if not isinstance(component, dict):
            continue
        if "default_entity_id" in component:
            component["default_entity_id"] = _canonical_entity_id(
                component["default_entity_id"]
            )


def _rename_storage_percent_used(
    components: dict[str, object],
    topics,
    inventory: Mapping[str, object],
) -> None:
    for storage_id in _mapping(inventory.get("storage")):
        slug = _entity_slug(storage_id)
        old_key = f"storage_{slug}_usage"
        new_key = f"storage_{slug}_percent_used"
        component = components.pop(old_key, None)
        if not isinstance(component, dict):
            continue
        component["name"] = f"Storage {storage_id} percent used"
        component["unique_id"] = f"{topics.device_id}_{new_key}"
        component["default_entity_id"] = f"sensor.dh_pve_agent_storage_{slug}_percent_used"
        components[new_key] = component


def _problem_binary(
    topics,
    *,
    key: str,
    problem_id: str,
    name: str,
    entity_id: str,
) -> dict[str, object]:
    return {
        "platform": "binary_sensor",
        "name": name,
        "unique_id": f"{topics.device_id}_{key}",
        "default_entity_id": entity_id,
        "state_topic": f"{topics.base}/problems/{problem_id}/state",
        "payload_on": "ON",
        "payload_off": "OFF",
        "availability": [
            {
                "topic": topics.availability,
                "payload_available": "online",
                "payload_not_available": "offline",
            }
        ],
        "availability_mode": "all",
        "device_class": "problem",
        "entity_category": "diagnostic",
    }


def _problem_components(
    topics,
    inventory: Mapping[str, object],
) -> dict[str, dict[str, object]]:
    result = {
        "agent_cpu_overload": _problem_binary(
            topics,
            key="agent_cpu_overload",
            problem_id="agent_cpu_overload",
            name="PVE Agent CPU overload",
            entity_id="binary_sensor.dh_pve_agent_cpu_overload",
        ),
        "cpu_temperature_problem": _problem_binary(
            topics,
            key="cpu_temperature_problem",
            problem_id="cpu_temperature",
            name="CPU temperature problem",
            entity_id="binary_sensor.dh_pve_agent_cpu_temperature_problem",
        ),
        "cpu_throttling_problem": _problem_binary(
            topics,
            key="cpu_throttling_problem",
            problem_id="cpu_throttling",
            name="CPU throttling problem",
            entity_id="binary_sensor.dh_pve_agent_cpu_throttling_problem",
        ),
    }

    for storage_id in _mapping(inventory.get("storage")):
        slug = _entity_slug(storage_id)
        key = f"storage_{slug}_percent_used_problem"
        result[key] = _problem_binary(
            topics,
            key=key,
            problem_id=f"storage_{slug}_percent_used",
            name=f"Storage {storage_id} percent used problem",
            entity_id=f"binary_sensor.dh_pve_agent_storage_{slug}_percent_used_problem",
        )

    for disk_id, raw in _mapping(inventory.get("smart")).items():
        slug = _entity_slug(disk_id)
        smart_key = f"disk_{slug}_smart_problem"
        result[smart_key] = _problem_binary(
            topics,
            key=smart_key,
            problem_id=f"disk_{slug}_smart",
            name=f"SMART {disk_id} problem",
            entity_id=f"binary_sensor.dh_pve_agent_disk_{slug}_smart_problem",
        )
        result[smart_key]["availability"].append({
            "topic": state_group_topic(topics, f"disk/{_state_slug(disk_id)}/status"),
            "value_template": "{{ 'online' if value_json.subsystems.smart.data.get("
                              + json.dumps(str(disk_id)) + ", {}).get('smart_problem') is boolean else 'offline' }}",
            "payload_available": "online", "payload_not_available": "offline",
        })
        item = _mapping(raw)
        disk_type = str(item.get("disk_type") or "").strip().upper()
        if disk_type in _KNOWN_DISK_TYPES:
            temperature_key = f"disk_{slug}_temperature_problem"
            result[temperature_key] = _problem_binary(
                topics,
                key=temperature_key,
                problem_id=f"disk_{slug}_temperature",
                name=f"Disk {disk_id} temperature problem",
                entity_id=f"binary_sensor.dh_pve_agent_disk_{slug}_temperature_problem",
            )

    for gpu_id in _mapping(inventory.get("gpu")):
        slug = _entity_slug(gpu_id)
        key = f"gpu_{slug}_temperature_problem"
        result[key] = _problem_binary(
            topics,
            key=key,
            problem_id=f"gpu_{slug}_temperature",
            name=f"GPU {gpu_id} temperature problem",
            entity_id=f"binary_sensor.dh_pve_agent_gpu_{slug}_temperature_problem",
        )

    for fan_id, raw in _mapping(inventory.get("fans")).items():
        if not isinstance(raw, Mapping):
            continue
        slug = _entity_slug(fan_id)
        key = f"fan_{slug}_control_restore_problem"
        result[key] = _problem_binary(
            topics,
            key=key,
            problem_id=f"fan_{slug}_control_restore",
            name=f"Fan {fan_id} control restore problem",
            entity_id=f"binary_sensor.dh_pve_agent_fan_{slug}_control_restore_problem",
        )

    return result


def _problem_summary_components(topics) -> dict[str, dict[str, object]]:
    availability = [
        {
            "topic": topics.availability,
            "payload_available": "online",
            "payload_not_available": "offline",
        }
    ]
    return {
        "problems": {
            "platform": "sensor",
            "name": "Problems",
            "unique_id": f"{topics.device_id}_problems",
            "default_entity_id": "sensor.dh_pve_agent_problems",
            "state_topic": f"{topics.base}/problems/aggregate",
            "availability": availability,
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "icon": "mdi:alert-circle-outline",
            "json_attributes_topic": f"{topics.base}/problems/presentation",
            "json_attributes_template": "{{ value_json | tojson }}",
        },
        "nfs_problems": {
            "platform": "sensor",
            "name": "NFS problems",
            "unique_id": f"{topics.device_id}_nfs_problems",
            "default_entity_id": "sensor.dh_pve_agent_nfs_problems",
            "state_topic": f"{topics.base}/nfs/diagnostics",
            "value_template": "{{ value_json.active | default({}, true) | count }}",
            "json_attributes_topic": f"{topics.base}/nfs/diagnostics",
            "json_attributes_template": "{{ value_json | tojson }}",
            "availability": availability,
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "icon": "mdi:nas",
        },
        "storage_diagnostics": {
            "platform": "sensor",
            "name": "Storage diagnostics",
            "unique_id": f"{topics.device_id}_storage_diagnostics",
            "default_entity_id": "sensor.dh_pve_agent_storage_diagnostics",
            "state_topic": state_group_topic(topics, "subsystem/storage_diagnostics"),
            "value_template": "{{ value_json.subsystems.storage_diagnostics.data.status | default('UNKNOWN', true) }}",
            "json_attributes_topic": state_group_topic(topics, "subsystem/storage_diagnostics"),
            "json_attributes_template": "{{ value_json.subsystems.storage_diagnostics.data | default({}, true) | tojson }}",
            "availability": availability,
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "icon": "mdi:database-alert-outline",
        },
        "diagnostic_event": {
            "platform": "event",
            "name": "Diagnostic",
            "unique_id": f"{topics.device_id}_diagnostic",
            "default_entity_id": "event.dh_pve_agent_diagnostic",
            "state_topic": topics.diagnostic_event,
            "event_types": [
                "cpu_temperature_high",
                "cpu_temperature_normal",
                "cpu_throttling_started",
                "cpu_throttling_cleared",
                "storage_usage_high",
                "storage_usage_normal",
                "storage_nfs_unavailable",
                "storage_nfs_restored",
                "disk_temperature_high",
                "disk_temperature_normal",
                "gpu_temperature_high",
                "gpu_temperature_normal",
                "fan_control_restore_failed",
                "fan_control_restored",
                "disk_smart_failed",
                "disk_smart_restored",
                "disk_unsafe_shutdowns_increased",
                "agent_cpu_overload_started",
                "agent_cpu_overload_cleared",
                "disk_wearout_increased",
                "storage_diagnostic",
                "host_oom_detected",
                "lxc_oom_detected",
                "memory_pressure_started",
                "memory_pressure_cleared",
            ],
            "qos": 1,
            "availability": availability,
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "icon": "mdi:alert-decagram-outline",
        },
    }


def _memory_diagnostic_components(topics) -> dict[str, dict[str, object]]:
    topic = f"{topics.base}/memory/diagnostics"
    return {
        "memory_history": {
            "platform": "sensor",
            "name": "Memory events (30 days)",
            "unique_id": f"{topics.device_id}_memory_history",
            "default_entity_id": "sensor.dh_pve_agent_memory_history",
            "state_topic": topic,
            "value_template": "{{ value_json.count | default('unknown') }}",
            "json_attributes_topic": topic,
            "json_attributes_template": "{{ value_json | tojson }}",
            "availability": [{
                "topic": topics.availability,
                "payload_available": "online",
                "payload_not_available": "offline",
            }],
            "availability_mode": "all",
            "entity_category": "diagnostic",
            "icon": "mdi:memory",
        },
    }


def route_pve_discovery_groups(
    payload: dict[str, object],
    topics,
    *,
    inventory: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """Route PVE Discovery and expose the canonical ready-state contract."""
    raw_components = payload.get("components")
    if not isinstance(raw_components, dict):
        return payload
    components = raw_components
    inventory = inventory or {}
    groups = _component_groups(inventory)

    for key, component in components.items():
        if key.startswith("setting_"):
            groups[key] = "diagnostics"
        group = groups.get(key)
        if group is None or not isinstance(component, dict):
            continue
        group_topic = state_group_topic(topics, group)
        if component.get("state_topic") == topics.state:
            component["state_topic"] = group_topic
        if component.get("json_attributes_topic") == topics.state:
            component["json_attributes_topic"] = group_topic
        availability = component.get("availability")
        if isinstance(availability, list):
            for entry in availability:
                if isinstance(entry, dict) and entry.get("topic") == topics.state:
                    entry["topic"] = group_topic

    _route_disk_temperature_object_availability(components, topics, inventory)

    _drop_json_attribute(components.get("memory_usage"), "used_gib")
    for key, component in tuple(components.items()):
        if key.startswith("storage_") and key.endswith("_usage"):
            # used_gib is the Python-produced companion to usage_percent.
            # It shares the same adaptive publication window and lets HA show
            # occupied/total capacity without deriving bytes in Lovelace.
            _drop_json_attribute(component, "status")

    # Raw collector-derived problem binaries are superseded by the App-owned
    # retained problem contract. Keep telemetry/health entities, not duplicate
    # decision logic in Home Assistant Discovery templates.
    components.pop("cpu_throttling", None)

    _rename_storage_percent_used(components, topics, inventory)
    _canonicalize_entity_ids(components)
    components.update(_diagnostic_components(topics))
    components.update(_problem_components(topics, inventory))
    components.update(_problem_summary_components(topics))
    components.update(_memory_diagnostic_components(topics))
    canonicalize_component_unique_ids(components)
    return payload
