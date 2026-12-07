import json
import importlib.util
import logging
import sys
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

APP_DIR = Path(__file__).resolve().parents[1] / 'rootfs' / 'app'
sys.path.insert(0, str(APP_DIR))

from sync_discovery import SYNC_TOPIC, build_sync_payload
from discovery import (
    APP_AVAILABILITY_TOPIC,
    CHECK_UPDATES_COMMAND_TOPIC,
    DISK_USAGE_THRESHOLD_COMMAND_TOPIC,
    REFRESH_COMMAND_TOPIC,
)


def load_app_module():
    paho = types.ModuleType('paho')
    paho_mqtt = types.ModuleType('paho.mqtt')
    paho_client = types.ModuleType('paho.mqtt.client')
    paho_client.Client = object
    paho_client.MQTT_ERR_SUCCESS = 0
    paho.mqtt = paho_mqtt
    paho_mqtt.client = paho_client

    config = types.ModuleType('config')
    config.AppConfig = object
    config.load_config = lambda: None

    db = types.ModuleType('db')
    db.create_adapter = lambda *_args, **_kwargs: None

    storage = types.ModuleType('storage')
    storage.StorageCollector = object

    rankings = types.ModuleType('rankings')
    rankings.TOP_ENTITIES_24H_INTERVAL_SECONDS = 3600
    rankings.TOP_ENTITIES_ALL_TIME_INTERVAL_SECONDS = 86400
    rankings.build_top_entities_snapshot = lambda *args, **kwargs: {}

    metrics = types.ModuleType('metrics')
    metrics.current_period_starts_epoch = (
        lambda *args, **kwargs: (0, 0)
    )
    metrics.db_depth_days = lambda *args, **kwargs: None
    metrics.iso_from_epoch = lambda *args, **kwargs: None
    metrics.last_age_seconds = lambda *args, **kwargs: None
    metrics.next_local_boundary_epoch = (
        lambda *args, **kwargs: 0.0
    )
    metrics.records_k = lambda *args, **kwargs: None
    metrics.short_db_version = lambda *args, **kwargs: None

    stubs = {
        'paho': paho,
        'paho.mqtt': paho_mqtt,
        'paho.mqtt.client': paho_client,
        'config': config,
        'db': db,
        'storage': storage,
        'rankings': rankings,
        'metrics': metrics,
    }

    spec = importlib.util.spec_from_file_location(
        'digitalhouses_db_monitoring_app_manual_refresh_test',
        APP_DIR / 'app.py',
    )
    if spec is None or spec.loader is None:
        raise RuntimeError('Unable to load app.py for test')
    module = importlib.util.module_from_spec(spec)

    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
    return module


APP_MODULE = load_app_module()
DatabaseMonitorApp = APP_MODULE.DatabaseMonitorApp


class Message:
    def __init__(self, topic, payload=b'PRESS'):
        self.topic = topic
        self.payload = payload


