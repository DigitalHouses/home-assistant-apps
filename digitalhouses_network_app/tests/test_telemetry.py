"""Network App Protocol 2 adapter and legacy state regression tests; no real HTTP."""
import importlib
import json
import os
import sys
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import Mock, patch

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "rootfs/app"))
import telemetry
from dh_lib_telemetry import TelemetryClient, derive_identity

MACHINE = "1234567890abcdef1234567890abcdef"
OLD_ID = "e5c079fc-3bb6-49b9-9eb8-b437d668ac32"
OLD_TOKEN = "ab" * 32


class TestTelemetry(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name) / "telemetry.json"
        self.transport = Mock(return_value=204)
        self.machine_id = Mock(return_value=MACHINE)
        self.clock = 1000.0

    def client(self, enabled=True, released=True):
        return TelemetryClient(product=telemetry.PRODUCT, version="0.1.34",
                               enabled=enabled, released=released, state_file=self.state,
                               machine_id=self.machine_id, transport=self.transport,
                               now_epoch=lambda: self.clock, monotonic=lambda: self.clock)

    def legacy(self):
        self.state.write_text(json.dumps({"schema_version": 1,
            "installation_id": OLD_ID, "installation_token": OLD_TOKEN,
            "last_success": 500, "last_version": "0.1.33"}))
        return self.state.read_bytes()

    def test_disabled_or_unreleased_does_not_read_identity_or_send(self):
        original = self.legacy()
        self.assertFalse(self.client(enabled=False).tick())
        self.assertFalse(self.client(released=False).tick())
        self.machine_id.assert_not_called()
        self.transport.assert_not_called()
        self.assertEqual(self.state.read_bytes(), original)

    def test_migration_exact_payload_and_old_token_only_after_204(self):
        original = self.legacy()
        client = self.client()
        self.transport.return_value = 503
        self.assertFalse(client.tick())
        self.assertEqual(self.state.read_bytes(), original)
        generated, token = derive_identity(MACHINE, telemetry.PRODUCT)
        expected = {"schema": 2, "telemetry_policy_version": 3,
                    "product": telemetry.PRODUCT, "version": "0.1.34",
                    "generated_id": generated, "file_id": OLD_ID}
        self.transport.assert_called_once_with(expected, token, OLD_TOKEN)
        self.assertEqual(uuid.UUID(generated).version, 8)
        self.clock += 3599
        self.assertFalse(client.tick())
        self.clock += 1
        self.transport.return_value = 204
        self.assertTrue(client.tick())
        state = json.loads(self.state.read_text())
        self.assertEqual(state["installation_id"], generated)
        self.assertEqual(state["installation_token"], token)
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o600)
        self.transport.reset_mock()
        self.assertFalse(client.tick())
        self.clock += 86400
        self.assertTrue(client.tick())
        self.transport.assert_called_once_with(dict(expected, file_id=generated), token, None)

    def test_fresh_and_restart_use_same_generated_identity(self):
        client = self.client()
        self.assertTrue(client.tick())
        self.assertIsNone(self.transport.call_args.args[0]["file_id"])
        before = json.loads(self.state.read_text())["installation_id"]
        self.assertTrue(self.client().tick())
        payload, _, old_token = self.transport.call_args.args
        self.assertEqual(payload["file_id"], before)
        self.assertEqual(payload["generated_id"], before)
        self.assertIsNone(old_token)

    def test_disabled_worker_never_creates_client_or_checks_release(self):
        with patch.dict(os.environ, {"DH_TELEMETRY_ENABLED": "false"}), \
             patch.object(telemetry, "TelemetryClient") as factory, \
             patch.object(telemetry, "canonical_release") as check:
            telemetry.run_forever()
        factory.assert_not_called()
        check.assert_not_called()

    def test_local_version_never_queries_github(self):
        with patch.object(telemetry.urllib.request, "urlopen") as urlopen:
            self.assertFalse(telemetry.canonical_release("0.1.34-local"))
        urlopen.assert_not_called()

    def test_release_check_requires_published_stable_tag(self):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        tag = telemetry.PRODUCT + "-v0.1.34"
        with patch.object(telemetry.urllib.request, "urlopen", return_value=response):
            for draft, prerelease, expected in ((False, False, True),
                                               (True, False, False), (False, True, False)):
                response.read.return_value = json.dumps({"tag_name": tag,
                    "draft": draft, "prerelease": prerelease})
                self.assertEqual(telemetry.canonical_release("0.1.34"), expected)

    def test_launcher_refusal_starts_nothing_and_acceptance_reuses_workers(self):
        launcher = APP / "rootfs/run.sh"
        script = r"""
bashio::config.true() { [[ "$CONSENT" == true ]]; }
bashio::app.ingress_port() { echo 8099; }
bashio::config() { echo 60; }
bashio::services.available() { return 1; }
bashio::log.error() { echo "REFUSAL: $*"; }
bashio::log.info() { :; }
python3() { echo "PYTHON $*"; }
exec() { echo "EXEC $*"; wait; }
source "$1"
"""
        for consent, status in (("false", 1), ("true", 0)):
            with self.subTest(consent=consent):
                run = subprocess.run(
                    ["bash", "-c", script, "test", str(launcher)],
                    env=dict(os.environ, APP_VERSION="0.1.34", CONSENT=consent),
                    capture_output=True, text=True, timeout=10,
                )
                self.assertEqual(run.returncode, status, run.stderr)
                if consent == "false":
                    self.assertIn("REFUSAL:", run.stdout)
                    self.assertNotIn("PYTHON ", run.stdout)
                    self.assertNotIn("EXEC ", run.stdout)
                else:
                    self.assertNotIn("REFUSAL:", run.stdout)
                    for marker in ("PYTHON /app/preflight.py", "PYTHON /app/mqtt_events.py",
                                   "PYTHON /app/telemetry.py", "EXEC /usr/local/bin/dh-network"):
                        self.assertEqual(run.stdout.count(marker), 1, run.stdout)

    def test_launcher_and_consent_contract_preserved(self):
        launcher = (APP / "rootfs/run.sh").read_text()
        gate = "if ! bashio::config.true 'telemetry_enabled'; then"
        self.assertIn(gate, launcher)
        self.assertIn('export DH_TELEMETRY_ENABLED="true"', launcher)
        self.assertEqual(launcher.count("python3 /app/telemetry.py &"), 1)
        self.assertEqual(launcher.count("python3 /app/mqtt_events.py &"), 1)
        self.assertIn("exec /usr/local/bin/dh-network", launcher)
        self.assertLess(launcher.index(gate), launcher.index("python3 /app/preflight.py"))
        self.assertLess(launcher.index("exit 1"), launcher.index("python3 /app/mqtt_events.py &"))
        cfg = (APP / "config.yaml").read_text()
        self.assertIn("telemetry_enabled: false", cfg)
        self.assertIn("telemetry_enabled: bool", cfg)
        for lang in ("en", "ru"):
            loc = (APP / "translations" / f"{lang}.yaml").read_text()
            self.assertIn("Policy 3", loc)
            self.assertIn("PRODUCT_TELEMETRY_POLICY.md", loc)
        registry = json.loads((APP.parent / "digitalhouses-stats/digitalhouses_stats/product_registry.json").read_text())
        product = next(x for x in registry["products"] if x["id"] == telemetry.PRODUCT)
        self.assertIs(product["telemetry_allowed"], True)


if __name__ == "__main__":
    unittest.main()
