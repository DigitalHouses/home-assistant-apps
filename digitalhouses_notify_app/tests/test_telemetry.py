"""Offline integration checks. Never contact production telemetry."""
import json
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch, Mock
from telemetry import TelemetryRunner, canonical_release, PRODUCT
from dh_lib_telemetry import TelemetryClient, derive_identity, VERSION

class TelemetryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "telemetry.json"
        self.machine = "12" * 16
        self.old_id = str(uuid.uuid4())
        self.old_token = "ab" * 32
        self.old = json.dumps({"schema_version":1,"installation_id":self.old_id,"installation_token":self.old_token,"telemetry_enabled":True})
        self.path.write_text(self.old)
        self.transport = Mock(return_value=204)

    def client(self, **kwargs):
        return TelemetryClient(**dict(dict(product=PRODUCT, version="0.1.0", enabled=True, released=True,
            state_file=self.path, machine_id=lambda:self.machine, transport=self.transport), **kwargs))

    def test_pinned_protocol_and_existing_state(self):
        self.assertEqual(VERSION,"1.1.0")
        self.assertEqual(PRODUCT, "digitalhouses_notify_app")
        self.assertNotEqual(derive_identity(self.machine, PRODUCT),
                            derive_identity(self.machine, "digitalhouses_system_globals_app"))
        c=self.client()
        self.assertTrue(c.tick())
        generated, token=derive_identity(self.machine, PRODUCT)
        self.transport.assert_called_once_with({"schema":2,"telemetry_policy_version":3,"product":PRODUCT,
            "version":"0.1.0","generated_id":generated,"file_id":self.old_id},token,self.old_token)
        self.assertEqual(json.loads(self.path.read_text())["installation_id"],generated)
        self.assertEqual(c.delivery_status,"ok")

    def test_failure_preserves_existing_file(self):
        self.transport.return_value=503
        c=self.client()
        self.assertFalse(c.tick())
        self.assertEqual(c.delivery_status,"warning")
        self.assertEqual(self.path.read_text(),self.old)

    def test_reproducible_after_restart_upgrade_and_missing_file(self):
        self.assertTrue(self.client().tick())
        saved=json.loads(self.path.read_text())
        self.assertTrue(self.client(version="0.1.1").tick())
        updated=json.loads(self.path.read_text())
        self.path.unlink()
        self.assertTrue(self.client().tick())
        restored=json.loads(self.path.read_text())
        for key in ("installation_id","installation_token"):
            self.assertEqual(saved[key],updated[key])
            self.assertEqual(saved[key],restored[key])
        self.assertNotEqual(derive_identity(self.machine, PRODUCT),derive_identity("34"*16,PRODUCT))

    def test_consent_and_release_gate_do_not_send(self):
        for kwargs in ({"enabled":False},{"released":False}):
            self.assertFalse(self.client(**kwargs).tick())
        self.transport.assert_not_called()
        self.assertEqual(self.path.read_text(),self.old)

    def test_worker_owns_no_protocol_and_checks_release(self):
        with patch("telemetry.TelemetryClient", return_value=self.client(released=False)) as factory:
            runner=TelemetryRunner(enabled=True,version="0.1.0",release_check=lambda v:True)
            factory.assert_called_once_with(product=PRODUCT,version="0.1.0",enabled=True,released=False)
            with patch.object(runner.client,"tick",side_effect=runner._stop.set) as tick:
                runner._run()
            tick.assert_called_once()
            self.assertTrue(runner.client.released)

    def test_release_gate_checks_exact_published_tag(self):
        response=Mock()
        response.__enter__=Mock(return_value=response)
        response.__exit__=Mock(return_value=False)
        response.read.return_value=json.dumps({"tag_name":PRODUCT+"-v0.1.0","draft":False,"prerelease":False})
        with patch("telemetry.urllib.request.urlopen",return_value=response) as call:
            self.assertTrue(canonical_release("0.1.0"))
            self.assertTrue(call.call_args.args[0].full_url.endswith("/releases/tags/"+PRODUCT+"-v0.1.0"))
            self.assertFalse(canonical_release("0.1.0-local"))
            response.read.return_value=json.dumps({"tag_name":PRODUCT+"-v0.1.0","draft":True,"prerelease":False})
            self.assertFalse(canonical_release("0.1.0"))

    def test_service_denied_consent_does_not_initialize_runtime(self):
        import service
        with patch.object(service.Path, "read_text", return_value=json.dumps({
                "telemetry_enabled": False
                })), patch.object(service, "HAClient") as ha_client, patch.object(service, "serve") as serve:
            service.main()
            ha_client.assert_not_called()
            serve.assert_not_called()
