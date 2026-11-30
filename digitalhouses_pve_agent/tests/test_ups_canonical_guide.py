"""Verify the additive canonical guided setup and its safe UI contract."""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SENSOR = "sensor.dh_pve_agent_ups_setup"


def cards(locale):
    yaml = pytest.importorskip("yaml")
    path = ROOT / "dashboards" / locale / "11_pve_ups.yaml"
    block = path.read_text().split("# BEGIN UPS GUIDED SETUP\n", 1)[1].split("# END UPS GUIDED SETUP", 1)[0]
    return yaml.safe_load(block)


def walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


@pytest.mark.parametrize("locale", ["ru", "en"])
def test_canonical_guide_uses_only_discovered_stage_actions(locale):
    from app.discovery_ups_setup import STAGES, components
    from types import SimpleNamespace

    _, summary, blocked = cards(locale)
    assert summary["entity"] == SENSOR
    assert blocked["conditions"] == [{"condition": "state", "entity": SENSOR, "state": "blocked"}]
    discovery = components(SimpleNamespace(base="test", availability="test/availability", device_id="test"))
    ids = {c["default_entity_id"] for c in discovery.values()}
    actions = []
    for node in walk(blocked["card"]):
        if node.get("type") != "conditional":
            continue
        children = list(walk(node["card"]))
        taps = [n for n in children if n.get("perform_action") == "button.press"]
        if not taps:
            continue
        assert len(taps) == 1
        target = taps[0]["target"]["entity_id"]
        stage = target.removeprefix("button.dh_pve_agent_ups_setup_")
        assert stage in STAGES
        assert target in ids
        capability = "binary_sensor.dh_pve_agent_ups_setup_can_" + stage
        assert capability in ids
        assert node["conditions"] == [{"condition": "state", "entity": capability, "state": "on"}]
        if stage == "activate":
            assert taps[0]["confirmation"]["text"]
        actions.append(stage)
    assert actions == list(STAGES)
    # All other actions are read-only or non-clickable.
    assert {n["action"] for n in walk(blocked) if "action" in n} <= {"none", "more-info", "perform-action"}
    selector = [n for n in walk(blocked) if n.get("type") == "conditional" and n["card"].get("type") == "entities"]
    assert len(selector) == 1
    assert selector[0]["conditions"][0]["entity"] == "binary_sensor.dh_pve_agent_ups_setup_can_driver"
    assert selector[0]["card"]["entities"][0]["entity"] in ids


@pytest.mark.parametrize("locale", ["ru", "en"])
def test_templates_render_unknown_external_busy_and_ready(locale):
    jinja2 = pytest.importorskip("jinja2")
    _, summary, blocked = cards(locale)
    env = jinja2.Environment()
    # HA's int filter accepts the same default as Jinja's built-in.
    scenarios = [
        ("unknown", {}),
        ("unavailable", {}),
        ("blocked", {"transport": "external", "issues": ["preflight reason"], "operation": {"state": "error", "stage": "monitor", "message": "specific error"}}),
        ("blocked", {"transport": "usb", "usb": {"detected": False, "count": 2}, "operation": {"state": "running", "stage": "install"}}),
        ("ready", {"transport": "external", "driver": {"reported": "snmp-ups", "responding": True}, "nut": {"installed": True, "server": "active"}, "primary": {"ready": True}, "monitor": {"ready": True, "service": "active"}, "shutdown": {"ready": True}}),
    ]
    for state, attrs in scenarios:
        def render(text):
            return env.from_string(text).render(states=lambda _: state, state_attr=lambda _, key: attrs.get(key))
        for node in walk([summary, blocked]):
            for text in node.values():
                if isinstance(text, str) and ("{{" in text or "{%" in text):
                    rendered = render(text)
                    assert "Undefined" not in rendered
        assert render(summary["icon_color"]) in {"green", "orange", "grey"}
        if state == "ready":
            assert render(summary["icon_color"]) == "green"
        elif state == "blocked":
            assert render(summary["icon_color"]) == "orange"
        else:
            assert render(summary["icon_color"]) == "grey"
        if attrs.get("issues"):
            markdown = next(n["content"] for n in walk(blocked) if n.get("type") == "markdown")
            assert "preflight reason" in render(markdown)
            assert "specific error" in render(summary["secondary"])
            assert "SNMP" in render(blocked["card"]["cards"][0]["secondary"])
