from pathlib import Path

ROOT = Path(__file__).parents[1]
DASHBOARD = ROOT / "dashboards" / "ru" / "11_pve_ups.yaml"
UI_PACKAGE = ROOT / "packages" / "common" / "dh_pve_agent_package.yaml"
LEGACY_UI_PACKAGE = ROOT / "packages" / "common" / "dh_pve_agent_ui_package.yaml"


def test_trigger_dashboard_has_draft_active_and_explicit_confirmed_apply():
    import yaml
    from test_dashboard_contract import _nested
    for locale in ("ru", "en"):
        view = yaml.safe_load((ROOT / "dashboards" / locale / "11_pve_ups.yaml").read_text())
        nodes = list(_nested(view))
        entities = {node.get("entity") for node in nodes if isinstance(node.get("entity"), str)}
        assert {"sensor.dh_pve_agent_ups_trigger_policy",
                "number.dh_pve_agent_ups_shutdown_battery_charge_threshold",
                "number.dh_pve_agent_ups_shutdown_runtime_reserve",
                "sensor.dh_pve_agent_ups_shutdown_budget"} <= entities
        target = "button.dh_pve_agent_ups_apply_trigger_policy"
        apply = [node for node in nodes if node.get("type") == "conditional"
                 and node.get("card", {}).get("entity") == target]
        assert len(apply) == 1
        assert apply[0]["conditions"] == [{"condition": "state",
                                         "entity": "sensor.dh_pve_agent_ups_trigger_policy",
                                         "state": "Pending changes"}]
        tap = apply[0]["card"]["tap_action"]
        assert tap["perform_action"] == "button.press"
        assert tap["target"]["entity_id"] == target
        assert tap["confirmation"]["text"]
        assert "sensor.dh_pve_agent_ups_policy_on_battery_delay" not in str(view)
        assert "custom:auto-entities" not in str(view)


def test_ui_helpers_are_consolidated_into_base_package():
    assert UI_PACKAGE.exists()
    assert not LEGACY_UI_PACKAGE.exists()


def test_ui_package_snapshots_real_active_policy_reverts_cancel_and_closes_on_success():
    assert UI_PACKAGE.exists()
    text = UI_PACKAGE.read_text(encoding="utf-8")
    for token in (
        "dh_pve_agent_ups_trigger_ui_state:",
        "- view",
        "- edit",
        "- confirm",
        "dh_pve_agent_ups_trigger_snapshot_charge:",
        "dh_pve_agent_ups_trigger_snapshot_reserve:",
        "dh_pve_agent_ups_trigger_open:",
        "dh_pve_agent_ups_trigger_cancel:",
        "dh_pve_agent_ups_trigger_review:",
        "dh_pve_agent_ups_trigger_apply:",
        "sensor.dh_pve_agent_ups_trigger_policy",
        "active_charge_threshold_percent",
        "active_runtime_reserve_seconds",
        "number.set_value",
        "button.press",
        "trigger: event.received",
        "config_changed",
    ):
        assert token in text
    assert "script.write2log" not in text
    assert "notify.mobile_app" not in text
    assert "alias: DH PVE Agent · Close UPS Trigger editor after successful Apply" in text
    assert "alias: DH PVE · Close UPS Trigger editor after successful Apply" not in text


def test_ui_open_and_cancel_wait_for_app_owned_draft_ack_before_state_transition():
    text = UI_PACKAGE.read_text(encoding="utf-8")
    open_section = text.split("    dh_pve_agent_ups_trigger_open:", 1)[1].split(
        "    dh_pve_agent_ups_trigger_cancel:", 1
    )[0]
    cancel_section = text.split("    dh_pve_agent_ups_trigger_cancel:", 1)[1].split(
        "    dh_pve_agent_ups_trigger_review:", 1
    )[0]

    for section, final_option in ((open_section, "edit"), (cancel_section, "view")):
        assert "wait_template:" in section
        assert "draft_charge_threshold_percent" in section
        assert "draft_runtime_reserve_seconds" in section
        assert 'timeout: "00:00:30"' in section
        assert "continue_on_timeout: true" in section
        assert "error: true" in section
        assert section.index("wait_template:") < section.index(f"option: {final_option}")

    assert "delay:" not in open_section
    assert "delay:" not in cancel_section








def test_ui_closes_trigger_editor_only_for_valid_v2_config_changed_contract():
    text = UI_PACKAGE.read_text(encoding="utf-8")
    section = text.split(
        "- id: dh_pve_agent_ups_trigger_close_after_success",
        1,
    )[1]

    for token in (
        "condition: template",
        "'event_type' in attrs",
        "attrs.event_type == 'config_changed'",
        "'schema_version' in attrs",
        "attrs.schema_version == 2",
        "'observed_at' in attrs",
        "attrs.observed_at is string",
        "'old_values' in attrs",
        "attrs.old_values is mapping",
        "'new_values' in attrs",
        "attrs.new_values is mapping",
        "'shutdown_battery_charge_threshold_percent' in attrs.new_values",
        "attrs.new_values.shutdown_battery_charge_threshold_percent is number",
        "'runtime_reserve_seconds' in attrs.new_values",
        "attrs.new_values.runtime_reserve_seconds is number",
        "'previous_revision' in attrs",
        "attrs.previous_revision is number",
        "'current_revision' in attrs",
        "attrs.current_revision is number",
    ):
        assert token in section

    assert section.index("condition: template") < section.index("option: view")


def test_ui_numeric_contract_is_validated_before_float_conversion():
    text = UI_PACKAGE.read_text(encoding="utf-8")
    open_section = text.split("    dh_pve_agent_ups_trigger_open:", 1)[1].split(
        "    dh_pve_agent_ups_trigger_cancel:", 1
    )[0]
    cancel_section = text.split("    dh_pve_agent_ups_trigger_cancel:", 1)[1].split(
        "    dh_pve_agent_ups_trigger_review:", 1
    )[0]
    apply_section = text.split("    dh_pve_agent_ups_trigger_apply:", 1)[1].split(
        "  automation:", 1
    )[0]

    for token in (
        "is_number(active_charge)",
        "is_number(active_reserve)",
        "is_number(draft_charge)",
        "is_number(draft_reserve)",
    ):
        assert token in open_section

    for token in (
        "snapshot_charge:",
        "snapshot_reserve:",
        "is_number(snapshot_charge)",
        "is_number(snapshot_reserve)",
        "is_number(draft_charge)",
        "is_number(draft_reserve)",
    ):
        assert token in cancel_section

    for token in (
        "current_charge_raw:",
        "current_reserve_raw:",
        "active_charge_raw:",
        "active_reserve_raw:",
        "is_number(current_charge_raw)",
        "is_number(current_reserve_raw)",
        "is_number(active_charge_raw)",
        "is_number(active_reserve_raw)",
    ):
        assert token in apply_section

    for unsafe in (
        "states('number.dh_pve_agent_ups_shutdown_battery_charge_threshold') | float",
        "states('number.dh_pve_agent_ups_shutdown_runtime_reserve') | float",
        "states('input_number.dh_pve_agent_ups_trigger_snapshot_charge') | float",
        "states('input_number.dh_pve_agent_ups_trigger_snapshot_reserve') | float",
    ):
        assert unsafe not in text


def test_ui_contract_failures_stop_explicitly_instead_of_coercing_values():
    text = UI_PACKAGE.read_text(encoding="utf-8")

    assert text.count("DH PVE UPS Trigger UI contract error:") >= 4
    assert text.count("error: true") >= 4
    assert "acknowledgement timeout" in text
    assert "missing or invalid" in text
