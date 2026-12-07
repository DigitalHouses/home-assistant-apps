"""Canonical readiness display: backend facts, no reconstructed decision."""
from pathlib import Path
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]

@pytest.mark.parametrize("locale", ["ru", "en"])
def test_shutdown_readiness_uses_backend_budget_and_sequence(locale):
    view = yaml.safe_load((ROOT / "dashboards" / locale / "11_pve_ups.yaml").read_text())
    cards = [card for section in view["sections"] for card in section["cards"]]
    matches = [card["content"] for card in cards if card.get("type") == "markdown"
               and "shutdown_sequence" in card.get("content", "")
               and "sensor.dh_pve_agent_ups_shutdown_readiness" in card["content"]]
    assert len(matches) == 1
    text = matches[0]
    for entity in ("sensor.dh_pve_agent_ups_guest_shutdown_budget",
                   "sensor.dh_pve_agent_ups_shutdown_budget",
                   "sensor.dh_pve_agent_ups_shutdown_readiness"):
        assert entity in text
    for name in ("running_guests", "shutdown_sequence", "nut_unavailable",
                 "shutdown_policy_unavailable", "shutdown_policy_not_enabled",
                 "nut_role_not_primary", "nut_monitor_not_active", "shutdown_disabled",
                 "power_restore_delay_unreadable", "previous_host_shutdown_unclean",
                 "near_timeout", ":timeout", ":forced", "UPS_SHUTDOWN_SETUP.md"):
        assert name in text
    for forbidden in ("states.sensor", "states.binary_sensor", "custom:auto-entities",
                      "proxmox_metric", "{{ issue }}", ".dh_app_pve_"):
        assert forbidden not in text
