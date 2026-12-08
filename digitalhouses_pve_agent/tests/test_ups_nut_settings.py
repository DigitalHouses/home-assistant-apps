from pathlib import Path
from types import SimpleNamespace

import pytest

from app.ups_nut_settings import (
    NUMBER_FIELDS, READ_ONLY_FIELDS, NutSettingsError, configured_values,
    edit_files, parse_number, validate_changes,
)
from app.discovery_ups_setup import components


def test_projection_reads_explicit_values_not_native_defaults_or_secrets():
    files = {
        "ups.conf": '# comment\n[ups]\n driver = "usbhid-ups"\n port = auto\n offdelay = 90\n',
        "upsmon.conf": 'MONITOR ups@localhost 1 user secret primary\nFINALDELAY 0\nHOSTSYNC 120\n',
        "nut.conf": "MODE=standalone\n",
    }
    values = configured_values(files, "ups")
    assert values["offdelay"] == 90 and values["ondelay"] is None
    assert values["finaldelay"] == 0 and values["powerdownflag"] is None
    assert values["role"] == "PRIMARY" and values["monitor_ups"] == "ups@localhost"
    assert "secret" not in str(values)
    updated = edit_files(files, "ups", {"ondelay": 180, "hostsync": 90})
    assert updated["ups.conf"] == files["ups.conf"] + "    ondelay = 180\n"
    assert "MONITOR ups@localhost 1 user secret primary" in updated["upsmon.conf"]
    assert "HOSTSYNC 90" in updated["upsmon.conf"]


@pytest.mark.parametrize("key,value", [("offdelay","60.0"),("ondelay","120"),("finaldelay","0")])
def test_ha_integral_number_payload(key,value):
    assert parse_number(key,value) == int(float(value))


@pytest.mark.parametrize("key,value", [("offdelay","nan"),("ondelay","120.5"),("hostsync","999"),("powerdownflag","1"),("minsupplies","2"),("offdelay","1e2")])
def test_reject_unallowlisted_or_invalid_number_payloads(key,value):
    with pytest.raises(NutSettingsError):
        parse_number(key,value)


def test_discovery_has_configured_sensors_and_nonoptimistic_pending_numbers():
    result = components(SimpleNamespace(base="test", availability="test/availability", device_id="test"))
    for key in (*READ_ONLY_FIELDS, *NUMBER_FIELDS):
        entity = result["ups_nut_configured_" + key]
        assert entity["state_topic"] == "test/ups/setup/state"
        assert "command_topic" not in entity
        assert "configured" in entity["value_template"]
    for key in NUMBER_FIELDS:
        entity = result["ups_nut_number_" + key]
        assert entity["optimistic"] is False and entity["retain"] is False
        assert entity["command_topic"] == f"test/ups/setup/settings/{key}/set"
        assert "pending" in entity["value_template"]
        assert entity["availability_mode"] == "all"
        assert entity["mode"] == "box"


@pytest.mark.parametrize("monitor,role,target", [
    ("", None, None),
    ("MONITOR ups@localhost 1 user secret primary", "PRIMARY", "ups@localhost"),
    ("MONITOR ups@127.0.0.1 1 user secret secondary", "SECONDARY", "ups@127.0.0.1"),
    ("MONITOR ups@localhost 1 user secret master", "MASTER", "ups@localhost"),
    ("MONITOR other@localhost 1 user secret primary", None, None),
    ("MONITOR ups@localhost 1 user secret primary\nMONITOR other@localhost 1 user secret secondary", None, None),
])
def test_role_and_monitor_target_come_only_from_unambiguous_config(monitor, role, target):
    files = {"ups.conf": "[ups]\n driver = usbhid-ups\n", "upsmon.conf": monitor, "nut.conf": ""}
    actual = configured_values(files, "ups")
    assert actual["role"] == role
    assert actual["monitor_ups"] == target
    assert "secret" not in str(actual)


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_additive_dashboard_uses_native_entities_and_safe_action_rows(lang):
    import yaml
    from jinja2 import Environment
    root = Path(__file__).resolve().parents[1]
    text = (root / "dashboards" / lang / "11_pve_ups.yaml").read_text()
    card = yaml.safe_load(text.split("# BEGIN NUT CONFIGURATION\n", 1)[1].split("# END NUT CONFIGURATION", 1)[0])[0]
    assert card["conditions"][0]["entity"] == "binary_sensor.dh_pve_agent_ups_nut_settings_available"
    form, status = card["card"]["cards"]
    assert form["type"] == "entities" and not form["show_header_toggle"]
    assert [row["label"] for row in form["entities"] if row.get("type") == "section"] == ["Driver · ups.conf", "Monitor · upsmon.conf"]
    discovery = components(SimpleNamespace(base="test", availability="test/availability", device_id="test"))
    ids = {entry["default_entity_id"] for entry in discovery.values()}
    rows = form["entities"]
    for row in rows:
        item = row.get("row", row)
        if "entity" in item:
            assert item["entity"] in ids
        for condition in row.get("conditions", []):
            assert condition["entity"] in ids
        if item.get("type") == "button":
            assert item["tap_action"]["target"]["entity_id"] in ids
    for key in READ_ONLY_FIELDS:
        assert any(r.get("entity") == "sensor.dh_pve_agent_ups_nut_" + key for r in rows)
    for key in NUMBER_FIELDS:
        entity = "number.dh_pve_agent_ups_nut_" + key
        numeric = next(r for r in rows if r.get("row", {}).get("entity") == entity)
        fallback = next(r for r in rows if r.get("row", {}).get("entity") == "sensor.dh_pve_agent_ups_nut_" + key)
        assert numeric["conditions"] == [{"condition": "state", "entity": entity, "state_not": "unavailable"}]
        assert fallback["conditions"] == [{"condition": "state", "entity": entity, "state": "unavailable"}]
    applies = [r for r in rows if r.get("row", {}).get("action_name") == "Apply"]
    assert len(applies) == 2
    assert {r["conditions"][0]["entity"] for r in applies} == {
        "binary_sensor.dh_pve_agent_ups_setup_can_configure",
        "binary_sensor.dh_pve_agent_ups_setup_can_configure_maintenance"}
    assert all(r["row"]["tap_action"]["confirmation"]["text"] for r in applies)
    assert sum(r.get("row", {}).get("action_name") == "Discard" for r in rows) == 1
    attrs = {"configured": {"offdelay": 60, "ondelay": 120, "finaldelay": 5},
             "actual": {"offdelay": 20}, "pending": {"offdelay": 120, "finaldelay": 0}}
    rendered = Environment().from_string(status["content"]).render(state_attr=lambda _, key: attrs.get(key))
    assert "60 → **120**" in rendered and "5 → **0**" in rendered
    assert "20 s" in rendered and "Undefined" not in rendered
    attrs = {"configured": {}, "actual": {}, "pending": {"ondelay": 120}}
    rendered = Environment().from_string(status["content"]).render(state_attr=lambda _, key: attrs.get(key))
    assert ("не задано" if lang == "ru" else "not configured") in rendered
    assert "120" in rendered
