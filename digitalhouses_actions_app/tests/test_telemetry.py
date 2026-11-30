"""Actions integration regression for shared Protocol 2 telemetry."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import types
import unittest
from unittest.mock import Mock, MagicMock, patch
import uuid

import yaml
from actions.runtime import Application
from actions.mqtt_ui import ROOT, PRODUCT_ID
from actions.telemetry import TelemetryClient, TelemetryRunner, canonical_release
from dh_lib_telemetry import derive_identity

APP = Path(__file__).resolve().parents[1]
MACHINE = "1234567890abcdef1234567890abcdef"
OLD_ID = str(uuid.UUID("915ffbf9-de75-4ba7-b3bb-845830177c01"))
OLD_TOKEN = "1f" * 32


class FakeMQTT:
    def __init__(self, **kwargs): self.published = []; self.subscriptions = []
    def will_set(self, *args, **kwargs): pass
    def reconnect_delay_set(self, **kwargs): pass
    def publish(self, *args, **kwargs):
        self.published.append((args, kwargs))
        return types.SimpleNamespace(rc=0)
    def subscribe(self, topic, **kwargs):
        self.subscriptions.append(topic)
        return (0, 1)


class TelemetryTests(unittest.TestCase):
    def test_config_default_and_entrypoint_gate(self):
        config = yaml.safe_load((APP/"config.yaml").read_text())
        self.assertFalse(config["options"]["telemetry_enabled"])
        self.assertEqual(config["schema"]["telemetry_enabled"], "bool")
        self.assertEqual(config["boot"], "manual")
        import app as entry
        for value in (False, None):
            with patch.dict("os.environ", {"APP_VERSION":"0.4.0"}), patch("pathlib.Path.read_text", return_value=json.dumps({"log_level":"info","telemetry_enabled":value})), patch("app.authorize", return_value=(False,False)), patch("app.Application") as runtime:
                self.assertEqual(entry.main(), 1)
                runtime.assert_not_called()

    def test_no_identity_or_runner_without_authorization(self):
        for value in (False, None):
            with TemporaryDirectory() as td, patch("actions.runtime.TelemetryClient") as client:
                options = Mock()
                options.read.return_value = {"switches":"[]","telemetry_enabled":value}
                app = Application(types.SimpleNamespace(Client=FakeMQTT), options=options,
                                  registry=Mock(), last_scan_path=Path(td)/"scan.json", version="0.4.0")
                self.assertIsNone(app.telemetry)
                client.assert_not_called()
                options.write.assert_not_called()

    def test_runtime_single_runner_no_delete_command(self):
        with TemporaryDirectory() as td, patch("actions.runtime.TelemetryClient") as client, patch("actions.runtime.TelemetryRunner") as runner:
            options = Mock()
            options.read.return_value = {"switches":"[]","telemetry_enabled":True}
            app = Application(types.SimpleNamespace(Client=FakeMQTT), options=options,
                              registry=Mock(), last_scan_path=Path(td)/"scan.json", version="0.4.0")
            client.assert_called_once_with(product=PRODUCT_ID, enabled=True, version="0.4.0", released=False)
            runner.assert_called_once_with(client.return_value)
            app._on_connect(None,None,None,0)
            self.assertNotIn(ROOT+"/command/delete_telemetry", app.client.subscriptions)
            app._on_message(None,None,types.SimpleNamespace(topic=ROOT+"/command/delete_telemetry",payload=b"DELETE",retain=False))
            client.return_value.delete.assert_not_called()

    def test_migrate_existing_file_only_on_http_204(self):
        with TemporaryDirectory() as td:
            path=Path(td)/"telemetry.json"
            old=json.dumps({"schema_version":1,"installation_id":OLD_ID,"installation_token":OLD_TOKEN,"telemetry_enabled":True})
            path.write_text(old)
            transport=Mock(return_value=422)
            clock=[1000.]
            t=TelemetryClient(product=PRODUCT_ID,version="0.4.0",enabled=True,released=True,
                              state_file=path,machine_id=lambda:MACHINE,transport=transport,
                              monotonic=lambda:clock[0],now_epoch=lambda:clock[0])
            self.assertFalse(t.tick())
            self.assertEqual(path.read_text(),old)
            self.assertFalse(t.tick())
            generated,token=derive_identity(MACHINE,PRODUCT_ID)
            transport.assert_called_once_with({"schema":2,"telemetry_policy_version":3,
                "product":PRODUCT_ID,"version":"0.4.0","generated_id":generated,"file_id":OLD_ID},token,OLD_TOKEN)
            transport.return_value=204
            clock[0]+=3600
            self.assertTrue(t.tick())
            self.assertEqual(json.loads(path.read_text())["installation_id"],generated)
            self.assertFalse(t.tick())
            self.assertNotIn(MACHINE,path.read_text())

    def test_disabled_and_unreleased_never_read_machine_or_transmit(self):
        for enabled,released in ((False,True),(True,False)):
            with TemporaryDirectory() as td:
                machine=Mock()
                transport=Mock()
                path=Path(td)/"telemetry.json"
                client=TelemetryClient(product=PRODUCT_ID,version="0.4.0",enabled=enabled,released=released,
                                       state_file=path,machine_id=machine,transport=transport)
                self.assertFalse(client.tick())
                machine.assert_not_called(); transport.assert_not_called()
                self.assertFalse(path.exists())

    def test_network_or_identity_failure_preserves_existing_file(self):
        with TemporaryDirectory() as td:
            path=Path(td)/"telemetry.json"
            path.write_text("legacy")
            transport=Mock(side_effect=OSError("offline"))
            client=TelemetryClient(product=PRODUCT_ID,version="0.4.0",enabled=True,released=True,
                                   state_file=path,machine_id=lambda:MACHINE,transport=transport)
            self.assertFalse(client.tick())
            self.assertFalse(client.tick())
            self.assertEqual(path.read_text(),"legacy")
            transport.assert_called_once()

    def test_delivery_failure_does_not_prevent_runtime(self):
        with TemporaryDirectory() as td, patch("actions.runtime.TelemetryClient",side_effect=OSError("read only")):
            options=Mock()
            options.read.return_value={"switches":"[]","telemetry_enabled":True}
            app=Application(types.SimpleNamespace(Client=FakeMQTT), options=options,
                            registry=Mock(),last_scan_path=Path(td)/"scan.json",version="0.4.0")
            self.assertIsNone(app.telemetry_runner)
            app._on_connect(None,None,None,0)
            self.assertTrue(any(args[0].endswith("/availability") and args[1]=="online" for args,_ in app.client.published))

    def test_release_gate_is_exact_and_no_latest_version_search(self):
        opener=MagicMock()
        self.assertFalse(canonical_release("0.4.0-local",opener=opener))
        opener.assert_not_called()
        response=opener.return_value.__enter__.return_value
        tag=PRODUCT_ID+"-v0.4.0"
        response.read.return_value=json.dumps({"tag_name":tag,"draft":False,"prerelease":False,"published_at":"2026-11-30T00:00:00Z"})
        self.assertTrue(canonical_release("0.4.0",opener=opener))
        self.assertTrue(opener.call_args.args[0].full_url.endswith("/releases/tags/"+tag))
        response.read.return_value=json.dumps({"tag_name":tag,"draft":False,"prerelease":True,"published_at":"2026-11-30T00:00:00Z"})
        self.assertFalse(canonical_release("0.4.0",opener=opener))

    def test_existing_worker_does_not_transmit_before_release_validation(self):
        client=Mock(enabled=True,released=False,version="0.4.0")
        release=Mock(return_value=False)
        runner=TelemetryRunner(client,release_check=release)
        runner._stop=Mock()
        runner._stop.is_set.return_value=False
        runner._stop.wait.return_value=True
        runner._run()
        release.assert_called_once_with("0.4.0")
        client.tick.assert_not_called()
