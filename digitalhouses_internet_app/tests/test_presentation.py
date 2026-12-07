from __future__ import annotations

import re
import sys
import unittest
import yaml
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[1]
APP_DIR = APP_ROOT / "rootfs" / "app"
sys.path.insert(0, str(APP_DIR))

from discovery import build_discovery_payload


ENTITY_RE = re.compile(
    r"\b(?:sensor|binary_sensor|number|button|event)\."
    r"dh_internet_app_[a-z0-9_]+"
)

NOTIFICATION_EVENTS = (
    "connection_lost",
    "connection_restored",
    "recovery_action",
    "recovery_stopped",
    "recovery_exhausted",
    "recovery_error",
    "performance_problem_started",
    "performance_problem_recovered",
    "performance_problem_updated",
)

NOTIFICATION_REQUIRED_FIELDS = {
    "connection_lost": ("router_up", "attempts"),
    "connection_restored": ("duration_seconds",),
    "recovery_action": ("cycle", "target", "action", "entity_id"),
    "recovery_stopped": ("reason",),
    "recovery_exhausted": ("cycles", "cooldown_seconds"),
    "recovery_error": ("error",),
    "performance_problem_started": (
        "reasons",
        "download_mbps",
        "upload_mbps",
        "ping_ms",
        "minimum_download_mbps",
        "minimum_upload_mbps",
        "maximum_ping_ms",
    ),
    "performance_problem_recovered": (
        "previous_reasons",
        "download_mbps",
        "upload_mbps",
        "ping_ms",
    ),
    "performance_problem_updated": (
        "previous_reasons",
        "reasons",
        "download_mbps",
        "upload_mbps",
        "ping_ms",
    ),
}


def notification_paths() -> tuple[Path, Path]:
    return (
        APP_ROOT
        / "examples"
        / "packages"
        / "dh_internet_app_notification_local_package.yaml",
        APP_ROOT
        / "examples"
        / "packages"
        / "locales"
        / "ru"
        / "dh_internet_app_notification_local_package.yaml",
    )


