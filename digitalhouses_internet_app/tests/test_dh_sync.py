"""DH Sync 0.6.0 announcement and canonical resource regression tests."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "rootfs" / "app"))
from dh_lib_sync import build_announcement
from unittest.mock import Mock, patch
from types import SimpleNamespace
from test_consent import internet_app

META = dict(product_id="digitalhouses_internet_app",
            repository="https://github.com/DigitalHouses/home-assistant-apps",
            product_path="digitalhouses_internet_app")


class DhSyncTests(unittest.TestCase):
    def test_canonical_source_payload(self):
        topic, payload = build_announcement(version="0.1.26", **META)
        self.assertEqual(topic, "DigitalHouses/Global/digitalhouses_internet_app/sync")
        expected = {
            "schema": 1,
            "product_id": "digitalhouses_internet_app",
            "type": "app",
            "version": "0.1.26",
            "repository": "https://github.com/DigitalHouses/home-assistant-apps",
            "product_path": "digitalhouses_internet_app",
        }
        self.assertEqual(payload, expected)
        updated = build_announcement(version="1.2.3", **META)[1]
        self.assertEqual(updated["version"], "1.2.3")
        self.assertEqual(set(updated), set(expected))
        for forbidden in (
            "password", "token", "username", "ip", "hostname", "customer",
            "dashboard", "panel", "view", "order", "require_admin",
            "show_in_sidebar",
        ):
            self.assertNotIn(forbidden, updated)

    def test_publish_on_every_successful_mqtt_connection(self):
        app = Mock()
        app._legacy_telemetry_cleanup_sent = False
        app.config.traffic = SimpleNamespace(enabled=False, router_wan_status=None,
            router_download_rate=None, router_upload_rate=None)
        app._state_payload.return_value = {}
        app.traffic_available = False
        app.performance = {"available": False}
        client = Mock()
        client.publish.return_value.rc = 0
        topic, payload = build_announcement(version=internet_app.APP_VERSION, **META)
        with patch.object(internet_app, "load_discovery_components", return_value=set()), patch.object(internet_app, "save_discovery_components"), patch.object(internet_app, "publish_sync", wraps=internet_app.publish_sync) as shared:
            internet_app.InternetApp._on_connect(app, client, None, None, 5)
            client.publish.assert_not_called()
            shared.assert_not_called()
            for attempt in range(2):
                internet_app.InternetApp._on_connect(app, client, None, None, 0)
                self.assertEqual(shared.call_count, attempt + 1)
                shared.assert_called_with(client=client, version=internet_app.APP_VERSION, **META)
            calls = [c for c in client.publish.call_args_list if c.args[0] == topic]
            self.assertEqual(len(calls), 2)
            for c in calls:
                self.assertEqual(json.loads(c.args[1]), payload)
                self.assertEqual(c.kwargs, {"qos": 1, "retain": True})
            client.publish.return_value.wait_for_publish.assert_not_called()
            cleanup = [json.loads(c.args[1]) for c in client.publish.call_args_list
                       if c.args[0] == internet_app.DISCOVERY_TOPIC]
            self.assertEqual(sum("delete_telemetry" in p["components"] for p in cleanup), 1)
            client.reset_mock()
            with patch.object(internet_app, "publish_sync", side_effect=OSError("offline")) as failing_sync:
                internet_app.InternetApp._on_connect(app, client, None, None, 0)
                failing_sync.assert_called_once()
            self.assertTrue(any(c.args[0] == internet_app.DISCOVERY_TOPIC for c in client.publish.call_args_list))

    def test_canonical_ru_resources_reuse_approved_examples(self):
        pairs = (
            ("dashboards/ru/13_internet.yaml",
             "examples/lovelace/dh_internet_app_dashboard.yaml"),
            ("packages/common/dh_internet_app_global_package.yaml",
             "examples/packages/dh_internet_app_global_package.yaml"),
            ("packages/locales/ru/dh_internet_app_notification_local_package.yaml",
             "examples/packages/locales/ru/dh_internet_app_notification_local_package.yaml"),
        )
        def normalize(value):
            return "\n".join(line for line in value.splitlines()
                             if not line.startswith("#")).strip()
        for published, example in pairs:
            with self.subTest(published=published):
                text = (APP / published).read_text(encoding="utf-8")
                reference = (APP / example).read_text(encoding="utf-8")
                self.assertEqual(normalize(text), normalize(reference))
                self.assertNotIn("script.write2log", text)
        view = (APP / pairs[0][0]).read_text(encoding="utf-8")
        self.assertIn("title: Internet\npath: internet\nicon: mdi:web\ntype: sections", view)
        self.assertNotIn("\nviews:", view)
        recorder = (APP / pairs[1][0]).read_text(encoding="utf-8")
        notify = (APP / pairs[2][0]).read_text(encoding="utf-8")
        self.assertIn("dh_internet_app_global_package:\n", recorder)
        self.assertIn("dh_internet_app_notification_local_package:\n", notify)
        self.assertIn("persistent_notification.create", notify)
        self.assertIn("event.dh_internet_app_event", notify)
        self.assertEqual(list((APP / "dashboards" / "ru").glob("*.yaml")).__len__(), 1)
        self.assertEqual(list((APP / "packages" / "common").glob("*.yaml")).__len__(), 1)
        self.assertEqual(list((APP / "packages" / "locales" / "ru").glob("*.yaml")).__len__(), 1)


    def test_english_resources_preserve_canonical_contract(self):
        import re

        ru = (APP / "dashboards/ru/13_internet.yaml").read_text(encoding="utf-8")
        en = (APP / "dashboards/en/13_internet.yaml").read_text(encoding="utf-8")
        self.assertNotRegex(en, r"[А-Яа-яЁё]")
        self.assertIn("title: Internet\npath: internet\nicon: mdi:web\ntype: sections", en)
        for pattern in (
            r"\b(?:sensor|binary_sensor|button|number|event|update)\.[a-z0-9_]+",
            r"(?m)^\s*(?:- )?type: [^\n]+",
            r"(?m)^\s*perform_action: [^\n]+",
        ):
            self.assertEqual(re.findall(pattern, ru), re.findall(pattern, en))
        en_notify = (APP / "packages/locales/en/dh_internet_app_notification_local_package.yaml").read_text(encoding="utf-8")
        en_example = (APP / "examples/packages/dh_internet_app_notification_local_package.yaml").read_text(encoding="utf-8")
        self.assertEqual(en_notify, en_example)
        self.assertNotIn("speedtest_failed", en_notify)


if __name__ == "__main__":
    unittest.main()
