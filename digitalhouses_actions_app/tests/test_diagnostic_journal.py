"""Diagnostic journal must not affect action state or its persisted history."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock
import hashlib
import json

from actions.diagnostics import make_journal, record_action_change
from actions.event_log import EventLog
from actions.runtime import Application
from dh_lib_journal.http import get
from test_runtime_manual_only import FakeClient


class DiagnosticJournalTests(TestCase):
    def test_pinned_package(self):
        root=Path(__file__).resolve().parents[1]
        lock=json.loads((root/"dh-lib-journal.lock.json").read_text())
        self.assertEqual(lock["version"],"2.1.0")
        for name,digest in lock["files"].items():
            self.assertEqual(hashlib.sha256((root/"rootfs/app/dh_lib_journal"/name).read_bytes()).hexdigest(),digest)

    def test_clear_diagnostics_never_clears_action_history_or_pending(self):
        with TemporaryDirectory() as td:
            path=Path(td)
            actions=EventLog(path/"actions_log.sqlite3")
            journal=make_journal(path/"journal.sqlite3")
            try:
                rid=actions.press("z2m","button","single",["light.room"])
                actions.sent(rid,"light.room",("z2m","room"),"off","on")
                journal.start("0.4.0")
                journal.record("success","mqtt_connected")
                self.assertTrue(journal.clear())
                self.assertTrue(actions.active_target("light.room"))
                actions.observe(("z2m","room"),"on")
                self.assertEqual(actions.snapshot()["rows"][0]["targets"]["light.room"]["status"],"confirmed")
            finally:
                actions.close(); journal.close()
            restored=EventLog(path/"actions_log.sqlite3")
            try:
                self.assertEqual(restored.snapshot()["rows"][0]["targets"]["light.room"]["status"],"confirmed")
            finally:
                restored.close()

    def test_diagnostic_failure_does_not_block_mqtt_or_control(self):
        with TemporaryDirectory() as td:
            journal=Mock()
            journal.record.side_effect=OSError("offline")
            options=Mock()
            options.read.return_value={"switches":"[]"}
            app=Application(SimpleNamespace(Client=FakeClient),options=options,registry=Mock(),
                            last_scan_path=Path(td)/"scan.json",version="0.4.0",journal=journal)
            app._on_connect(None,None,None,0)
            self.assertTrue(any(topic.endswith("/availability") and body=="online" for topic,body,_ in app.client.published))
            app._mqtt_diagnostic("connected")
            journal.record.assert_called_once()

    def test_common_routes_localization_and_timezone_fallback(self):
        with TemporaryDirectory() as td:
            journal=make_journal(Path(td)/"journal.sqlite3")
            try:
                journal.record("success","mqtt_connected")
                data,_,_=get(journal,"/api/log?lang=en",None)
                self.assertTrue(data["timezone_fallback"])
                self.assertEqual(data["rows"][0]["message"],"MQTT connected")
                data,_,_=get(journal,"/api/log?lang=ru","Asia/Almaty")
                self.assertEqual(data["timezone"],"Asia/Almaty")
                self.assertFalse(data["timezone_fallback"])
                self.assertEqual(data["rows"][0]["message"],"MQTT подключён")
                body,_,_=get(journal,"/log","Asia/Almaty")
                self.assertIn(b"dh-lib-journal.js",body)
            finally:
                journal.close()

    def test_live_ledger_transitions_in_common_log(self):
        with TemporaryDirectory() as td:
            path=Path(td)
            journal=make_journal(path/"journal.sqlite3")
            options=Mock()
            options.read.return_value={"switches":"[]"}
            app=Application(SimpleNamespace(Client=FakeClient),options=options,registry=Mock(),
                            last_scan_path=path/"scan.json",version="0.4.4",journal=journal,
                            event_log_path=path/"actions_log.sqlite3")
            actions=app.event_log
            try:
                rid=actions.press("z2m","button","single",["light.room","light.other"])
                actions.sent(rid,"light.room",("z2m","room"),"off","on")
                actions.sent(rid,"light.other",("z2m","other"),"on","off")
                actions.finish(rid)
                actions.observe(("z2m","room"),"on")
                actions.observe(("z2m","room"),"on")
                actions.snapshot()
                actions.invalidate(("z2m","other"))
                data,_,_=get(journal,"/api/log?lang=ru","Asia/Almaty")
                rows=data["rows"]
                self.assertEqual([r["code"] for r in rows],
                                 ["action_input","action_sent","action_sent","action_confirmed","action_timeout"])
                self.assertIn("button · single",rows[0]["message"])
                self.assertIn("off → on",rows[3]["message"])
                self.assertEqual(rows[3]["params"]["entity"],"light.room")
                self.assertEqual(rows[3]["params"]["action_id"],rid)
                self.assertEqual(journal.toast_snapshot(after=0)["rows"],[])
                data,_,_=get(journal,"/api/log?lang=en","Asia/Almaty")
                self.assertIn("state confirmed",data["rows"][3]["message"])
                self.assertEqual(actions.snapshot()["rows"][0]["targets"]["light.room"]["status"],"confirmed")
            finally:
                actions.close();journal.close()
            journal=make_journal(path/"journal.sqlite3")
            actions=EventLog(path/"actions_log.sqlite3",on_change=lambda row,prev:record_action_change(journal,row,prev))
            try:
                actions.snapshot()
                self.assertEqual(len(journal.snapshot()["rows"]),5)
                journal.clear()
                self.assertEqual(len(actions.snapshot()["rows"]),1)
                actions.snapshot()
                self.assertEqual([r["code"] for r in journal.snapshot()["rows"]],["journal_cleared"])
            finally:
                actions.close();journal.close()

    def test_accepted_skip_profile_and_superseded_are_not_false_confirmations(self):
        with TemporaryDirectory() as td:
            journal=make_journal(Path(td)/"journal.sqlite3")
            actions=EventLog(on_change=lambda row,prev:record_action_change(journal,row,prev))
            try:
                rid=actions.press("global","Day/Night","Day",["light.a","light.b"])
                actions.sent(rid,"light.a",("z2m","a"),"on","on",accepted_only=True,
                             parameters={"brightness_pct":30},expected_parameters={"brightness_pct":30})
                actions.skip(rid,"light.b","Offline")
                actions.finish(rid)
                second=actions.press("z2m","button","double",["light.a"])
                actions.sent(second,"light.a",("z2m","a"),"on","off")
                actions.observe(("z2m","a"),"off")
                third=actions.press("z2m","button","hold")
                actions.finish(third,"No binding")
                rows=journal.snapshot()["rows"]
                self.assertEqual([r["code"] for r in rows],["action_input","action_accepted",
                    "action_skipped","action_input","action_superseded","action_sent",
                    "action_confirmed","action_input","action_result"])
                self.assertEqual(rows[1]["params"]["parameters"]["brightness_pct"],30)
                self.assertIn("not confirmed",journal.message(rows[1],"en"))
                self.assertEqual(rows[6]["params"]["observed"],"off")
            finally:
                actions.close();journal.close()

    def test_failing_mirror_cannot_interrupt_ledger(self):
        broken=Mock(side_effect=OSError("journal unavailable"))
        actions=EventLog(on_change=broken)
        rid=actions.press("z2m","button","single",["light.a"])
        actions.sent(rid,"light.a",("z2m","a"),"off","on")
        self.assertTrue(actions.active_target("light.a"))
        actions.observe(("z2m","a"),"on")
        self.assertEqual(actions.snapshot()["rows"][0]["targets"]["light.a"]["status"],"confirmed")
        self.assertEqual(broken.call_count,3)
