"""Isolated Internet runtime regressions; no HA, MQTT, or network traffic."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from test_consent import internet_app

APP = Path(__file__).resolve().parents[1]


class RuntimeContractTests(unittest.TestCase):
    def test_version_is_required_at_python_and_shell_entrypoints(self):
        env = {"PATH": os.environ["PATH"], "PYTHONPATH": str(APP / "rootfs/app"),
               "PYTHONDONTWRITEBYTECODE": "1"}
        for version in (None, "", "unknown", "bad"):
            with self.subTest(version=version):
                local = dict(env)
                if version is not None:
                    local["APP_VERSION"] = version
                result = subprocess.run([sys.executable, "-c", "import app"], env=local,
                                        capture_output=True, text=True, timeout=10)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("APP_VERSION must be a valid semantic version", result.stderr)
        result = subprocess.run([sys.executable, "-c", "import app; print(app.APP_VERSION)"],
                                env=dict(env, APP_VERSION="12.34.56"),
                                capture_output=True, text=True, timeout=10, check=True)
        self.assertEqual(result.stdout.strip(), "12.34.56")
        result = subprocess.run(["bash", str(APP / "rootfs/run.sh")], env=env,
                                capture_output=True, text=True, timeout=5)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("APP_VERSION is required", result.stderr)

    def test_probe_failure_is_unknown_without_incident_or_recovery(self):
        runtime = Mock()
        runtime.config = SimpleNamespace(router_ip="192.0.2.1",
            connectivity=SimpleNamespace(timeout_seconds=2, interval_seconds=10))
        runtime.lock = threading.RLock()
        runtime.connectivity_observed = True
        runtime.stop_app.is_set.side_effect = [False, True]
        runtime.recovery_thread = None
        runtime.mqtt.is_connected.return_value = False
        with patch.dict(os.environ, {"MQTT_HOST": "fixture", "MQTT_PORT": "1883"}), \
             patch.object(internet_app.threading, "Thread"), \
             patch.object(internet_app, "sample", side_effect=internet_app.ConnectivityProbeError("fixture")):
            internet_app.InternetApp.run(runtime)
        self.assertIs(runtime.connectivity_observed, False)
        runtime._observe.assert_not_called()
        runtime._ensure_recovery.assert_not_called()
        runtime._event.assert_not_called()
        runtime._publish_state.assert_called_once()
        runtime._publish_problems.assert_called_once()

    def test_state_payload_reports_observation_and_event_producer_validates(self):
        runtime = Mock()
        runtime.lock = threading.RLock()
        runtime.connectivity_observed = False
        runtime.snapshot = internet_app.ConnectivitySnapshot(False, False)
        runtime.started_at = "2026-12-07T00:00:00+00:00"
        runtime.speedtest = {}
        runtime.config.recovery = SimpleNamespace(enabled=False, mode="smart")
        runtime.recovery_state = "idle"
        runtime.recovery_cycle = runtime.recovery_countdown = 0
        for observed in (False, True):
            with self.subTest(observed=observed):
                runtime.connectivity_observed = observed
                payload = internet_app.InternetApp._state_payload(runtime)
                self.assertIs(payload["connectivity_observed"], observed)
        runtime.mqtt.is_connected.return_value = True
        with self.assertRaises(ValueError):
            internet_app.InternetApp._event(runtime, "connection_lost")
        runtime.mqtt.publish.assert_not_called()
        internet_app.InternetApp._event(runtime, "connection_lost", router_up=True, attempts=3)
        call = runtime.mqtt.publish.call_args
        event = json.loads(call.args[1])
        self.assertEqual(event["schema_version"], 2)
        self.assertEqual(call.args[0], internet_app.TOPICS["event"])
        self.assertEqual(call.kwargs, {"qos": 1, "retain": False})

    def test_contract_data_error_is_visible_and_legacy_delete_command_absent(self):
        with patch.object(internet_app, "InternetApp", side_effect=internet_app.ContractDataError("fixture")):
            with self.assertRaisesRegex(SystemExit, "Contract data error: fixture"):
                internet_app.main()
        for name in ("app.py", "discovery.py"):
            self.assertNotIn('"DELETE_TELEMETRY"', (APP / "rootfs/app" / name).read_text())
