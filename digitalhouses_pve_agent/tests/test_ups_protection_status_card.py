"""Actual canonical UPS health and PVE protection cards render independently."""
from pathlib import Path
import pytest
import yaml
from jinja2 import Environment

ROOT = Path(__file__).parents[1]

@pytest.mark.parametrize("locale", ["ru", "en"])
def test_ups_health_and_pve_protection_use_independent_agent_states(locale):
    view = yaml.safe_load((ROOT / "dashboards" / locale / "11_pve_ups.yaml").read_text())
    cards = [card for section in view["sections"] for card in section["cards"]]
    health = next(card for card in cards if card.get("entity") == "sensor.dh_pve_agent_ups_problems"
                  and card.get("type") == "custom:mushroom-template-card")
    protection = next(card for card in cards if card.get("entity") == "sensor.dh_pve_agent_ups_setup"
                      and card.get("type") == "custom:mushroom-template-card")
    env = Environment()
    env.filters["is_number"] = lambda value: str(value).isdigit()
    for setup, color in (("ready", "green"), ("blocked", "orange"), ("unknown", "grey")):
        data = {"sensor.dh_pve_agent_ups_setup": setup,
                "sensor.dh_pve_agent_ups_problems": "0",
                "binary_sensor.dh_pve_agent_ups_available": "on"}
        states = lambda entity: data.get(entity, "unknown")
        assert env.from_string(health["icon_color"]).render(entity=health["entity"], states=states).strip() == "green"
        assert env.from_string(protection["icon_color"]).render(states=states).strip() == color
    for card in (health, protection):
        assert card["tap_action"]["action"] == "more-info"
        assert "states.sensor" not in str(card)
