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
        self.supervisor.app_management_info.return_value={"slug":"local_"+ID,"version":"0.1.19","version_latest":"0.1.19","update_available":False}
        self.supervisor.restart_self.return_value=True
        self.release=Mock(return_value="0.1.20")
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
                    "0.1.19",{"require_z2m":False},clock=lambda:self.clock,supervisor_api=self.supervisor,release_fn=self.release)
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
                         ("dh-lib-runtime-v1.1.0","11e1a289390fe0b30059e1abae63a4a5e68befc8",VERSION))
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

    def test_check_dispatches_before_mqtt_projection_and_reconnect_does_not_execute(self):
        def submit(fn):
            self.assertEqual(self.svc.operations.snapshot()["card"]["state"],"running")
            self.assertEqual(self.svc.operations.snapshot()["card"]["operation"],"check")
            self.assertFalse(self.sent)
            return self.future
        self.svc.executor.submit.side_effect=submit
        self.press("check_updates")
        self.press("check_updates")
        self.svc.poll_operation()
        self.assertEqual(self.state("card")["state"],"running")
        self.assertEqual(self.state("check_state")["state"],"updating")
        self.svc.publish_snapshot()
        self.svc.executor.submit.assert_called_once()
        self.clock+=3
        self.future.set_result(self.svc.management.check())
        self.svc.step()
        self.assertEqual(self.state("latest_version"),"0.1.20")
        self.assertEqual(self.state("update_available"),"on")
        self.assertEqual(self.state("check_state")["duration_seconds"],3)
        self.assertEqual(self.svc.view()["card"]["state"],"success")
        self.assertEqual(self.svc.view()["latest_version"],"0.1.20")

    def test_default_worker_calls_shared_product_release(self):
        svc=Service(Engine(Store(Path(self.tmp.name)/"other.json")),"0.1.19",{"require_z2m":False},supervisor_api=self.supervisor)
        self.addCleanup(svc.executor.shutdown)
        with patch("dh_lib_runtime.management.latest_release",return_value="0.1.20") as release:
            self.assertEqual(svc.management.check()["latest_version"],"0.1.20")
            release.assert_called_once_with(ID)

    def test_safe_error_persistence_and_retry(self):
        self.press("check_updates")
        self.release.side_effect=RuntimeError("private diagnostic")
        self.future.set_result(self.svc.management.check())
        self.svc.step()
        self.assertEqual(self.state("card")["error"],"Stable release check failed")
        self.assertEqual(self.svc.view()["app_management"]["release_error"],"release_check_failed")
        self.assertEqual(self.svc.view()["app_management"]["supervisor_latest_version"],"0.1.19")
        self.clock+=100
        self.svc.step()
        self.assertEqual(self.state("card")["state"],"error")
        retry=Future()
        self.svc.executor.submit.return_value=retry
        self.release.side_effect=None
        self.press("check_updates")
        retry.set_result(self.svc.management.check())
        self.svc.step()
        self.assertEqual(self.state("check_state")["state"],"idle")
        self.assertEqual(self.svc.latest,"0.1.20")

    def test_live_worker_not_abandoned_on_mqtt_loss_or_timeout(self):
        self.press("check_updates")
        self.clock+=66
        self.svc.session=None
        self.svc.step()
        self.assertEqual(self.svc.active_operation,"check")
        self.press("check_updates")
        self.svc.executor.submit.assert_called_once()
        self.future.set_result(self.svc.management.check())
        self.svc.step()
        self.assertEqual(self.svc.latest,"0.1.20")
        self.assertEqual(self.svc.view()["card"]["state"],"success")

    def test_check_without_mqtt_partial_sources(self):
        self.svc.session=None
        self.supervisor.app_management_info.side_effect=OSError("private")
        self.svc.command("internal/check_version",{"confirm":True})
        with self.assertRaises(ContractError):
            self.svc.command("internal/check_version",{"confirm":True})
        self.future.set_result(self.svc.management.check())
        self.svc.step()
        m=self.svc.view()["app_management"]
        self.assertEqual((m["latest_version"],m["check_state"],m["supervisor_error"]),("0.1.20","partial","supervisor_check_failed"))
        self.assertIsNone(m["install_available"])

    def test_supervisor_waiting_and_native_update(self):
        m=self.svc.management.check()
        self.assertTrue(m["update_available"])
        self.assertFalse(m["install_available"])
        self.supervisor.app_management_info.return_value.update(version_latest="0.1.20",update_available=True)
        m=self.svc.management.check()
        self.assertTrue(m["install_available"])
        self.assertEqual(m["app_slug"],"local_"+ID)

    def test_restart_confirmation_duplicate_offline_and_latch(self):
        self.svc.session=None
        with self.assertRaises(ContractError):
            self.svc.command("internal/restart",{"confirm":False})
        self.svc.command("internal/restart",{"confirm":True})
        self.svc.executor.submit.assert_called_once_with(self.svc.management.restart,confirmed=True)
        with self.assertRaises(ContractError):
            self.svc.command("internal/restart",{"confirm":True})
        self.svc.update_view()
        self.assertEqual(self.svc.view()["app_management"]["operation"],"restarting")
        self.future.set_result(self.svc.management.restart(confirmed=True))
        self.svc.step()
        self.assertEqual(self.svc.view()["app_management"]["operation"],"restart_requested")
        with self.assertRaises(ContractError):
            self.svc.command("internal/restart",{"confirm":True})
        self.supervisor.restart_self.assert_called_once()

    def test_restart_unconfirmed_never_retried(self):
        self.svc.session=None
        self.supervisor.restart_self.side_effect=TimeoutError()
        self.svc.command("internal/restart",{"confirm":True})
        self.future.set_result(self.svc.management.restart(confirmed=True))
        self.svc.step()
        self.assertEqual(self.svc.view()["app_management"]["operation"],"restart_unconfirmed")
        with self.assertRaises(ContractError):
            self.svc.command("internal/restart",{"confirm":True})
        self.supervisor.restart_self.assert_called_once()

    def test_native_supervisor_api_paths_and_no_update(self):
        calls=[]
        class Response(io.BytesIO):
            status=200
        def opener(req,timeout):
            calls.append((req.get_method(),req.full_url,req.data))
            if req.get_method()=="GET":
                value={"result":"ok","data":{"slug":"local_"+ID,"version":"0.1.19","version_latest":"0.1.20","update_available":True,"options":{"secret":"not exposed"}}}
            else:
                value={"result":"ok"}
            return Response(json.dumps(value).encode())
        self.svc.management.supervisor=SupervisorAPI(token="fixture-token",opener=opener,timeout=1)
        self.svc.session=None
        self.svc.command("internal/check_version",{"confirm":True})
        self.future.set_result(self.svc.management.check())
        self.svc.step()
        self.assertTrue(self.svc.view()["app_management"]["install_available"])
        self.assertNotIn("options",self.svc.view()["app_management"])
        self.assertNotIn("secret",json.dumps(self.svc.view()))
        restart=Future()
        self.svc.executor.submit.return_value=restart
        self.svc.command("internal/restart",{"confirm":True})
        restart.set_result(self.svc.management.restart(confirmed=True))
        self.svc.step()
        self.assertEqual(self.svc.view()["app_management"]["operation"],"restart_requested")
        self.assertEqual(calls,[("GET","http://supervisor/addons/self/info",None),("POST","http://supervisor/addons/self/restart",b"{}")])

    def test_mqtt_projection_failure_does_not_block_check(self):
        self.svc.session.publish.side_effect=TransportError("offline")
        self.press("check_updates")
        self.svc.executor.submit.assert_called_once()
        self.future.set_result(self.svc.management.check())
        self.svc.poll_operation()
        self.assertEqual(self.svc.latest,"0.1.20")
        self.assertEqual(self.svc.operations.snapshot()["card"]["state"],"success")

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
        self.press("check_updates")
        self.release.return_value="0.1.18"
        self.future.set_result(self.svc.management.check())
        self.svc.step()
        self.assertEqual(self.state("update_available"),"off")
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
