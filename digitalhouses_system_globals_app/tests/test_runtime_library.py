"""App-side contract tests for pinned DH Lib Runtime, without production I/O."""
from concurrent.futures import Future
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from core import Engine, Store, ContractError
from discovery import CTRL, ID, state_topic
from dh_lib_runtime import VERSION
from dh_lib_ha import SupervisorAPI
from runtime import TransportError
from service import Service


class RuntimeIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.clock=100.0
        self.supervisor=Mock()
        self.supervisor.restart_self.return_value=True
        self.svc=self.make_service()
        self.sent=[]
        self.svc.session=Mock()
        self.svc.session.publish.side_effect=self.sent.extend
        self.svc.session.messages=[]
        self.svc.probe=Mock()
        self.future=Future()
        self.svc.executor.submit=Mock(return_value=self.future)

    def make_service(self):
        svc=Service(Engine(Store(Path(self.tmp.name)/"state.json")),
                    "0.1.19",{"require_z2m":False},clock=lambda:self.clock,supervisor_api=self.supervisor)
        self.addCleanup(svc.executor.shutdown)
        return svc

    def state(self,key):
        return next(p.payload for p in reversed(self.sent) if p.topic==state_topic(key))

    def press(self,name):
        self.svc.command(CTRL+name,"PRESS")

    def test_pin(self):
        app=Path(__file__).resolve().parents[1]
        lock=json.loads((app/"dh-lib-runtime.lock.json").read_text())
        self.assertEqual((lock["tag"],lock["commit"],lock["version"]),
                         ("dh-lib-runtime-v1.2.0","ab7e14da895bd1ed98a38a2eefc28029e2b5a2c5",VERSION))
        lib=app/"rootfs/app/dh_lib_runtime"
        self.assertEqual(lock["files"],{p.name:hashlib.sha256(p.read_bytes()).hexdigest()
                                        for p in lib.glob("*.py")})

    def test_refresh_duplicate_completion_and_expiry(self):
        self.press("refresh")
        self.assertEqual(self.state("card")["operation"],"refresh")
        self.assertEqual(self.state("refresh_state")["state"],"updating")
        self.press("refresh")
        self.press("check_updates")
        self.svc.executor.submit.assert_not_called()
        self.clock+=2
        for key in self.svc.gates.required:
            self.svc.gates.prove(key,self.clock)
        self.svc.step()
        self.assertEqual(self.svc.view()["card"]["state"],"success")
        self.assertEqual(self.state("refresh_state")["duration_seconds"],2)
        self.assertIsNotNone(self.svc.last_refresh)
        self.clock+=4.99
        self.svc.step()
        self.assertEqual(self.state("card")["state"],"success")
        self.clock+=.01
        self.svc.step()
        self.assertEqual(self.state("card")["state"],"idle")
        self.assertEqual(self.state("refresh_state")["duration_seconds"],2)

    def test_retired_mqtt_contract_no_network_or_work(self):
        from discovery import discovery, retired_discovery, RETIRED_ENTITIES, DISCOVERY
        from ingress import ALLOWED
        retired={"latest_version":"sensor","update_available":"binary_sensor","check_state":"sensor","check_updates":"button"}
        self.assertTrue(set(retired.items())<=set(RETIRED_ENTITIES))
        final=discovery("0.1.25")["components"]
        removal=retired_discovery("0.1.25")["components"]
        for name,kind in retired.items():
            self.assertNotIn(name,final)
            self.assertEqual(removal[name],{"platform":kind})
        self.svc.publish_snapshot()
        for name in retired:
            self.assertEqual(self.state(name),"")
        self.assertNotIn("internal/check_version",ALLOWED)
        self.assertNotIn(CTRL+"check_updates",ALLOWED)
        self.svc.session=None
        with patch("dh_lib_runtime.management.latest_release",side_effect=AssertionError("release lookup")) as lookup:
            self.press("check_updates")
            self.svc.step()
            lookup.assert_not_called()
        self.svc.executor.submit.assert_not_called()
        self.supervisor.assert_not_called()
        self.assertFalse(self.supervisor.mock_calls)
        self.assertEqual(self.svc.view()["app_management"],{"installed_version":"0.1.19","operation":"idle","restart_error":None})
        self.assertNotIn("latest_version",self.svc.view())
        self.assertEqual(set(self.svc.operations.snapshot()["operations"]),{"refresh"})
        self.assertFalse(hasattr(self.svc.app_lifecycle,"check"))

    def test_restart_confirmation_duplicate_offline_and_latch(self):
        self.svc.session=None
        with self.assertRaises(ContractError):
            self.svc.command("internal/restart",{"confirm":False})
        self.svc.command("internal/restart",{"confirm":True})
        self.svc.executor.submit.assert_called_once_with(self.svc.app_lifecycle.restart,confirmed=True)
        with self.assertRaises(ContractError):
            self.svc.command("internal/restart",{"confirm":True})
        self.svc.update_view()
        self.assertEqual(self.svc.view()["app_management"]["operation"],"restarting")
        self.future.set_result(self.svc.app_lifecycle.restart(confirmed=True))
        self.svc.step()
        self.assertEqual(self.svc.view()["app_management"]["operation"],"restart_requested")
        with self.assertRaises(ContractError):
            self.svc.command("internal/restart",{"confirm":True})
        self.supervisor.restart_self.assert_called_once()

    def test_restart_unconfirmed_never_retried(self):
        self.svc.session=None
        self.supervisor.restart_self.side_effect=TimeoutError()
        self.svc.command("internal/restart",{"confirm":True})
        self.future.set_result(self.svc.app_lifecycle.restart(confirmed=True))
        self.svc.step()
        self.assertEqual(self.svc.view()["app_management"]["operation"],"restart_unconfirmed")
        with self.assertRaises(ContractError):
            self.svc.command("internal/restart",{"confirm":True})
        self.supervisor.restart_self.assert_called_once()

    def test_native_supervisor_restart_only(self):
        calls=[]
        class Response(io.BytesIO):
            status=200
        def opener(req,timeout):
            calls.append((req.get_method(),req.full_url,req.data))
            return Response(b'{"result":"ok"}')
        self.svc.app_lifecycle.supervisor=SupervisorAPI(token="fixture-token",opener=opener,timeout=1)
        self.svc.session=None
        self.svc.update_view()
        self.assertEqual(calls,[])
        self.svc.command("internal/restart",{"confirm":True})
        self.future.set_result(self.svc.app_lifecycle.restart(confirmed=True))
        self.svc.step()
        self.assertEqual(self.svc.view()["app_management"]["operation"],"restart_requested")
        self.assertEqual(calls,[("POST","http://supervisor/addons/self/restart",b"{}")])

    def test_refresh_error_and_restart(self):
        self.press("refresh")
        self.clock+=26
        self.svc.step()
        self.assertEqual(self.state("card")["state"],"error")
        self.assertEqual(self.state("refresh_state")["error"],"Required readiness probes did not complete")
        self.press("refresh")
        self.assertEqual(self.state("card")["state"],"running")
        fresh=self.make_service()
        self.assertEqual(fresh.view()["card"]["state"],"idle")
        self.assertIsNone(fresh.active_operation)
        self.assertEqual(fresh.operations.snapshot()["operations"]["refresh"]["state"],"idle")

    def test_expiry_while_offline_and_no_new_work(self):
        self.press("refresh")
        self.clock+=1
        for key in self.svc.gates.required:
            self.svc.gates.prove(key,self.clock)
        self.svc.step()
        self.assertEqual(self.state("card")["state"],"success")
        self.svc.session=None
        self.clock+=5
        self.svc.step()
        self.assertEqual(self.svc.view()["card"]["state"],"idle")
        with self.assertRaises(ContractError):
            self.press("refresh")
        self.assertIsNone(self.svc.active_operation)

    def test_required_publication_failure_is_not_success(self):
        self.press("refresh")
        self.clock+=1
        for key in self.svc.gates.required:
            self.svc.gates.prove(key,self.clock)
        def publish(pubs):
            if any(p.topic==state_topic("last_refresh") for p in pubs):
                raise TransportError("publish failed")
            self.sent.extend(pubs)
        self.svc.session.publish.side_effect=publish
        with self.assertRaises(TransportError):
            self.svc.poll_operation()
        self.assertEqual(self.svc.active_operation,"refresh")
        self.svc.session=None
        self.svc.finish_operation("Connection lost")
        self.assertEqual(self.svc.operations.snapshot()["card"]["state"],"error")


if __name__=="__main__":
    unittest.main()
