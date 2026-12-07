from __future__ import annotations

import re

import yaml
from pathlib import Path


APP_ROOT = Path(__file__).resolve().parents[1]
PACKAGES = APP_ROOT / "examples" / "packages"
EN_PACKAGE = PACKAGES / "dh_pve_agent_notification_local_package.yaml"
RU_PACKAGE = PACKAGES / "locales" / "ru" / "dh_pve_agent_notification_local_package.yaml"

def _read(path: Path) -> str:
    assert path.is_file(), f"missing required notification artifact: {path.relative_to(APP_ROOT)}"
    return path.read_text(encoding="utf-8")


def test_local_packages_use_simple_direct_event_flow() -> None:
    assert not (PACKAGES / "dh_pve_agent_notification_package.yaml").exists()
    assert not (PACKAGES / "locales/ru/dh_pve_agent_notification_package.yaml").exists()
    en = _read(EN_PACKAGE)
    ru = _read(RU_PACKAGE)

    for text in (en, ru, _read(APP_ROOT / "packages/locales/ru/dh_pve_agent_notification_local_package.yaml")):
        assert "trigger: event.received" in text
        assert "condition: trigger" in text
        assert "trigger.to_state.attributes" in text
        assert "actions:" in text
        assert "choose:" in text
        assert "alias: DH PVE Agent · Notifications" in text
        assert "alias: DH PVE · Notifications" not in text

        for forbidden in (
            "event: dh_pve_agent_notification",
            "notification_schema_version",
            "contract_error",
            "failure_class",
            "source_schema_version",
            "startup_problem_reconciliation",
            "binary_sensor.bs_global_system_boot_completed",
            "attrs.schema_version",
            "schema_version ==", "is mapping", "is string",
        ):
            assert forbidden not in text

    assert "action: persistent_notification.create" in en
    assert "action: persistent_notification.create" in ru


def test_local_packages_keep_language_in_local_yaml() -> None:
    en = _read(EN_PACKAGE)
    ru = _read(RU_PACKAGE)

    assert "battery charged" in en
    assert "UPS Trigger configuration changed" in en
    assert re.search(r"[А-Яа-яЁё]", en) is None

    for phrase in ("высокая температура CPU", "CPU throttling",
                   "заполнение хранилища", "Вход: ", "old = a.old_values",
                   "new = a.new_values"):
        assert phrase in ru
    assert "батарея заряжена" in ru
    assert "UPS: параметры отключения изменены" in ru


def test_russian_ups_notifications_format_optional_data_without_fake_units() -> None:
    ru = _read(RU_PACKAGE)
    for event_id in (
        "battery_fully_charged",
        "boost_started",
        "boost_ended",
        "trim_started",
        "trim_ended",
    ):
        # Find the choose branch, not the earlier event trigger.
        section = ru.split("                  id:\n                    - " + event_id + "\n              sequence:", 1)[1]
        section = section.split("\n\n            # ", 1)[0]
        assert "is number" in section
        assert "'%g' | format" in section
        assert "default('—', true)" not in section

    assert "Входное напряжение нормализовалось" not in ru
    assert "Настройки применены без изменения значений" in ru
    assert "Порог отключения по заряду установлен" in ru
    assert "Резерв времени установлен" in ru


def test_local_notification_messages_consume_machine_fields():
    required = {
        "object_name", "temperature_c", "threshold_c", "cpu_frequency_mhz",
        "used_percent", "available_gib", "crossed_thresholds",
        "current_charge_percent", "reason", "battery_charge_percent",
        "battery_runtime_seconds", "load_percent", "input_voltage_v",
        "output_voltage_v", "old_values", "new_values",
    }
    for path in (EN_PACKAGE, RU_PACKAGE):
        packages = yaml.safe_load(_read(path))
        automation = next(a for package in packages.values()
                          for a in package["automation"]
                          if a["id"] == "dh_pve_agent_notifications")
        messages = "\n".join(branch["sequence"][0]["data"]["message"]
                             for branch in automation["actions"][0]["choose"])
        assert not {field for field in required if field not in messages}, path
