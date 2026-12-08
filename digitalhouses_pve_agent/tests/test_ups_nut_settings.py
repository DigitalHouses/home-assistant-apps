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


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_additive_dashboard_renders_values_and_requires_confirmation(lang):
    import yaml
    from jinja2 import Environment
    root = Path(__file__).resolve().parents[1]
    text = (root / "dashboards" / lang / "11_pve_ups.yaml").read_text()
    card = yaml.safe_load(text.split("# BEGIN NUT CONFIGURATION\n", 1)[1].split("# END NUT CONFIGURATION", 1)[0])[0]
    assert card["conditions"][0]["entity"] == "binary_sensor.dh_pve_agent_ups_nut_settings_available"
    table, edit = card["card"]["cards"]
    attrs = {"configured": {"offdelay": 60, "ondelay": 120, "finaldelay": 0}, "actual": {"offdelay": 60}, "pending": {"offdelay": 90}}
    rendered = Environment().from_string(table["content"]).render(state_attr=lambda _, key: attrs.get(key))
    assert "60" in rendered and "120" in rendered and "| 0 |" in rendered and "Undefined" not in rendered
    _, apply, maintenance, repair, _ = edit["card"]["cards"]
    assert repair["card"]["tap_action"]["confirmation"]["text"]
    assert apply["card"]["tap_action"]["confirmation"]["text"]
    assert maintenance["card"]["tap_action"]["confirmation"]["text"]


def test_legacy_usb_repair_preserves_existing_values_and_never_guesses_apc_delays():
    from app.ups_nut_settings import missing_usb_settings, append_missing_usb_settings
    base = '[ups]\n driver = usbhid-ups\n port = auto\n offdelay = 120\n ondelay = 180\n'
    device = {"vid": "0764", "pid": "0601", "serial": "TEST.001"}
    additions = missing_usb_settings(base, "ups", device)
    assert additions == {"vendorid": "0764", "productid": "0601", "serial": "TEST[.]001"}
    assert append_missing_usb_settings(base, additions).startswith(base)
    apc = {**device, "vid": "051d"}
    with pytest.raises(NutSettingsError, match="explicitly"):
        missing_usb_settings(base.split(" offdelay")[0], "ups", apc)
    assert missing_usb_settings(base, "ups", apc) == {**additions, "vendorid": "051d"}
