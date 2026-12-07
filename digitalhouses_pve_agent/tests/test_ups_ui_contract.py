from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
DASHBOARD = ROOT / "examples" / "dh_pve_agent_ups_dashboard.yaml"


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
        "sensor.dh_pve_agent_ups_refresh_state",
        "sensor.dh_pve_agent_ups_scan_state",
        "button.dh_pve_agent_scan_ups",
    ):
        assert entity_id in text


def test_ups_dashboard_shows_refresh_and_scan_progress():
    text = _text()

    for token in (
        "Обновление UPS…",
        "Поиск UPS…",
        "Ошибка обновления UPS",
        "Ошибка поиска UPS",
        "background: var(--secondary-background-color)",
        "sensor.dh_pve_agent_ups_scan_result",
        "sensor.dh_pve_agent_ups_last_scan",
    ):
        assert token in text

    assert text.count("button.dh_pve_agent_scan_ups") >= 2
    for forbidden in ("delay:", "timer.", "input_boolean."):
        assert forbidden not in text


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


def test_ups_dashboard_keeps_nut_observation_and_uses_trigger_v2_policy_view():
    text = _text()

    assert "sensor.dh_pve_agent_ups_shutdown_policy" in text
    assert "sensor.dh_pve_agent_ups_policy_power_restore_delay" in text
    assert "sensor.dh_pve_agent_ups_policy_on_battery_delay" not in text
    assert "Config UPS trigger" in text
    assert "button.dh_pve_agent_ups_apply_policy" not in text


def test_ups_dashboard_has_permanent_app_owned_line_power_monthly_statistics():
    text = _text()

    for entity_id in (
        "binary_sensor.dh_pve_agent_ups_line_power",
        "sensor.dh_pve_agent_ups_line_power_online_month",
        "sensor.dh_pve_agent_ups_line_power_offline_month",
        "sensor.dh_pve_agent_ups_line_power_outages_month",
        "sensor.dh_pve_agent_ups_line_power_availability_month",
        "sensor.dh_pve_agent_ups_line_power_current_outage_started",
    ):
        assert entity_id in text

    for label in (
        "Городская сеть работает",
        "Городская сеть отсутствует",
        "Состояние городской сети неизвестно",
        "Статистика за",
        "Свет был",
        "Света не было",
        "Отключений",
        "Доступность",
    ):
        assert label in text

    # The month title/partial-month note come from App metadata. HA only formats
    # ready state; it must not reconstruct monthly accounting from history.
    assert "month_label_ru" in text
    assert "partial_month" in text
    assert "tracking_since" in text
    assert "history_stats" not in text
    assert "recorder" not in text.casefold()

    monthly = text.split("Статистика за", 1)[1]
    assert "type: conditional" not in monthly.split("heading: UPS Shutdown Trigger", 1)[0]


def test_ups_dashboard_handles_unconfigured_ups_as_normal_optional_state():
    text = _text()

    assert "binary_sensor.dh_pve_agent_ups_configured" in text
    assert "ИБП не настроен" in text
    assert "Мониторинг UPS на этом сервере не настроен" in text
    assert "state: \"off\"" in text
    assert "state: \"on\"" in text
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
    card = (ROOT / "examples" / "dh_pve_agent_ups_outages_card.yaml").read_text()
    for value in ("Событие", "'boost'", "'trim'", "'bypass'", "'overload'", "events | reverse", "join('\\n')"):
        assert value in text
        assert value in card
    assert "content: |-" in card
    assert "|:---:|:---|:---|:---|---:|" in card
