from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
DASHBOARD = ROOT / "dashboards" / "ru" / "11_pve_ups.yaml"


def _text() -> str:
    return DASHBOARD.read_text(encoding="utf-8")


def test_ups_dashboard_uses_canonical_status_and_telemetry():
    assert DASHBOARD.is_file()
    text = _text()

    for entity_id in (
        "sensor.dh_pve_agent_ups_problems",
        "sensor.dh_pve_agent_ups_status",
        "sensor.dh_pve_agent_ups_battery_charge",
        "sensor.dh_pve_agent_ups_battery_runtime_minutes",
        "sensor.dh_pve_agent_ups_load",
        "sensor.dh_pve_agent_ups_input_voltage",
        "sensor.dh_pve_agent_ups_output_voltage",
        "button.dh_pve_agent_ups_refresh",
        "button.dh_pve_agent_scan_ups",
    ):
        assert entity_id in text


def test_ups_dashboard_refresh_and_scan_are_explicit_confirmed_actions():
    import yaml
    from test_dashboard_contract import _nested
    for locale in ("ru", "en"):
        view = yaml.safe_load((ROOT / "dashboards" / locale / "11_pve_ups.yaml").read_text())
        for suffix in ("ups_refresh", "scan_ups"):
            entity = "button.dh_pve_agent_" + suffix
            taps = [n for n in _nested(view) if n.get("target", {}).get("entity_id") == entity
                    and n.get("perform_action") == "button.press"]
            assert len(taps) == 1
            assert taps[0]["confirmation"]["text"]


def test_ups_dashboard_uses_app_owned_problem_state():
    text = _text()

    for entity_id in (
        "binary_sensor.dh_pve_agent_ups_nut_unavailable_problem",
        "binary_sensor.dh_pve_agent_ups_on_battery_problem",
        "binary_sensor.dh_pve_agent_ups_low_battery_problem",
        "binary_sensor.dh_pve_agent_ups_overload_problem",
        "binary_sensor.dh_pve_agent_ups_replace_battery_problem",
        "binary_sensor.dh_pve_agent_ups_bypass_problem",
        "binary_sensor.dh_pve_agent_ups_power_state_unknown_problem",
    ):
        assert entity_id in text

    # Conditional cards are presentation-only in Trigger v2. Problem decisions
    # still come from App-owned entities; HA must not scan entity registries or
    # rebuild the problem engine locally.
    assert "states.binary_sensor" not in text
    assert "custom:auto-entities" not in text


def test_ups_dashboard_uses_agent_power_history_and_not_ha_accounting():
    import yaml
    from test_dashboard_contract import _nested
    for locale in ("ru", "en"):
        view = yaml.safe_load((ROOT / "dashboards" / locale / "11_pve_ups.yaml").read_text())
        cards = [n for n in _nested(view) if n.get("type") == "markdown"
                 and "ups_line_power_outages_month" in n.get("content", "")]
        assert len(cards) == 1
        text = cards[0]["content"]
        for marker in ("state_attr(entity, 'events')", "history_since",
                       "quality_history_since", "events_omitted_count",
                       "ups_line_power_offline_month", "events | reverse"):
            assert marker in text
        assert "history_stats" not in text and "recorder" not in text.casefold()


def test_ups_dashboard_handles_unconfigured_ups_as_normal_optional_state():
    text = _text()

    assert "binary_sensor.dh_pve_agent_ups_configured" in text
    assert "ИБП не настроен" in text
    assert "Мониторинг UPS на этом сервере не настроен" in text
    import yaml
    from test_dashboard_contract import _nested
    view = yaml.safe_load(text)
    states = {n.get("state") for n in _nested(view)
              if n.get("entity") == "binary_sensor.dh_pve_agent_ups_configured"
              and n.get("condition") == "state"}
    assert {"on", "off"} <= states
    assert text.count("binary_sensor.dh_pve_agent_ups_configured") >= 2


def test_ups_dashboard_contains_no_legacy_public_entity_ids():
    text = _text()

    assert ".dh_app_pve_ups_" not in text
    assert re.search(r"\.dh_pve_ups_", text) is None
    assert ".dh_ups_" not in text

def test_ups_dashboard_has_outage_table_without_folding_markdown_lines():
    text = _text()
    assert "События питания" in text
    assert "state_attr(entity, 'events')" in text
    assert "content: |-" in text
    assert "events | reverse" in text
    assert "Событие | С | До | Длительность" in text


def test_ups_dashboard_shows_quality_events_and_preserves_markdown_rows():
    text = _text()
    for value in ("Событие", "'boost'", "'trim'", "'bypass'", "'overload'", "events | reverse", "join('\\n')"):
        assert value in text
    assert "|:---:|:---|:---|:---|---:|" in text