class PresentationTests(unittest.TestCase):
    def test_delivered_yaml_shapes(self):
        paths = [(APP_ROOT / "examples/packages/dh_internet_app_global_package.yaml",
                  "dh_internet_app_global_package")]
        paths += [(path, "dh_internet_app_notification_local_package") for path in notification_paths()]
        for path, key in paths:
            document = yaml.safe_load(path.read_text())
            self.assertIsInstance(document, dict)
            self.assertIn(key, document)
        view = yaml.safe_load((APP_ROOT / "examples/lovelace/dh_internet_app_dashboard.yaml").read_text())
        self.assertIsInstance(view, dict)
        self.assertEqual(view.get("path"), "internet")
        self.assertTrue((APP_ROOT / "examples/lovelace/internet_app_card_ru.yaml").is_file())

    def test_legacy_notification_envelope_packages_are_removed(self) -> None:
        legacy_paths = (
            APP_ROOT / "examples" / "packages" / "dh_internet_app_notification_package.yaml",
            APP_ROOT
            / "examples"
            / "packages"
            / "locales"
            / "ru"
            / "dh_internet_app_notification_package.yaml",
        )
        for path in legacy_paths:
            self.assertFalse(path.exists(), f"legacy notification package still exists: {path}")

    def test_examples_reference_only_discovered_entities(self) -> None:
        payload = build_discovery_payload(
            "0.1.5",
            traffic_enabled=True,
            wan_enabled=True,
            download_rate_enabled=True,
            upload_rate_enabled=True,
        )
        discovered = {
            component["default_entity_id"]
            for component in payload["components"].values()
            if "default_entity_id" in component
        }
        paths = [
            APP_ROOT
            / "examples"
            / "packages"
            / "dh_internet_app_global_package.yaml",
            *notification_paths(),
            APP_ROOT
            / "examples"
            / "lovelace"
            / "dh_internet_app_dashboard.yaml",
        ]
        for path in paths:
            content = path.read_text(encoding="utf-8")
            references = set(ENTITY_RE.findall(content))
            missing = sorted(references - discovered)
            self.assertEqual(
                missing,
                [],
                f"{path.relative_to(APP_ROOT)} references unknown entities",
            )

    def test_compact_ru_control_card_uses_runtime_and_supervisor_controls(self) -> None:
        card = (
            APP_ROOT
            / "examples"
            / "lovelace"
            / "internet_app_card_ru.yaml"
        ).read_text(encoding="utf-8")

        for required in (
            "sensor.dh_internet_app_card",
            "sensor.dh_internet_app_version",
            "sensor.dh_internet_app_latest_version",
            "binary_sensor.dh_internet_app_update_available",
            "binary_sensor.dh_internet_app_internet",
            "button.dh_internet_app_refresh",
            "button.dh_internet_app_check_updates",
            "update.digitalhouses_internet_app_update",
            "perform_action: update.install",
            "backup: true",
            "perform_action: hassio.app_restart",
            "app: 8133339d_digitalhouses_internet_app",
            "Обновить",
            "Версия",
        ):
            self.assertIn(required, card)

        self.assertNotIn("perform_action: homeassistant.update_entity", card)
        self.assertNotIn("app: digitalhouses_internet_app", card)

    def test_global_package_is_recorder_only(self) -> None:
        package = APP_ROOT / "examples/packages/dh_internet_app_global_package.yaml"
        self.assertNotIn("automation:", package.read_text(encoding="utf-8"))

    def test_notification_locales_use_direct_flow(self) -> None:
        en, ru = [
            path.read_text(encoding="utf-8")
            for path in notification_paths()
        ]
        for content in (en, ru):
            self.assertIn(
                "dh_internet_app_notification_local_package:\n",
                content,
            )
            self.assertIn(
                "- id: dh_internet_app_notifications",
                content,
            )
            self.assertIn(
                "entity_id: event.dh_internet_app_event",
                content,
            )
            self.assertIn("trigger: event.received", content)
            self.assertIn("condition: trigger", content)
            self.assertIn("trigger.to_state.attributes", content)
            for event_type in NOTIFICATION_EVENTS:
                self.assertIn(f"- {event_type}", content)
                self.assertIn(f"id: {event_type}", content)

            for forbidden in (
                "event: dh_internet_app_notification",
                "notification_schema_version",
                "contract_error",
                "failure_class",
                "machine_schema_version",
                "attrs.schema_version",
                "is mapping",
            ):
                self.assertNotIn(forbidden, content)

        for content in (en, ru):
            self.assertIn(
                "action: persistent_notification.create",
                content,
            )
            self.assertNotIn("script.write2log", content)

    def test_notification_text_reads_required_machine_fields_directly(self) -> None:
        for path in notification_paths():
            content = path.read_text(encoding="utf-8")
            for event_type, fields in NOTIFICATION_REQUIRED_FIELDS.items():
                self.assertIn(f"id: {event_type}", content)
                for field in fields:
                    self.assertIn(
                        f"trigger.to_state.attributes.{field}",
                        content,
                        f"{path.name}: {event_type} does not use {field}",
                    )
            self.assertNotIn("default(", content)
            self.assertNotIn("int(0)", content)

    def test_speedtest_failures_are_not_user_notifications(self) -> None:
        for path in notification_paths():
            self.assertNotIn("speedtest_failed", path.read_text(encoding="utf-8"))

    def test_incident_events_follow_retained_state_publication(self) -> None:
        source = (APP_DIR / "app.py").read_text(encoding="utf-8")
        start = source.index("    def _observe(")
        end = source.index("    def run(", start)
        observe = source[start:end]

        lost_event = observe.index('self._event(\n            "connection_lost"')
        self.assertLess(observe.index("self._publish_state()"), lost_event)
        self.assertLess(observe.index("self._publish_outages()"), lost_event)
        self.assertLess(observe.index("self._publish_problems()"), lost_event)

        restored_event = observe.index(
            'self._event(\n                    "connection_restored"'
        )
        self.assertLess(
            observe.index('self._set_recovery_state("idle"', 0, restored_event),
            restored_event,
        )
        self.assertLess(
            observe.index("self._publish_outages()", 0, restored_event),
            restored_event,
        )

    def test_mqtt_bootstrap_replaces_retained_state_before_online(self) -> None:
        source = (APP_DIR / "app.py").read_text(encoding="utf-8")
        start = source.index("    def _on_connect(")
        end = source.index("    def _on_message(", start)
        on_connect = source[start:end]
        state_publish = on_connect.index('TOPICS["state"]')
        online_publish = on_connect.index(
            'client.publish(TOPICS["availability"], "online"'
        )
        self.assertLess(state_publish, online_publish)

    def test_machine_event_producer_contains_no_presentation_fields(self) -> None:
        source = (APP_DIR / "app.py").read_text(encoding="utf-8")
        start = source.index("    def _event(")
        end = source.index("    def _set_recovery_state(", start)
        event_method = source[start:end]
        for forbidden in (
            '"title"',
            '"message"',
            '"summary"',
            '"emoji"',
            '"status_ru"',
            '"status_en"',
        ):
            self.assertNotIn(forbidden, event_method)

    def test_reference_dashboard_uses_current_router_traffic_and_app_controls(self) -> None:
        dashboard = (
            APP_ROOT
            / "examples"
            / "lovelace"
            / "dh_internet_app_dashboard.yaml"
        ).read_text(encoding="utf-8")

        for required in (
            "heading: Internet Status",
            "heading: Current Performance",
            "heading: Router",
            "heading: Quality",
            "heading: Monthly Statistics",
            "heading: Recent Speedtests",
            "heading: Recovery Control",
            "sensor.dh_internet_app_router_download_rate",
            "sensor.dh_internet_app_router_upload_rate",
            "sensor.dh_internet_app_traffic_download_month",
            "sensor.dh_internet_app_traffic_upload_month",
            "primary: DL This Month",
            "primary: UL This Month",
            "Unavailable",
            "sensor.dh_internet_app_card",
            "button.dh_internet_app_refresh",
            "button.dh_internet_app_check_updates",
            "app: 8133339d_digitalhouses_internet_app",
        ):
            self.assertIn(required, dashboard)

        self.assertNotIn("title: Router telemetry", dashboard)
        self.assertNotIn("type: custom:auto-entities", dashboard)

    def test_last_speedtest_card_handles_unavailable_timestamp(self) -> None:
        dashboard = (
            APP_ROOT / "examples" / "lovelace" / "dh_internet_app_dashboard.yaml"
        ).read_text(encoding="utf-8")
        block = dashboard.split("primary: Last Speedtest", 1)[1].split(
            "icon: mdi:clock-check-outline", 1
        )[0]

        self.assertIn("as_datetime(v, none)", block)
        self.assertIn("if dt else 'No successful test'", block)
        self.assertNotIn("as_datetime(v) %}", block)

    def test_examples_contain_no_legacy_speedtest_entities(self) -> None:
        examples = APP_ROOT / "examples"
        for path in examples.rglob("*.yaml"):
            content = path.read_text(encoding="utf-8")
            self.assertNotIn("sensor.internet_speed_", content)
            self.assertNotIn("binary_sensor.internet_", content)
            self.assertNotIn("number.internet_speed_", content)
            self.assertNotIn("button.internet_speed_", content)


if __name__ == "__main__":
    unittest.main()
