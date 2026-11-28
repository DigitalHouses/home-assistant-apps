"""App-side contract tests for pinned DH Lib Runtime, without production I/O."""
from concurrent.futures import Future
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from core import Engine, Store, ContractError
from discovery import CTRL, ID, state_topic
from dh_lib_runtime import VERSION
from runtime import TransportError
from service import Service


class RuntimeIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.clock=100.0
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
                    "0.1.19",{"require_z2m":False},clock=lambda:self.clock)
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
                         ("dh-lib-runtime-v1.0.0","51a0f5213c6fabafd297e0d7000bb42020dd72c6",VERSION))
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

    def test_check_publishes_before_dispatch_and_reconnect_does_not_execute(self):
        def submit(fn):
            self.assertEqual(self.state("card")["state"],"running")
            self.assertEqual(self.state("card")["operation"],"check")
            self.assertEqual(self.state("check_state")["state"],"updating")
            return self.future
        self.svc.executor.submit.side_effect=submit
        self.press("check_updates")
        self.press("check_updates")
        self.svc.publish_snapshot()
        self.svc.executor.submit.assert_called_once()
        self.clock+=3
        self.future.set_result("0.1.20")
        self.svc.step()
        self.assertEqual(self.state("latest_version"),"0.1.20")
        self.assertEqual(self.state("update_available"),"on")
        self.assertEqual(self.state("check_state")["duration_seconds"],3)
        self.assertEqual(self.svc.view()["card"]["state"],"success")
        self.assertEqual(self.svc.view()["latest_version"],"0.1.20")

    def test_default_worker_calls_shared_product_release(self):
        with patch("service.latest_release",return_value="0.1.20") as latest:
            self.assertEqual(self.svc.release_fn(),"0.1.20")
            latest.assert_called_once_with(ID)

    def test_safe_error_persistence_and_retry(self):
        self.press("check_updates")
        self.future.set_exception(RuntimeError("private diagnostic"))
        self.svc.step()
        self.assertEqual(self.state("card")["error"],"Stable release check failed")
        self.clock+=100
        self.svc.step()
        self.assertEqual(self.state("card")["state"],"error")
        retry=Future()
        self.svc.executor.submit.return_value=retry
        self.press("check_updates")
        retry.set_result("bad")
        self.svc.step()
        self.assertEqual(self.state("check_state")["state"],"error")
        self.assertIsNone(self.svc.latest)

    def test_stale_worker_not_reused_after_timeout_or_disconnect(self):
        self.press("check_updates")
        self.clock+=66
        self.svc.step()
        self.assertEqual(self.state("card")["error"],"Stable release check timed out")
        self.press("check_updates")
        self.svc.executor.submit.assert_called_once()
        self.future.set_result("9.9.9")
        self.svc.step()
        self.assertIsNone(self.svc.latest)
        retry=Future()
        self.svc.executor.submit.return_value=retry
        self.press("check_updates")
        self.svc.finish_operation("Connection lost")
        self.press("check_updates")
        self.assertEqual(self.svc.executor.submit.call_count,2)
        retry.set_result("8.8.8")
        self.svc.step()
        self.assertIsNone(self.svc.latest)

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
        self.future.set_result("0.1.18")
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