class ManualRefreshTests(unittest.TestCase):
    def make_app(self):
        app = DatabaseMonitorApp.__new__(DatabaseMonitorApp)
        app.log = logging.getLogger('test')
        app.app_version = '0.1.16'
        app.db_available = False
        app.db_status_observed = False
        app.db_static_available = False
        app.storage_available = False
        app.refresh_requested = threading.Event()
        app.refresh_in_progress = threading.Event()
        app.storage = types.SimpleNamespace(enabled=True)
        app.collect_fast = Mock(return_value=True)
        app.collect_static = Mock(return_value=True)
        app.collect_medium = Mock(return_value=True)
        app.collect_slow = Mock(return_value=True)
        app.collect_top_entities = Mock(return_value=True)
        app.collect_storage = Mock(return_value=True)
        app.publish_state = Mock()
        app.publish_discovery = Mock()
        app.publish_rankings = Mock()
        app.publish_disk_usage_threshold = Mock()
        app.publish_runtime_settings = Mock()
        app.settings_changed = threading.Event()
        app.ranking_refresh_lock = threading.Lock()
        app.ranking_refresh_due = None
        app._publish_db_availability = Mock()
        app._publish_db_status_availability = Mock()
        app._publish_db_static_availability = Mock()
        app._publish_storage_availability = Mock()
        app.update_state = Mock()
        app.telemetry = Mock()
        app.telemetry_runner = Mock()
        app.release_checker = Mock()
        app.release_checker.begin.return_value = False
        app.app_card = Mock()
        app.app_card.begin.return_value = True
        app.legacy_cleanup_pending = False
        app.legacy_cleanup_in_progress = threading.Event()
        return app

    def test_runtime_setting_mqtt_command_changes_config_without_restart(self):
        from config import AppConfig, DatabaseConfig, StorageConfig
        from discovery import BASE_TOPIC
        app = self.make_app()
        app.config = AppConfig(
            DatabaseConfig("sqlite", "", 0, "home-assistant_v2.db", "", ""),
            StorageConfig("local", "", 22, "", "", ""),
            1, 300, True, "info", "UTC", 10,
        )
        topic = f"{BASE_TOPIC}/settings/top_entities_limit/set"
        with patch.object(APP_MODULE, "save_runtime_setting", return_value=25) as save:
            app._on_message(None, None, Message(topic, b"25"))
            save.assert_called_once_with("top_entities_limit", "25")
        self.assertEqual(app.config.top_entities_limit, 25)
        self.assertFalse(app.settings_changed.is_set())
        self.assertIsNotNone(app.ranking_refresh_due)
        app.publish_runtime_settings.assert_called_once_with()
        retained = Message(topic, b"5")
        retained.retain = True
        with patch.object(APP_MODULE, "save_runtime_setting") as save:
            app._on_message(None, None, retained)
            save.assert_not_called()
        self.assertEqual(app.config.top_entities_limit, 25)

    def test_ranking_limit_edits_debounce_and_refresh_only_rankings(self):
        from config import AppConfig, DatabaseConfig, StorageConfig
        app = self.make_app()
        app.config = AppConfig(
            DatabaseConfig("sqlite", "", 0, "home-assistant_v2.db", "", ""),
            StorageConfig("local", "", 22, "", "", ""),
            1, 300, True, "info", "UTC", 10,
        )
        with patch.object(APP_MODULE, "save_runtime_setting", side_effect=[11, 12, 12]), \
             patch.object(APP_MODULE.time, "monotonic", side_effect=[100.0, 101.0]):
            app._set_runtime_setting("top_entities_limit", "11")
            self.assertIsNone(app._refresh_rankings_if_due(102.0))
            app._set_runtime_setting("top_entities_limit", "12")
            app._set_runtime_setting("top_entities_limit", "12")
        self.assertTrue(app._ranking_refresh_pending())
        self.assertIsNone(app._refresh_rankings_if_due(103.9))
        self.assertEqual(app._refresh_rankings_if_due(104.0), (True, True))
        self.assertEqual(app.collect_top_entities.call_args_list, [call("24h"), call("all_time")])
        self.assertFalse(app._ranking_refresh_pending())
        self.assertIsNone(app._refresh_rankings_if_due(105.0))
        for collector in (app.collect_fast, app.collect_medium, app.collect_slow,
                          app.collect_static, app.collect_storage):
            collector.assert_not_called()
        self.assertFalse(app.settings_changed.is_set())

    def test_refresh_command_queues_manual_refresh(self):
        app = self.make_app()

        app._on_message(None, None, Message(REFRESH_COMMAND_TOPIC))

        self.assertTrue(app.refresh_requested.is_set())
        app.app_card.begin.assert_called_once_with("refresh")

    def test_refresh_command_is_ignored_while_refresh_is_in_progress(self):
        app = self.make_app()
        app.refresh_in_progress.set()

        app._on_message(None, None, Message(REFRESH_COMMAND_TOPIC))

        self.assertFalse(app.refresh_requested.is_set())

    def test_check_updates_command_starts_release_check(self):
        app = self.make_app()
        app.release_checker.begin.return_value = False

        app._on_message(
            None,
            None,
            Message(CHECK_UPDATES_COMMAND_TOPIC),
        )

        app.app_card.begin.assert_called_once_with("check")
        app.release_checker.begin.assert_called_once_with()
        app.app_card.finish.assert_called_once_with(
            "check",
            error="Release check is already running",
        )

    def test_on_connect_subscribes_to_refresh_command_topic(self):
        app = self.make_app()
        app.mqtt_connected = threading.Event()
        app.db_available = True
        app.storage_available = True
        app.storage = types.SimpleNamespace(enabled=False)
        app.publish_json = Mock()
        app.publish_text = Mock()
        client = Mock()

        app._on_connect(client, None, None, 0)

        client.subscribe.assert_any_call(REFRESH_COMMAND_TOPIC, qos=1)
        client.subscribe.assert_any_call(
            CHECK_UPDATES_COMMAND_TOPIC,
            qos=1,
        )
        client.subscribe.assert_any_call(
            DISK_USAGE_THRESHOLD_COMMAND_TOPIC,
            qos=1,
        )
        self.assertNotIn(call("DigitalHouses/Global/digitalhouses_recorder_app/telemetry/delete", qos=1), client.subscribe.call_args_list)
        app.publish_disk_usage_threshold.assert_called_once_with()

    def test_policy3_discovery_retires_only_old_button(self):
        app = self.make_app()
        app.config = types.SimpleNamespace(database=types.SimpleNamespace(engine="sqlite"))
        app.publish_json = Mock()
        DatabaseMonitorApp.publish_discovery(app)
        first, final = app.publish_json.call_args_list
        self.assertEqual(first.args[0], final.args[0])
        self.assertEqual(first.kwargs, {"retain": True})
        self.assertEqual(final.kwargs, {"retain": True})
        cleanup, normal = first.args[1], final.args[1]
        self.assertEqual(cleanup["components"]["delete_telemetry"], {"platform": "button"})
        self.assertNotIn("delete_telemetry", normal["components"])
        del cleanup["components"]["delete_telemetry"]
        self.assertEqual(cleanup, normal)
        self.assertIn("db_wal_size", normal["components"])

    def test_sync_failure_does_not_block_runtime_publication(self):
        app = self.make_app()
        app.mqtt_connected = threading.Event()
        app.publish_json = Mock(side_effect=OSError("offline"))
        app.publish_text = Mock()
        app._publish_update_state = Mock()
        app._on_connect(Mock(), None, None, 0)
        app.publish_text.assert_any_call(APP_AVAILABILITY_TOPIC, "online", retain=True)
        app.publish_state.assert_called_once_with()

    def test_sync_discovery_republished_after_mqtt_reconnect(self):
        app = self.make_app()
        app.mqtt_connected = threading.Event()
        app.publish_json = Mock()
        app.publish_text = Mock()
        client = Mock()

        app._on_connect(client, None, None, 0)
        app._on_disconnect(client, None, 1)
        app._on_connect(client, None, None, 0)

        sync_calls = [
            item for item in app.publish_json.call_args_list
            if item.args and item.args[0] == SYNC_TOPIC
        ]
        self.assertEqual(
            sync_calls,
            [
                call(SYNC_TOPIC, build_sync_payload(app.app_version), retain=True),
                call(SYNC_TOPIC, build_sync_payload(app.app_version), retain=True),
            ],
        )
        self.assertTrue(app.mqtt_connected.is_set())

    def test_sync_identity_remains_visible_when_database_is_unavailable(self):
        # DH Sync catalogs the App, not the connectivity of its DB subsystem.
        app = self.make_app()
        app.mqtt_connected = threading.Event()
        app.db_available = False
        app.db_status_observed = False
        app.db_static_available = False
        app.storage_available = False
        app.publish_json = Mock()
        app.publish_text = Mock()
        app._schedule_legacy_cleanup = Mock()
        client = Mock()

        app._on_connect(client, None, None, 0)

        app.publish_json.assert_any_call(
            SYNC_TOPIC, build_sync_payload(app.app_version), retain=True
        )
        app.publish_text.assert_any_call(
            APP_AVAILABILITY_TOPIC, "online", retain=True
        )
        app._publish_db_availability.assert_called_once_with()
        self.assertTrue(app.mqtt_connected.is_set())

    def test_failed_mqtt_connect_does_not_publish_sync(self):
        app = self.make_app()
        app.mqtt_connected = threading.Event()
        app.publish_json = Mock()
        client = Mock()

        app._on_connect(client, None, None, 5)

        app.publish_json.assert_not_called()
        client.subscribe.assert_not_called()
        self.assertFalse(app.mqtt_connected.is_set())

    def test_sync_announcement_uses_existing_qos1_publisher(self):
        app = self.make_app()
        app.mqtt_connected = threading.Event()
        app.mqtt_connected.set()
        app.client = Mock()
        app.client.publish.return_value.rc = 0
        payload = build_sync_payload(app.app_version)

        app.publish_json(SYNC_TOPIC, payload, retain=True)

        published = app.client.publish.call_args
        self.assertEqual(published.args[0], SYNC_TOPIC)
        self.assertEqual(published.kwargs, {"qos": 1, "retain": True})
        self.assertEqual(json.loads(published.args[1]), payload)

    def test_cleanup_release_does_not_subscribe_legacy_topics(self):
        app = self.make_app()
        app.mqtt_connected = threading.Event()
        app.db_available = True
        app.storage_available = True
        app.storage = types.SimpleNamespace(enabled=False)
        app.publish_json = Mock()
        app.publish_text = Mock()
        app._schedule_legacy_cleanup = Mock()
        client = Mock()

        app._on_connect(client, None, None, 0)

        subscribed = {
            call.args[0]
            for call in client.subscribe.call_args_list
        }
        self.assertNotIn(
            "DigitalHouses/Global/db_monitoring/refresh",
            subscribed,
        )
        self.assertNotIn(
            (
                "DigitalHouses/Global/db_monitoring/settings/"
                "disk_usage_threshold_percent/set"
            ),
            subscribed,
        )
        app._schedule_legacy_cleanup.assert_called_once_with()

    def test_cleanup_clears_retained_legacy_topics_before_marker(self):
        app = self.make_app()
        app.legacy_cleanup_pending = True
        app.legacy_cleanup_in_progress.set()
        app.mqtt_connected = threading.Event()
        app.mqtt_connected.set()
        app.stop_event = threading.Event()
        app.client = Mock()

        info = Mock()
        info.rc = 0
        info.is_published.return_value = True
        app.client.publish.return_value = info

        def complete(version):
            self.assertEqual(info.is_published.call_count, 10)
            self.assertEqual(info.wait_for_publish.call_count, 10)
            self.assertIn(APP_MODULE.LEGACY_DISCOVERY_TOPIC,
                          [c.args[0] for c in app.client.publish.call_args_list])

        with patch.object(APP_MODULE, "mark_cleanup_complete", side_effect=complete) as mark_complete:
            with self.assertLogs("test", level="INFO") as log:
                app._cleanup_legacy_identity()
        self.assertTrue(any("Legacy HA/MQTT identity cleanup completed" in line
                            for line in log.output))
        self.assertFalse(app.legacy_cleanup_pending)
        mark_complete.assert_called_once_with("0.1.16")
        self.assertEqual(app.client.publish.call_count, 10)
        for call in app.client.publish.call_args_list:
            self.assertEqual(call.args[1], "")
            self.assertEqual(call.kwargs["qos"], 1)
            self.assertTrue(call.kwargs["retain"])
        info.wait_for_publish.assert_called_with(timeout=5.0)

    def test_cleanup_ack_failure_does_not_commit_and_retries(self):
        for failure in ("not_queued", "not_acknowledged"):
            with self.subTest(failure=failure):
                app = self.make_app()
                app.legacy_cleanup_pending = True
                app.legacy_cleanup_in_progress.set()
                app.mqtt_connected = threading.Event()
                app.mqtt_connected.set()
                app.stop_event = Mock(wraps=threading.Event())
                app.stop_event.is_set.return_value = False
                app.client = Mock()
                info = Mock(rc=1 if failure == "not_queued" else 0)
                info.is_published.return_value = False
                app.client.publish.return_value = info
                app.stop_event.wait.side_effect = lambda *_: app.mqtt_connected.clear()
                with patch.object(APP_MODULE, "mark_cleanup_complete") as mark:
                    app._cleanup_legacy_identity()
                    mark.assert_not_called()
                    self.assertTrue(app.legacy_cleanup_pending)
                    self.assertFalse(app.legacy_cleanup_in_progress.is_set())
                    app.stop_event.wait.assert_called_once_with(60.0)
                    app.mqtt_connected.set()
                    info.rc = 0
                    info.is_published.return_value = True
                    app._cleanup_legacy_identity()
                    mark.assert_called_once_with(app.app_version)
                    self.assertFalse(app.legacy_cleanup_pending)

    def test_start_checks_cleanup_state_and_rejects_missing_version(self):
        with patch.dict(APP_MODULE.os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "APP_VERSION"):
                DatabaseMonitorApp()
        source = (APP_DIR / "app.py").read_text(encoding="utf-8")
        self.assertIn("cleanup_required()", source)

    def test_run_processes_pending_manual_refresh(self):
        app = self.make_app()
        app.config = types.SimpleNamespace(
            database=types.SimpleNamespace(
                engine='postgresql',
                username='user',
                host='db',
                port=5432,
                database='ha',
            ),
            publish_interval_minutes=1,
            timezone='Asia/Almaty',
            top_entities_limit=10,
            storage=types.SimpleNamespace(source='disabled'),
        )
        app.client = Mock()
        app.stop_event = threading.Event()
        app.manual_refresh = Mock()
        app.refresh_requested.set()
        app.collect_fast = Mock(side_effect=lambda: app.stop_event.set() or False)
        app.publish_text = Mock()

        with patch.dict('os.environ', {'MQTT_HOST': 'mqtt'}):
            app.run()

        app.manual_refresh.assert_called_once_with()

    def test_manual_refresh_collects_all_groups_and_publishes_state(self):
        app = self.make_app()

        app.manual_refresh()

        app.collect_fast.assert_called_once_with()
        app.collect_static.assert_called_once_with()
        app.collect_medium.assert_called_once_with()
        app.collect_slow.assert_called_once_with()
        app.collect_top_entities.assert_any_call('24h')
        app.collect_top_entities.assert_any_call('all_time')
        self.assertEqual(app.collect_top_entities.call_count, 2)
        app.collect_storage.assert_called_once_with()
        app.publish_state.assert_called_once_with()
        app.app_card.finish.assert_called_once_with(
            "refresh",
            error=None,
        )

    def test_successful_manual_refresh_updates_last_refresh_timestamp(self):
        app = self.make_app()

        with patch.object(APP_MODULE.time, 'time', return_value=1788876000), patch.object(
            APP_MODULE, 'iso_from_epoch', return_value='2026-09-08T12:00:00+00:00'
        ):
            app.manual_refresh()

        app.update_state.assert_called_once_with({
            'db_last_refresh': '2026-09-08T12:00:00+00:00'
        })

    def test_failed_manual_refresh_does_not_update_last_refresh_timestamp(self):
        app = self.make_app()
        app.collect_slow.return_value = False

        app.manual_refresh()

        app.update_state.assert_not_called()
        app.app_card.finish.assert_called_once_with(
            "refresh",
            error="Refresh completed with errors",
        )


if __name__ == '__main__':
    unittest.main()
