import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock

from app import BASE, device_discovery, notify_package_changes
from auto_sync import AutoSync
from restart_required import RestartRequired, core_started_at
from test_auto_sync import FakeBackend, CLAIMS, PACKAGE_NEW, VIEW


class RestartTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "ha"
        self.root.mkdir()
        (self.root / "configuration.yaml").write_text("homeassistant:\n  packages: !include_dir_merge_named packages/\n")
        self.data = Path(self.tmp.name) / "data"
        self.backend = FakeBackend()
        self.auto = AutoSync(self.root, self.data, backend=self.backend)
        self.core = Mock()
        self.core.config.return_value = {"state": "RUNNING"}

    def boot(self, stamp):
        (self.root / ".ha_run.lock").write_text(json.dumps({"version": 1, "pid": 100, "start_ts": stamp}))

    def test_package_change_survives_sync_and_app_restart(self):
        self.boot(time.time()-100)
        self.assertTrue(self.auto.sync(CLAIMS)["restart_required"])
        self.assertTrue(self.auto.sync(CLAIMS)["restart_required"])
        tracker = RestartRequired(self.root, self.data)
        self.assertEqual(len(tracker.snapshot()), 1)
        self.assertFalse(tracker.confirm(self.core))
        self.assertEqual(len(tracker.snapshot()), 1)

    def test_only_new_running_core_clears(self):
        self.auto.sync(CLAIMS)
        tracker = self.auto.restart
        time.sleep(.01)
        self.boot(time.time())
        self.core.config.return_value = {"state": "STARTING"}
        self.assertFalse(tracker.confirm(self.core))
        self.core.config.return_value = {"state": "RUNNING", "recovery_mode": True}
        self.assertFalse(tracker.confirm(self.core))
        self.core.config.return_value = {"state": "RUNNING"}
        self.assertEqual(len(tracker.confirm(self.core)), 1)
        self.assertFalse(tracker.snapshot())
        self.assertFalse(RestartRequired(self.root, self.data).snapshot())

    def test_new_package_after_boot_is_not_cleared(self):
        self.auto.sync(CLAIMS)
        time.sleep(.01)
        self.boot(time.time())
        time.sleep(.01)
        self.backend.raw["example/packages/common/dh_example_package.yaml"] = PACKAGE_NEW
        self.auto.sync(CLAIMS)
        tracker = self.auto.restart
        self.assertEqual(len(tracker.snapshot()), 2)
        self.assertEqual(len(tracker.confirm(self.core)), 1)
        self.assertEqual(len(tracker.snapshot()), 1)
        self.assertFalse(tracker.confirm(self.core))

    def test_unavailable_or_invalid_boot_evidence(self):
        self.auto.sync(CLAIMS)
        self.assertFalse(self.auto.restart.confirm(self.core))
        self.boot(time.time()+100)
        self.assertIsNone(core_started_at(self.root,self.core))
        self.boot(time.time())
        self.core.config.side_effect = OSError()
        self.assertFalse(self.auto.restart.confirm(self.core))
        self.assertTrue(self.auto.status()["restart_required"])

    def test_dashboard_only_and_unchanged_do_not_require_restart(self):
        self.backend.raw.pop("example/packages/common/dh_example_package.yaml")
        self.assertFalse(self.auto.sync(CLAIMS)["restart_required"])
        self.backend.raw["example/dashboards/ru/10_first.yaml"] = VIEW.replace(b"First",b"Second")
        self.assertFalse(self.auto.sync(CLAIMS)["restart_required"])

    def test_event_and_optional_notification(self):
        mqtt,journal,core = Mock(),Mock(),Mock()
        factory = Mock(return_value=core)
        notify_package_changes(mqtt,journal,[],core_factory=factory)
        mqtt.publish.assert_not_called()
        core.call_service.assert_not_called()
        notify_package_changes(mqtt,journal,[{"path":"packages/dh/a.yaml"},{"path":"packages/dh/a.yaml"}],core_factory=factory)
        topic, body = mqtt.publish.call_args.args
        self.assertEqual(topic, BASE+"/restart_required/event")
        self.assertEqual(json.loads(body),{"event_type":"restart_required","packages":["packages/dh/a.yaml"]})
        self.assertEqual(mqtt.publish.call_args.kwargs,{"qos":1,"retain":False})
        self.assertEqual(core.call_service.call_args.args[:2],("script","write2admins"))
        self.assertIn("packages/dh/a.yaml",core.call_service.call_args.args[2]["message"])
        core.call_service.side_effect=OSError()
        notify_package_changes(mqtt,journal,[{"path":"packages/dh/b.yaml"}],core_factory=factory)
        journal.record.assert_called_with("admin_notification_unavailable",level="warning")

    def test_discovery(self):
        components = device_discovery()["components"]
        self.assertEqual(components["restart_required"]["platform"],"binary_sensor")
        self.assertEqual(components["restart_event"]["event_types"],["restart_required"])

if __name__ == "__main__":
    unittest.main()
