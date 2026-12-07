import json
import tempfile
import unittest
import uuid
from pathlib import Path
import sys
from unittest.mock import Mock, patch
from io import BytesIO
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs" / "app"))
from dh_lib_telemetry import TelemetryClient, derive_identity, send_heartbeat, SCHEMA_VERSION, TELEMETRY_POLICY_VERSION, STATE_FILE
from telemetry import TelemetryRunner, canonical_release
import telemetry

MACHINE = "12" * 16
PRODUCT = "digitalhouses_internet_app"


class TelemetryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "telemetry.json"
        self.calls = []
        self.now = 1000
        self.status = 204

    def transport(self, payload, token, file_token):
        self.calls.append((payload, token, file_token))
        return self.status

    def client(self, **kw):
        args = dict(product=PRODUCT, version="0.1.1", enabled=True, released=True,
                    state_file=self.path, machine_id=lambda: MACHINE, transport=self.transport,
                    now_epoch=lambda: self.now, monotonic=lambda: self.now)
        args.update(kw)
        return TelemetryClient(**args)

    def test_canonical_adapter_and_protocol_endpoint(self):
        self.assertEqual(telemetry.PRODUCT, PRODUCT)
        self.assertIs(telemetry.TelemetryClient, TelemetryClient)
        self.assertEqual(SCHEMA_VERSION, 2)
        self.assertEqual(TELEMETRY_POLICY_VERSION, 3)
        self.assertEqual(STATE_FILE, Path("/data/telemetry.json"))
        with patch("dh_lib_telemetry.urllib.request.urlopen") as open_url:
            open_url.return_value.__enter__.return_value.status = 204
            self.assertEqual(send_heartbeat({"schema": 2}, "a" * 64, None), 204)
        request = open_url.call_args.args[0]
        self.assertEqual(request.full_url, "https://telemetry.digitalhouses.vip/v2/heartbeat")
        self.assertEqual(request.get_method(), "POST")

    def test_deterministic_product_scope(self):
        a = derive_identity(MACHINE, PRODUCT)
        self.assertEqual(a, derive_identity(MACHINE.upper(), PRODUCT))
        self.assertEqual(uuid.UUID(a[0]).version, 8)
        self.assertEqual(len(a[1]), 64)
        for other in (derive_identity(MACHINE, "digitalhouses_recorder_app"),
                      derive_identity("34"*16, PRODUCT)):
            self.assertNotEqual(a[0], other[0])
            self.assertNotEqual(a[1], other[1])

    def test_fresh_reinstall_and_restart(self):
        self.assertTrue(self.client().tick())
        payload, token, old_token = self.calls[-1]
        self.assertEqual(set(payload), {"schema","telemetry_policy_version","product","version","generated_id","file_id"})
        self.assertEqual(payload["schema"], 2)
        self.assertEqual(payload["telemetry_policy_version"], 3)
        self.assertIsNone(payload["file_id"])
        self.assertIsNone(old_token)
        state = json.loads(self.path.read_text())
        self.assertEqual(state["installation_id"], payload["generated_id"])
        self.assertTrue(self.client().tick())
        self.assertEqual(self.calls[-1][0]["file_id"], payload["generated_id"])
        self.path.unlink()
        self.assertTrue(self.client().tick())
        self.assertEqual(self.calls[-1][0]["generated_id"], payload["generated_id"])
        self.assertEqual(self.calls[-1][1], token)

    def test_old_identity_preserved_until_ack_and_retry(self):
        old = str(uuid.uuid4())
        token = "ab"*32
        self.path.write_text(json.dumps({"installation_id":old,"installation_token":token}))
        before = self.path.read_bytes()
        client = self.client()
        self.status = 503
        self.assertFalse(client.tick())
        self.assertEqual(self.calls[-1][0]["file_id"], old)
        self.assertEqual(self.calls[-1][2], token)
        self.assertEqual(self.path.read_bytes(), before)
        self.now += 3599
        self.assertFalse(client.tick())
        self.assertEqual(len(self.calls), 1)
        self.now += 1
        self.status = 204
        self.assertTrue(client.tick())
        self.assertEqual(json.loads(self.path.read_text())["installation_id"], self.calls[-1][0]["generated_id"])
        self.now += 86399
        self.assertFalse(client.tick())
        self.now += 1
        self.assertTrue(client.tick())

    def test_no_consent_or_unreleased(self):
        for settings in ({"enabled":False},{"released":False}):
            self.assertFalse(self.client(**settings).tick())
        self.assertFalse(self.path.exists())
        self.assertEqual(self.calls, [])

    def test_missing_machine_id(self):
        self.assertFalse(self.client(machine_id=lambda: None).tick())
        self.assertFalse(self.path.exists())
        self.assertEqual(self.calls, [])

    def test_corrupt_file(self):
        self.path.write_text("bad")
        self.status = 500
        self.assertFalse(self.client().tick())
        self.assertEqual(self.path.read_text(), "bad")
        self.status = 204
        self.assertTrue(self.client().tick())
        self.assertIsNone(self.calls[-1][0]["file_id"])

    def test_token_not_transmitted_when_ids_equal(self):
        self.client().tick()
        self.client().tick()
        self.assertIsNone(self.calls[-1][2])

    def test_legacy_file_without_token(self):
        self.path.write_text(json.dumps({"installation_id":str(uuid.uuid4())}))
        self.assertTrue(self.client().tick())
        self.assertIsNone(self.calls[-1][2])
        self.assertIsNotNone(self.calls[-1][0]["file_id"])

class AdapterTests(unittest.TestCase):
    def test_release_check_exact_published_tag(self):
        tag = PRODUCT + "-v0.1.29"
        for changes, expected in [({}, True), ({"draft": True}, False),
                                  ({"prerelease": True}, False),
                                  ({"tag_name": "wrong"}, False),
                                  ({"published_at": None}, False)]:
            record = dict(tag_name=tag, draft=False, prerelease=False, published_at="2026-11-29")
            record.update(changes)
            opener = Mock(return_value=BytesIO(json.dumps(record).encode()))
            self.assertEqual(canonical_release("0.1.29", opener=opener), expected)
            self.assertTrue(opener.call_args.args[0].full_url.endswith("/" + tag))
        opener = Mock()
        self.assertFalse(canonical_release("0.1.29-local", opener=opener))
        opener.assert_not_called()

    def test_worker_does_not_report_without_consent(self):
        client = Mock(enabled=False, released=False)
        check = Mock()
        runner = TelemetryRunner(client, release_check=check)
        runner._run()
        check.assert_not_called()
        client.tick.assert_not_called()

    def test_worker_only_ticks_after_release_verified(self):
        client = Mock(enabled=True, released=False, version="0.1.29")
        check = Mock(return_value=True)
        runner = TelemetryRunner(client, release_check=check)
        client.tick.side_effect = lambda: runner._stop.set()
        runner._run()
        check.assert_called_once_with("0.1.29")
        client.tick.assert_called_once()
        self.assertTrue(client.released)

    def test_worker_failure_does_not_tick_unreleased(self):
        client = Mock(enabled=True, released=False, version="0.1.29")
        for check in (Mock(return_value=False), Mock(side_effect=OSError("offline"))):
            runner = TelemetryRunner(client, release_check=check)
            runner._stop.wait = Mock(return_value=True)
            runner._run()
            runner._stop.wait.assert_called_once_with(3600)
            client.tick.assert_not_called()
