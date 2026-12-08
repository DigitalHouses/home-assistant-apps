"""Current published Proxmox views."""
from pathlib import Path
import re

import pytest
import yaml
from jinja2 import Environment

ROOT = Path(__file__).parents[1]


def _cards(view):
    for section in view["sections"]:
        yield from section["cards"]


def _nested(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _nested(child)
    elif isinstance(value, list):
        for child in value:
            yield from _nested(child)


def _view(locale):
    return yaml.safe_load(
        (ROOT / "dashboards" / locale / "10_pve_proxmox.yaml").read_text(encoding="utf-8")
    )


@pytest.mark.parametrize("locale", ["ru", "en"])
def test_proxmox_view_keeps_host_metrics_and_threshold_controls(locale):
    view = _view(locale)
    entities = {item.get("entity") for item in _nested(view)
                if isinstance(item.get("entity"), str)}
    for suffix in ("system", "last_boot", "started", "cpu_usage",
                   "cpu_temperature", "cpu_frequency", "memory_usage", "swap_usage"):
        assert f"sensor.dh_pve_agent_{suffix}" in entities
    for suffix in ("storage_percent_used", "cpu_temperature", "hdd_temperature",
                   "ssd_temperature", "nvme_temperature", "gpu_temperature"):
        assert f"number.dh_pve_agent_{suffix}_threshold" in entities


@pytest.mark.parametrize("locale", ["ru", "en"])
def test_proxmox_view_manual_operations_use_agent_card_and_confirm_risky_actions(locale):
    view = _view(locale)
    operations = [
        item for item in _nested(view)
        if item.get("perform_action") == "button.press"
    ]
    targets = {
        item.get("target", {}).get("entity_id"): item
        for item in operations if isinstance(item.get("target", {}).get("entity_id"), str)
    }
    for suffix in ("refresh", "check_updates", "update", "restart_agent"):
        target = targets[f"button.dh_pve_agent_{suffix}"]
        assert target["action"] == "perform-action"
        if suffix in ("update", "restart_agent"):
            assert target["confirmation"]["text"]
    operation_cards = [
        item for item in _nested(view)
        if item.get("type") == "custom:button-card"
        and "sensor.dh_pve_agent_card" in item.get("label", "")
    ]
    assert len(operation_cards) == 1
    card = operation_cards[0]
    assert "sensor.dh_pve_agent_version" in card["name"]
    for state in ("running", "error", "success"):
        assert f"item.state === '{state}'" in card["label"]


@pytest.mark.parametrize("locale", ["ru", "en"])
@pytest.mark.parametrize("state,active,color", [
    ("unavailable", [], "grey"),
    ("0", [], "green"),
    ("1", [{"problem_id": "cpu_temperature", "object_name": "Fixture CPU"}], "red"),
])
def test_proxmox_problem_summary_uses_reported_agent_state(locale, state, active, color):
    view = _view(locale)
    first = next(card for card in _cards(view) if card.get("type") != "heading")
    assert first["entity"] == "sensor.dh_pve_agent_problems"
    context = {
        "entity": first["entity"],
        "states": lambda entity: state,
        "state_attr": lambda entity, attr: active if attr == "active" else None,
    }
    env = Environment()
    assert env.from_string(first["icon_color"]).render(**context).strip() == color
    if active:
        assert "Fixture CPU" in env.from_string(first["secondary"]).render(**context)


@pytest.mark.parametrize("relative", [
    "dashboards/ru/10_pve_proxmox.yaml",
    "dashboards/en/10_pve_proxmox.yaml",
])
def test_hardware_inventory_uses_installed_ram_not_operating_system_total(relative):
    view = yaml.safe_load((ROOT / relative).read_text(encoding="utf-8"))
    card = next(card for card in _cards(view) if card.get("entity") == "sensor.dh_pve_agent_system")
    assert "state_attr(entity, 'memory_installed_gib')" in card["secondary"]
    assert "state_attr('sensor.dh_pve_agent_memory_usage', 'total_gib')" not in card["secondary"]


@pytest.mark.parametrize("locale", ["ru", "en"])
def test_proxmox_view_dynamic_inventory_uses_agent_metadata(locale):
    # Inventory remains dynamic; don't freeze a card type/count or layout.
    source = (ROOT / "dashboards" / locale / "10_pve_proxmox.yaml").read_text(encoding="utf-8")
    for section in ("guests", "disk", "storage"):
        assert re.search(r"state_attr\([^,\n]+,\s*'proxmox_section'\)\s*==\s*'" + section + "'", source)
    for entity in ("sensor.dh_pve_agent_vms", "sensor.dh_pve_agent_lxcs"):
        assert entity in source
    assert "proxmox_subject" in source and "proxmox_sort_key" in source


@pytest.mark.parametrize("locale", ["ru", "en"])
def test_proxmox_view_has_no_retired_entity_ids(locale):
    source = (ROOT / "dashboards" / locale / "10_pve_proxmox.yaml").read_text(encoding="utf-8")
    assert not re.search(r"\.(?:dh_app_pve_|dh_pve_(?!agent_)|digitalhouses_proxmox_)", source)
    assert "input_number." not in source


@pytest.mark.parametrize("locale", ["ru", "en"])
@pytest.mark.parametrize("health,available,smart,temp_problem,expected_color,expected_text", [
    ("TELEMETRY_UNAVAILABLE", False, "off", "off", "grey", "unavailable"),
    ("unknown", None, "off", "off", "grey", "unavailable"),
    ("unavailable", None, "off", "off", "grey", "unavailable"),
    ("UNKNOWN", True, "off", "off", "grey", "unavailable"),
    ("HEALTHY", False, "off", "off", "grey", "unavailable"),
    ("TELEMETRY_UNAVAILABLE", False, "on", "off", "red", "unavailable"),
    ("TELEMETRY_UNAVAILABLE", False, "off", "on", "red", "unavailable"),
    ("HEALTHY", True, "off", "off", "blue", "no_fault"),
    ("HEALTHY", True, "unknown", "off", "grey", "no_data"),
    ("HEALTHY", True, "on", "off", "red", "error"),
    ("WARNING", True, "off", "off", "orange", "WARNING"),
    ("WARNING", True, "unknown", "off", "orange", "WARNING"),
    ("CRITICAL", True, "off", "off", "red", "CRITICAL"),
])
def test_disk_card_does_not_confuse_missing_smart_with_healthy(
        locale, health, available, smart, temp_problem, expected_color, expected_text):
    from types import SimpleNamespace
    import ast

    template = next(card["filter"]["template"] for card in _cards(_view(locale))
                    if "smart_problem" in card.get("filter", {}).get("template", "")
                    and "capacity_bytes" in card["filter"]["template"])
    prefix = "sensor.dh_pve_agent_disk_fixture"
    health_id = prefix + "_health"
    smart_id = prefix.replace("sensor.", "binary_sensor.") + "_smart_problem"
    temp_problem_id = prefix.replace("sensor.", "binary_sensor.") + "_temperature_problem"
    class States:
        sensor = [SimpleNamespace(entity_id=health_id)]
        def __call__(self, key):
            return {health_id: health, smart_id: smart, temp_problem_id: temp_problem,
                    prefix + "_temperature": "35"}.get(key, "unavailable")
    states = States()
    metadata = {"proxmox_integration": "digitalhouses_pve_agent",
                "proxmox_section": "disk", "proxmox_subject": "disk",
                "proxmox_metric": "health", "telemetry_available": available,
                "proxmox_display_name": "Fixture disk", "disk_type": "SSD"}
    rendered = Environment().from_string(template).render(
        states=states, state_attr=lambda entity, key: metadata.get(key) if entity == health_id else None,
        is_state=lambda entity, value: states(entity) == value,
    )
    card, = ast.literal_eval(rendered)
    assert card["primary"] == "Fixture disk"
    assert card["icon_color"] == expected_color
    labels = {
        "unavailable": ("телеметрия недоступна", "telemetry unavailable"),
        "no_fault": ("нет активной ошибки", "no active fault"),
        "no_data": ("нет данных", "no data"),
        "error": ("ERROR", "ERROR"),
        "WARNING": ("WARNING", "WARNING"),
        "CRITICAL": ("CRITICAL", "CRITICAL"),
    }
    assert labels[expected_text][locale == "en"] in card["secondary"]
    assert "SMART: OK" not in card["secondary"]
    if smart == "on":
        assert "SMART: ERROR" in card["secondary"]
    if temp_problem == "on":
        assert ("ПЕРЕГРЕВ" if locale == "ru" else "OVERHEATING") in card["secondary"]
