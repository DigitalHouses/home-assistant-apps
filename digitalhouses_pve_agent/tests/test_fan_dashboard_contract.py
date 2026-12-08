"""Actual canonical cooling inventory and bounded percent chart."""
from pathlib import Path
import pytest
import yaml
ROOT = Path(__file__).parents[1]

@pytest.mark.parametrize("locale", ["ru", "en"])
def test_cooling_cards_use_agent_metadata_and_native_max_rpm_control(locale):
    view = yaml.safe_load((ROOT / "dashboards" / locale / "10_pve_proxmox.yaml").read_text())
    templates = [card.get("filter", {}).get("template", "")
                 for section in view["sections"] for card in section["cards"]]
    template = next(t for t in templates if "fan_numbers" in t)
    for token in ("proxmox_integration", "digitalhouses_pve_agent", "proxmox_section",
                  "cooling", "proxmox_metric", "'rpm'", "replace('_rpm', '_speed')",
                  "replace('sensor.', 'number.')", "replace('_rpm', '_max_rpm')",
                  "rpm is none", "speed is not none", "'more-info'"):
        assert token in template
    assert "button.dh_pve_agent_calibrate_fans" not in template

@pytest.mark.parametrize("locale", ["ru", "en"])
def test_percent_graph_includes_cpu_ram_swap_and_only_fan_percent(locale):
    view = yaml.safe_load((ROOT / "dashboards" / locale / "10_pve_proxmox.yaml").read_text())
    cards = [c for s in view["sections"] for c in s["cards"]]
    chart = next(c for c in cards if c.get("type") == "custom:auto-entities"
                 and c.get("card", {}).get("type") == "custom:mini-graph-card"
                 and "sensor.dh_pve_agent_fan_*_rpm_percent" in str(c.get("filter")))
    assert chart["card_param"] == "entities"
    assert chart["card"]["lower_bound"] == 0
    assert chart["card"]["upper_bound"] == 100
    assert {e["entity"] for e in chart["entities"]} == {
        "sensor.dh_pve_agent_cpu_usage", "sensor.dh_pve_agent_memory_usage",
        "sensor.dh_pve_agent_swap_usage"}
    assert all("rpm_percent" in e["entity_id"] for e in chart["filter"]["include"])
    assert "template" not in chart["filter"]


@pytest.mark.parametrize("locale", ["ru", "en"])
@pytest.mark.parametrize("rpm,color", [(None, "grey"), ("unavailable", "grey"),
                                         ("0", "red"), ("1200", "blue")])
def test_fan_telemetry_distinguishes_absence_from_measured_zero(locale, rpm, color):
    import ast
    import math
    import re
    from types import SimpleNamespace
    from jinja2 import Environment
    view = yaml.safe_load((ROOT / "dashboards" / locale / "10_pve_proxmox.yaml").read_text())
    template = next(c["filter"]["template"] for s in view["sections"] for c in s["cards"]
                    if "fan_numbers" in c.get("filter", {}).get("template", ""))
    rpm_id = "sensor.dh_pve_agent_fan_fixture_rpm"
    class States:
        sensor = [] if rpm is None else [SimpleNamespace(entity_id=rpm_id)]
        def __call__(self, key):
            return rpm if key == rpm_id else "unavailable"
    def is_number(value):
        try:
            return math.isfinite(float(value))
        except (TypeError, ValueError):
            return False
    env = Environment()
    env.filters.update(regex_findall=lambda value, pattern: re.findall(pattern, value),
                       is_number=is_number)
    attrs = {"proxmox_integration": "digitalhouses_pve_agent", "proxmox_section": "cooling",
             "proxmox_metric": "rpm", "proxmox_display_name": "Fan 1"}
    cards = ast.literal_eval(env.from_string(template).render(
        states=States(), state_attr=lambda entity, key: attrs.get(key) if entity == rpm_id else None))
    card = cards[0] if rpm is None else cards[0]["cards"][0]
    assert card["icon_color"] == color
    if rpm is None or rpm == "unavailable":
        assert "0 RPM" not in card["secondary"]
    else:
        assert f"{rpm} RPM" in card["secondary"]
