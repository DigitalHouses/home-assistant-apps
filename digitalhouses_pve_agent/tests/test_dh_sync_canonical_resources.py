"""Current published PVE resources, independently checked against Sync 0.6.0."""
from pathlib import Path
import re

import pytest
import yaml

PRODUCT = Path(__file__).resolve().parents[1]
VIEWS = {
    "10_pve_proxmox.yaml": "dh_pve_agent",
    "11_pve_ups.yaml": "dh_pve_agent_ups",
}
ENTITY = re.compile(
    r"\b(?:sensor|binary_sensor|number|button|switch|select|input_boolean|"
    r"input_number|input_select|input_datetime|script|automation|event)\.[a-z0-9_]+"
)
STRUCTURE = re.compile(
    r"^\s*(?:- )?(?:type|entity|entity_id|action|service|path|condition|"
    r"visibility|tap_action|hold_action|double_tap_action|target|grid_options|"
    r"columns|rows|state|operator|above|below|icon|icon_color):.*$", re.MULTILINE,
)


def _view(locale, filename):
    source = (PRODUCT / "dashboards" / locale / filename).read_text(encoding="utf-8")
    return source, yaml.safe_load(source)


@pytest.mark.parametrize("locale", ["ru", "en"])
def test_canonical_views_are_standalone_portable_and_keep_stable_paths(locale):
    folder = PRODUCT / "dashboards" / locale
    assert {p.name for p in folder.glob("*.yaml")} == set(VIEWS)
    for filename, path in VIEWS.items():
        source, view = _view(locale, filename)
        assert view["path"] == path
        assert isinstance(view["title"], str) and view["title"].strip()
        assert view["type"] == "sections"
        assert isinstance(view["sections"], list) and view["sections"]
        assert view["icon"] == ("mdi:server" if path == "dh_pve_agent" else "mdi:power-plug-battery")
        assert view["show_icon_and_title"] is False
        assert not {"views", "dashboard", "lovelace"} & view.keys()
        for forbidden in ("DH-Dashboard:", "DH-Order:", "dh_dashboard_admin_only:",
                          "# DH-Compatible-", "192.168."):
            assert forbidden not in source


def test_canonical_packages_have_unique_keys_and_no_site_delivery():
    files = {
        "packages/common/dh_pve_agent_package.yaml": "dh_pve_agent_package",
        "packages/locales/ru/dh_pve_agent_notification_local_package.yaml":
            "dh_pve_agent_notification_local_package",
    }
    keys = set()
    for relative, key in files.items():
        source = (PRODUCT / relative).read_text(encoding="utf-8")
        package = yaml.safe_load(source)
        assert list(package) == [key]
        assert key not in keys
        keys.add(key)
        for forbidden in ("script.write2admins", "script.write2log", "notify.mobile_app_",
                          "notify.telegram", "192.168."):
            assert forbidden not in source


@pytest.mark.parametrize("filename", VIEWS)
def test_english_views_keep_localized_equivalent_behavior(filename):
    ru, _ = _view("ru", filename)
    en, _ = _view("en", filename)
    # PVE publishes informational revision headers in both locales.
    # Sync does not use these for admission; the actual revision is not frozen.
    def revision(source):
        match = re.search(r"(?m)^# DH-View-Version: ([0-9]+\.[0-9]+\.[0-9]+)\s*$", source)
        assert match, filename
        return match.group(1)
    assert revision(ru) == revision(en)
    assert ru != en
    assert not re.search(r"[А-Яа-яЁё]", en)
    assert ENTITY.findall(ru) == ENTITY.findall(en)
    assert STRUCTURE.findall(ru) == STRUCTURE.findall(en)
    assert ru.count("{{") == en.count("{{")
    assert ru.count("{%") == en.count("{%")


@pytest.mark.parametrize("locale,heading", [("ru", "Диагностика"), ("en", "Diagnostics")])
def test_proxmox_diagnostics_exposes_existing_auto_update_switch(locale, heading):
    _, view = _view(locale, "10_pve_proxmox.yaml")
    found = []
    for section in view["sections"]:
        cards = section["cards"]
        for index, card in enumerate(cards):
            if card.get("entity") == "switch.dh_pve_agent_auto_update":
                found.append(card)
                assert any(c.get("heading") == heading for c in cards[:index])
    assert len(found) == 1
    card = found[0]
    assert card["tap_action"]["action"] == "toggle"
    assert card["secondary_info"] == "state"
    assert card["hold_action"]["action"] == "more-info"


def test_canonical_fan_and_optional_ups_widgets_remain_present():
    pve, _ = _view("ru", "10_pve_proxmox.yaml")
    ups, _ = _view("ru", "11_pve_ups.yaml")
    for marker in ("fan_numbers", "rpm_percent", "custom:mini-graph-card",
                   "sensor.dh_pve_agent_started", "custom:auto-entities"):
        assert marker in pve
    assert "binary_sensor.dh_pve_agent_ups_configured" in ups
