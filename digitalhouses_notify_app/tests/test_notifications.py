import copy
import tempfile
import threading
import time
import unittest
from pathlib import Path
from dh_lib_ha import HAUnavailable, HACommandError
from notifications import Notifications, DEFAULT, EVENT, FORMAT_DEFAULT, validate, catalog
from notification_core import PERSISTENT, NotificationError, OFFLINE_MARKER

class HA:
    def __init__(self):
        self.ready=True
        self.listeners=[]
        self.status_listeners=[]
        self.state_listeners=[]
        self.calls=[]
        self.fail=set()
        self.sensor="on"
        self.identity="a"*32
        self.block=None
        self.subscription_state="waiting"
        self.subscription_calls=0
        self.executed=[]
    def subscribe_event(self, typ, callback):
        assert typ==EVENT
        self.listeners.append(callback)
        self.subscription_calls+=1
        self.subscription_state="active"
        def unsubscribe():
            self.listeners.remove(callback)
            self.subscription_state="waiting"
        return unsubscribe
    def subscribe(self, callback):
        self.state_listeners.append(callback)
        return lambda:self.state_listeners.remove(callback)
    def on_status(self, callback):
        self.status_listeners.append(callback)
        return lambda:self.status_listeners.remove(callback)
    def status(self):
        return {"phase":"READY" if self.ready else "RECONNECTING","ready":self.ready,"connected":self.ready,
                "ha_ready":self.ready,"cache_ready":self.ready,"subscriptions_ready":self.ready,
                "state_cache":{"fresh":self.ready},"resources":{k:{"fresh":self.ready} for k in ("config","entities","devices","areas")},
                "events":{EVENT:{"state":self.subscription_state,"listeners":len(self.listeners)}}}

    def retry_now(self):
        return False
    def catalog(self):
        if not self.ready:
            raise HAUnavailable("offline")
        return {"states":[{"entity_id":"notify.telegram","state":"unknown","attributes":{}},
                          {"entity_id":"binary_sensor.internet","state":self.sensor,"attributes":{}}],
                "entities":[{"entity_id":"notify.telegram","id":self.identity,"platform":"telegram_bot"},
                            {"entity_id":"binary_sensor.internet","id":"c"*32}]}
    def state(self, entity):
        if not self.ready:
            raise HAUnavailable("offline")
        return {"state":self.sensor}
    def call_service(self,domain,service,data,*,target=None):
        self.calls.append((domain,service,data,target))
        if self.block:
            self.block.wait(3)
        if domain in self.fail:
            raise HACommandError("private message should not be logged")
    def request(self,kind,*,sequence,variables):
        assert kind=="execute_script"
        self.executed.append((sequence,variables))
        action=sequence[0]
        assert action["action"]=="notify.send_message"
        assert action["data"]=="{{ {'message': dh_message} }}"
        if action["target"]["entity_id"] != self.identity:
            raise HACommandError("Registry UUID no longer exists")
        self.call_service("notify","send_message",{"message":variables["dh_message"]},
                          target={"entity_id":"notify.telegram"})
    def event(self,message="hello",**kw):
        for callback in list(self.listeners) if self.subscription_state=="active" else ():
            callback({"event_type":EVENT,"time_fired":"2026-12-02T04:00:00+00:00",
                      "data":{"message":message,**kw}})
    def change(self):
        for callback in list(self.status_listeners):
            callback(self.status())

def recipient(key,target,internet=False):
    return dict(key=key,target=target,requires_internet=internet,consolidate=internet,max_length=4000,enabled=True,**{**FORMAT_DEFAULT,"include_time":False})

class RuntimeTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.ha=HA()
        self.ctrl=Notifications(self.ha,self.root)
        self.addCleanup(self.ctrl.close)
        self.cfg=copy.deepcopy(DEFAULT)
        self.cfg.update(enabled=True,internet_sensor="binary_sensor.internet",
                        recipients=[recipient("a"*32,"notify.telegram",True),recipient(PERSISTENT,PERSISTENT)])
    def until(self,condition,seconds=3):
        end=time.monotonic()+seconds
        while not condition():
            if time.monotonic()>end:
                self.fail("Condition timed out")
            time.sleep(.01)
    def test_operational_toasts_are_localized_committed_and_deduplicated(self):
        from dh_lib_journal import Journal
        from journal_events import LOCALES
        from unittest.mock import patch
        journal=Journal(self.root/"journal.sqlite3",product="digitalhouses_notify_app",product_name="DH Notify",locales=LOCALES)
        self.addCleanup(journal.close)
        self.addCleanup(self.ctrl.close)
        self.ctrl.journal=journal
        cursor=journal.toast_snapshot()["cursor"]
        def rows():return journal.toast_snapshot(cursor)["rows"]
        def codes():return [r["code"] for r in rows()]
        cfg=copy.deepcopy(DEFAULT);cfg["enabled"]=True
        self.ctrl.configure(cfg)
        self.until(lambda:"notification_internet_unconfigured" in codes())
        self.assertEqual(codes().count("notification_manager_enabled"),1)
        self.assertEqual(codes().count("notification_internet_unconfigured"),1)
        cfg["recipients"]=copy.deepcopy(self.cfg["recipients"])
        self.ctrl.configure(cfg)
        self.until(lambda:self.ctrl.runtime.queue is not None and "notification_recipient_added" in codes())
        self.assertEqual(codes().count("notification_internet_unconfigured"),1)
        added=next(r for r in rows() if r["code"]=="notification_recipient_added")
        self.assertEqual(added["params"],{"count":2})
        self.assertEqual(journal.message(added,"en"),"Recipient added: 2")
        self.assertEqual(journal.message(added,"ru"),"Добавлено получателей: 2")
        cfg["internet_sensor"]="binary_sensor.internet"
        self.ctrl.configure(cfg)
        self.until(lambda:"notification_internet_available" in codes())
        self.ctrl.configure(cfg)
        self.ctrl.runtime.observe_internet()
        self.assertEqual(codes().count("notification_internet_available"),1)
        before=codes()
        bad=copy.deepcopy(cfg);bad["recipients"]=[]
        with patch("notifications.save_config",side_effect=OSError("disk full")):
            with self.assertRaises(OSError):self.ctrl.configure(bad)
        self.assertEqual(codes(),before)
        self.ha.sensor="off";self.ha.change()
        self.until(lambda:"notification_internet_lost" in codes())
        self.ha.event("queued")
        self.until(lambda:any(r["recipient"]=="a"*32 for r in self.ctrl.runtime.queue.pending()))
        self.ha.sensor="unavailable";self.ha.change()
        self.until(lambda:"notification_internet_unknown" in codes())
        self.ha.sensor="on";self.ha.change()
        self.until(lambda:"notification_backlog_delivered" in codes())
        for _ in range(3):self.ctrl.runtime.observe_internet()
        for code,level in [("notification_internet_lost","error"),("notification_internet_unknown","warning"),("notification_internet_restored","success"),("notification_backlog_delivered","success")]:
            self.assertEqual(codes().count(code),1)
            self.assertEqual(next(r for r in rows() if r["code"]==code)["level"],level)
        cfg["recipients"]=cfg["recipients"][:1];self.ctrl.configure(cfg)
        self.assertEqual(codes().count("notification_recipient_removed"),1)
        cfg["enabled"]=False;self.ctrl.configure(cfg)
        self.assertEqual(codes().count("notification_manager_disabled"),1)
        self.assertNotIn("notification_sent",codes())

    def test_live_settings_preserve_subscription_and_queue(self):
        self.ha.sensor="off"
        self.ctrl.configure(self.cfg)
        rt=self.ctrl.runtime
        self.ha.event("old")
        self.until(lambda:len(self.ha.calls)==1)
        listener=self.ha.listeners[0]
        self.ctrl.configure(copy.deepcopy(self.cfg))
        changed=copy.deepcopy(self.cfg);changed["recipients"][0]["note"]="new note"
        self.ctrl.configure(changed)
        self.assertIs(self.ctrl.runtime,rt)
        self.assertIs(self.ha.listeners[0],listener)
        self.assertEqual(self.ha.subscription_calls,1)
        self.ha.event("new")
        self.until(lambda:rt.queue.pending()==[{"recipient":"a"*32,"count":2}])
        self.assertEqual(rt.accepted,2)

    def test_stale_settings_revision_rejected_without_mutation(self):
        from service import Service
        svc=Service(self.ctrl,"test")
        base=svc.view()["notifications"]["config_revision"]
        changed=copy.deepcopy(self.cfg);changed["history_max_records"]=5
        svc.submit("internal/notifications/config",{"config":changed,"revision":base})
        before=svc.view()["notifications"]
        with self.assertRaisesRegex(NotificationError,"another session"):
            svc.submit("internal/notifications/config",{"config":self.cfg,"revision":base})
        self.assertEqual(self.ctrl.config,changed)
        self.assertEqual(svc.view()["notifications"]["config_revision"],before["config_revision"])

    def test_corrupt_settings_are_never_overwritten_by_enable(self):
        path=self.root/"notification-settings.json";path.write_bytes(b"{corrupt")
        broken=Notifications(self.ha,self.root)
        self.addCleanup(broken.close)
        self.assertEqual(broken.view()["error"],"invalid_settings")
        with self.assertRaisesRegex(NotificationError,"valid backup"):
            broken.configure(self.cfg)
        self.assertEqual(path.read_bytes(),b"{corrupt")
        self.assertIsNone(broken.runtime)

    def test_transient_storage_error_recovers_existing_worker(self):
        from unittest.mock import patch
        import sqlite3
        self.ctrl.configure(self.cfg)
        rt=self.ctrl.runtime
        original=rt.queue.claim
        failed=threading.Event()
        def flaky(*args,**kwargs):
            if not failed.is_set():
                failed.set();exc=sqlite3.OperationalError("disk I/O error");exc.sqlite_errorcode=sqlite3.SQLITE_IOERR
                raise exc
            return original(*args,**kwargs)
        with patch("notifications.RECOVERY_DELAY",0.05),patch.object(rt.queue,"claim",side_effect=flaky):
            self.ha.event("after recovery")
            self.assertTrue(failed.wait(3))
            self.until(lambda:rt.last_error is None and rt.worker.is_alive())
            self.until(lambda:len(self.ha.calls)==2)
        self.assertIs(self.ctrl.runtime,rt)
        self.assertEqual(self.ha.subscription_calls,1)

    def test_live_cutover_during_reserved_delivery_and_event_acceptance(self):
        from unittest.mock import patch
        # Pause between the durable claim and actual handoff. The settings
        # cutover must invalidate that reservation but not the accepted event.
        self.ha.sensor="off"
        self.ctrl.configure(self.cfg)
        rt=self.ctrl.runtime
        claimed, release=threading.Event(),threading.Event()
        self.addCleanup(release.set)
        original=rt.dispatch
        def hold(r,batch,generation):
            if r.key=="a"*32 and not claimed.is_set():
                claimed.set()
                if not release.wait(3):raise AssertionError("test barrier timeout")
            return original(r,batch,generation)
        with patch.object(rt,"dispatch",side_effect=hold):
            self.ha.event("original")
            self.until(lambda:len(self.ha.calls)==1)
            self.ha.sensor="on";self.ha.change()
            self.assertTrue(claimed.wait(3))
            new=copy.deepcopy(self.cfg);new["recipients"][0]["enabled"]=False
            self.ctrl.configure(new)
            self.ha.event("after cutover")
            release.set()
            self.until(lambda:len(self.ha.calls)==2)
            self.until(lambda:rt.queue.status("a"*32)["state"]=="retry")
        self.assertIs(self.ctrl.runtime,rt)
        self.assertEqual(self.ha.subscription_calls,1)
        self.assertEqual(rt.accepted,2)
        self.assertTrue(all(c[0]=="persistent_notification" for c in self.ha.calls))
        self.assertEqual(rt.queue.pending(),[{"recipient":"a"*32,"count":1}])

    def test_storage_fault_after_ha_success_preserves_frozen_uncertain_retry(self):
        from unittest.mock import patch
        import sqlite3
        cfg=copy.deepcopy(self.cfg);cfg["recipients"]=cfg["recipients"][1:]
        cfg["recipients"][0]["messages_per_minute"]=0
        self.ctrl.configure(cfg);rt=self.ctrl.runtime
        failed=threading.Event();original=rt.queue.complete
        def fail_once(batch):
            if not failed.is_set():
                failed.set()
                exc=sqlite3.OperationalError("simulated failed commit");exc.sqlite_errorcode=sqlite3.SQLITE_IOERR
                raise exc
            return original(batch)
        with patch("notifications.RECOVERY_DELAY",0.05),patch.object(rt.queue,"complete",side_effect=fail_once):
            self.ha.event("confirmed externally")
            self.assertTrue(failed.wait(3))
            self.until(lambda:(rt.queue.status(PERSISTENT) or {}).get("state")=="unknown")
            self.assertEqual(len(self.ha.calls),1)
            self.assertTrue(rt.queue.status(PERSISTENT)["duplicate_possible"])
            with rt.queue.transaction():
                rt.queue.db.execute("UPDATE batches SET next_at=0")
            rt.wake.set()
            self.until(lambda:len(self.ha.calls)==2 and not rt.queue.pending())
        self.assertEqual(self.ha.calls[0],self.ha.calls[1])
        self.assertEqual(rt.queue.db.execute("SELECT duplicate_possible FROM deliveries").fetchone()[0],1)
        self.assertIsNone(rt.last_error)

    def test_failed_internet_transition_retained_until_commit(self):
        from unittest.mock import patch
        import sqlite3
        self.ctrl.configure(self.cfg);rt=self.ctrl.runtime
        self.until(lambda:rt.queue.internet_state.get("online") is True)
        original=rt.queue.observe_internet
        failed=threading.Event()
        def fail_once(sensor,online,recipients,**kw):
            if online is False and not failed.is_set():
                failed.set()
                exc=sqlite3.OperationalError("simulated I/O error");exc.sqlite_errorcode=sqlite3.SQLITE_IOERR
                raise exc
            return original(sensor,online,recipients,**kw)
        with patch("notifications.RECOVERY_DELAY",0.05),patch.object(rt.queue,"observe_internet",side_effect=fail_once):
            with rt.lock:
                self.ha.sensor="off"
                rt.changed("binary_sensor.internet",{"state":"on"},{"state":"off"})
                self.ha.sensor="on"
                rt.changed("binary_sensor.internet",{"state":"off"},{"state":"on"})
            self.assertTrue(failed.wait(3))
            self.until(lambda:rt.last_error is None and not rt.internet_changes and rt.queue.record_count==2)
        titles=[r[0] for r in rt.queue.db.execute("SELECT title FROM messages ORDER BY seq")]
        self.assertEqual(titles,["internet_disconnected","internet_restored"])

    def test_settings_rename_without_durable_directory_sync_fails_closed(self):
        from unittest.mock import patch
        from notifications import SettingsCommitUncertain
        import errno,json,os
        self.ctrl.configure(self.cfg)
        changed=copy.deepcopy(self.cfg);changed["recipients"][0]["enabled"]=False
        real=os.fsync
        def sync(fd):
            import stat
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                raise OSError(errno.EIO,"simulated directory sync failure")
            return real(fd)
        with patch("notifications.os.fsync",side_effect=sync):
            with self.assertRaises(SettingsCommitUncertain):self.ctrl.configure(changed)
        self.assertIsNone(self.ctrl.runtime)
        self.assertFalse(self.ha.listeners)
        self.assertEqual(self.ctrl.view()["error"],"settings_commit_uncertain")
        self.assertEqual(json.loads(self.ctrl.path.read_text()),changed)
        with self.assertRaises(NotificationError):self.ctrl.configure(self.cfg)

    def test_catalog_cache_is_presentation_only_and_invalidates(self):
        from unittest.mock import patch
        self.ctrl.configure(self.cfg);rt=self.ctrl.runtime
        with patch.object(self.ha,"catalog",wraps=self.ha.catalog) as fetch:
            self.until(lambda:rt.presentation_catalog(self.ha.status())[1])
            calls=fetch.call_count
            for _ in range(20):self.ctrl.view()
            self.assertEqual(fetch.call_count,calls)
            self.ha.identity="b"*32;self.ha.change()
            self.assertTrue(any(r["key"]=="b"*32 for r in self.ctrl.view()["runtime"]["catalog"]))
            self.assertEqual(fetch.call_count,calls+1)
            self.ha.ready=False
            self.assertFalse(self.ctrl.view()["runtime"]["catalog_fresh"])
            self.ha.ready=True;self.ha.identity="a"*32;self.ha.change()
            self.assertTrue(self.ctrl.view()["runtime"]["catalog_fresh"])

    def test_transient_startup_storage_fault_recovers_existing_backlog(self):
        from unittest.mock import patch
        import sqlite3
        from notification_core import NotificationQueue,Recipient
        q=NotificationQueue(self.root/"notifications.sqlite3")
        r=Recipient(PERSISTENT,PERSISTENT,messages_per_minute=0)
        q.enqueue("existing","before failed startup",[r])
        with q.transaction():
            q.db.execute("DROP INDEX pending_by_recipient")
            q.db.execute("CREATE INDEX pending_by_recipient ON deliveries(recipient,sent,seq)")
        q.close()
        failing=threading.Event();failing.set()
        def open_queue(*args,**kwargs):
            if failing.is_set():
                exc=sqlite3.OperationalError("simulated full database during startup")
                exc.sqlite_errorcode=sqlite3.SQLITE_FULL
                raise exc
            return NotificationQueue(*args,**kwargs)
        with patch("notifications.RECOVERY_DELAY",0.05),patch("notifications.NotificationQueue",side_effect=open_queue):
            self.ctrl.configure(self.cfg)
            self.assertIsNone(self.ctrl.runtime)
            self.assertEqual(self.ctrl.view()["error"],"runtime_start_failed")
            self.assertFalse(self.ha.listeners)
            self.assertIsNotNone(self.ctrl._startup_retry)
            failing.clear()
            self.until(lambda:self.ctrl.runtime is not None and len(self.ha.calls)==1)
            self.until(lambda:not self.ctrl.runtime.queue.pending())
            self.assertEqual(self.ctrl.runtime.queue.record_count,1)
            self.assertEqual(self.ha.subscription_calls,1)
            self.assertIsNone(self.ctrl.error)
            self.assertIsNone(self.ctrl._startup_retry)

    def test_startup_retry_cancelled_on_disable_or_close_and_permanent_failure(self):
        from unittest.mock import patch
        import sqlite3
        for action in ("disable","close","permanent"):
            with self.subTest(action=action):
                self.ctrl.close()
                exc=sqlite3.OperationalError("simulated startup failure")
                exc.sqlite_errorcode=sqlite3.SQLITE_CORRUPT if action=="permanent" else sqlite3.SQLITE_BUSY
                with patch("notifications.RECOVERY_DELAY",60),patch("notifications.NotificationQueue",side_effect=exc) as opener:
                    self.ctrl.configure(self.cfg)
                    timer=self.ctrl._startup_retry
                    if action=="permanent":
                        self.assertIsNone(timer)
                    else:
                        self.assertIsNotNone(timer)
                        if action=="disable":
                            changed=copy.deepcopy(self.cfg);changed["enabled"]=False
                            self.ctrl.configure(changed)
                        else:self.ctrl.close()
                        # Simulate a cancelled timer already entering its callback.
                        timer.function()
                    self.assertIsNone(self.ctrl._startup_retry)
                    self.assertIsNone(self.ctrl.runtime)
                    self.assertFalse(self.ha.listeners)
                    self.assertEqual(opener.call_count,1)

    def test_retention_cutover_cancels_obsolete_cleanup(self):
        from unittest.mock import patch
        from notification_core import Recipient
        cfg=copy.deepcopy(self.cfg);cfg["recipients"]=cfg["recipients"][1:]
        cfg["recipients"][0]["messages_per_minute"]=0
        cfg["history_max_records"]=1;cfg["history_retention_days"]=0
        self.ctrl.configure(cfg);rt=self.ctrl.runtime
        self.until(lambda:rt.next_cleanup>0)
        entered,release=threading.Event(),threading.Event()
        self.addCleanup(release.set)
        original=rt.queue.prune_history
        def delayed(*args,**kw):
            if args[0]==1 and not entered.is_set():
                entered.set()
                if not release.wait(3):raise AssertionError("test barrier timeout")
            return original(*args,**kw)
        r=Recipient(**cfg["recipients"][0])
        with patch.object(rt.queue,"prune_history",side_effect=delayed):
            with rt.lock:
                for i in range(3):
                    rt.queue.enqueue("history:"+str(i),"already sent",[r])
                    rt.queue.complete(rt.queue.claim(r,ha_ready=True,internet_online=True))
                rt.next_cleanup=0;rt.wake.set()
            self.assertTrue(entered.wait(3))
            changed=copy.deepcopy(cfg);changed["history_max_records"]=100
            self.ctrl.configure(changed)
            release.set()
            self.until(lambda:rt.next_cleanup>0 and not rt.history_dirty.is_set())
        self.assertEqual(rt.queue.record_count,3)
        self.assertIsNone(rt.last_error)
        self.assertTrue(rt.worker.is_alive())
        self.assertIs(self.ctrl.runtime,rt)

    def test_event_timestamp_overflow_is_sanitized(self):
        self.ctrl.configure(self.cfg)
        rt=self.ctrl.runtime
        rt.receive({"event_type":EVENT,"time_fired":"0001-01-01T00:00:00+14:00","data":{"message":"bad timestamp"}})
        self.assertEqual(rt.rejected,1)
        self.assertTrue(rt.worker.is_alive())

    def test_legacy_rate_default_and_validation(self):
        old=copy.deepcopy(self.cfg)
        for item in old["recipients"]:item.pop("messages_per_minute",None)
        self.assertTrue(all(r["messages_per_minute"]==60 for r in validate(old)["recipients"]))
        old["recipients"][0]["messages_per_minute"]=0
        self.assertEqual(validate(old)["recipients"][0]["messages_per_minute"],0)
        old["recipients"][0]["messages_per_minute"]=-1
        with self.assertRaises(NotificationError):validate(old)

    def test_default_disabled_no_resources(self):
        self.ctrl.start()
        self.assertIsNone(self.ctrl.runtime)
        self.assertFalse((self.root/"notifications.sqlite3").exists())
        self.assertEqual(self.ha.listeners,[])
        with self.assertRaises(NotificationError):
            self.ctrl.test()
    def test_internet_discovery_uses_mqtt_unique_id_and_preserves_config(self):
        original = self.ha.catalog
        def discovered():
            data = original()
            for entity, key, platform, uid in [
                ("binary_sensor.renamed_internet", "d"*32, "mqtt", "dh_internet_app_internet"),
                ("binary_sensor.dh_internet_app_internet", "e"*32, "template", "dh_internet_app_internet"),
                ("binary_sensor.internet_status", "f"*32, "mqtt", "dh_internet_app_legacy_internet_status"),
            ]:
                data["states"].append({"entity_id":entity,"state":"unavailable","attributes":{}})
                data["entities"].append({"entity_id":entity,"id":key,"platform":platform,"unique_id":uid})
            return data
        self.ha.catalog = discovered
        self.assertEqual([x["entity_id"] for x in catalog(self.ha) if x["dh_internet"]],["binary_sensor.renamed_internet"])
        disabled=self.ctrl.view()
        self.assertTrue(disabled["catalog_fresh"])
        self.assertIsNone(disabled["config"]["internet_sensor"])
        self.assertIsNone(disabled["runtime"])
        self.assertFalse((self.root/"notifications.sqlite3").exists())
        self.ctrl.configure(self.cfg)
        self.assertEqual(self.ctrl.view()["config"]["internet_sensor"],"binary_sensor.internet")
        self.ha.ready=False
        self.assertFalse(self.ctrl.view()["runtime"]["catalog_fresh"])

    def test_event_and_same_ha_delivery_without_mqtt(self):
        self.ctrl.configure(self.cfg)
        self.ha.event("hello",title="test")
        self.until(lambda:len(self.ha.calls)==2)
        self.until(lambda:not self.ctrl.runtime.queue.pending())
        self.assertEqual(next(c for c in self.ha.calls if c[0]=="notify"),("notify","send_message",{"message":"test\nhello"},{"entity_id":"notify.telegram"}))
        self.assertEqual(next(c for c in self.ha.calls if c[0]=="persistent_notification"),("persistent_notification","create",{"title":"test","message":"hello"},None))
    def test_legacy_house_name_removed_without_rewriting_queue(self):
        import json
        import sqlite3
        from notification_core import NotificationQueue, Recipient
        legacy = copy.deepcopy(self.cfg)
        legacy["recipients"] = [legacy["recipients"][0]]
        legacy["recipients"][0]["home"] = "Old house"
        (self.root / "notification-settings.json").write_text(json.dumps(legacy))
        path = self.root / "notifications.sqlite3"
        q = NotificationQueue(path)
        q.enqueue("legacy", "queued before update", [Recipient(**legacy["recipients"][0])])
        q.close()
        self.ha.sensor = "off"
        self.ctrl.close()
        self.ctrl = Notifications(self.ha, self.root)
        self.addCleanup(self.ctrl.close)
        self.ctrl.start()
        self.assertEqual(self.ctrl.view()["config"]["recipients"][0]["home"], "")
        self.assertEqual(self.ctrl.view()["config"]["recipients"][0]["key"], "a"*32)
        self.ha.event("queued after update", message_id="after-update")
        self.ctrl.test("a"*32)
        self.until(lambda: self.ctrl.runtime.queue.pending()==[{"recipient":"a"*32,"count":3}])
        with sqlite3.connect(path) as db:
            rows = db.execute("SELECT rendered FROM deliveries ORDER BY message_id").fetchall()
        self.assertEqual(rows[0][0], "[Old house]\nqueued before update")
        self.assertEqual(rows[1][0], "queued after update")
        self.assertNotIn("Old house", rows[2][0])
        self.assertIn("Notification delivery test", rows[2][0])
        self.ctrl.configure(legacy)
        self.assertEqual(json.loads((self.root / "notification-settings.json").read_text())["recipients"][0]["home"], "")
        with sqlite3.connect(path) as db:
            self.assertEqual(db.execute("SELECT rendered FROM deliveries ORDER BY message_id").fetchall(), rows)
        self.ha.sensor = "on"
        self.ha.change()
        self.until(lambda: len(self.ha.calls)>=1)
        self.assertEqual(self.ha.calls[0][2]["message"], OFFLINE_MARKER+rows[0][0])

    def test_outage_history_records_rapid_state_changes_and_recovery(self):
        self.ctrl.configure(self.cfg)
        rt=self.ctrl.runtime
        self.until(lambda:rt.queue.internet_state.get("online") is True)
        self.ha.sensor="off"
        for callback in self.ha.state_listeners:
            callback("binary_sensor.internet",{"state":"on"},{"state":"off"})
        self.ha.event("first")
        self.ha.event("second")
        self.until(lambda:rt.queue.pending() and rt.queue.pending()[0]["count"]==2)
        self.ha.sensor="on"
        for callback in self.ha.state_listeners:
            callback("binary_sensor.internet",{"state":"off"},{"state":"on"})
        self.until(lambda:rt.queue.internet_state.get("online") is True and not rt.queue.internet_state.get("recovery"))
        with rt.queue.lock:
            rows=rt.queue.db.execute("SELECT title FROM messages WHERE source='dh_notify_system' ORDER BY seq").fetchall()
        self.assertEqual([r[0] for r in rows],["internet_disconnected","internet_restored","backlog_completed"])
        self.assertEqual(len([c for c in self.ha.calls if c[0]=="notify"]),1)

    def test_internet_and_recipient_failure_isolation(self):
        self.ha.sensor="off"
        self.ctrl.configure(self.cfg)
        self.ha.event("one")
        self.until(lambda:len(self.ha.calls)==1)
        self.ha.event("two")
        self.ha.fail.add("notify")
        self.ha.sensor="on"
        self.ha.change()
        self.until(lambda:any(c[0]=="notify" for c in self.ha.calls))
        self.until(lambda:self.ctrl.runtime.queue.status("a"*32) is not None and self.ctrl.runtime.queue.status("a"*32)["state"]=="unknown")
        self.assertEqual([c[2]["message"] for c in self.ha.calls if c[0]=="notify"],[OFFLINE_MARKER+"Consolidated message\n\none\n\ntwo"])
        self.until(lambda:len([c for c in self.ha.calls if c[0]=="persistent_notification"])==2)
    def test_disable_closes_database_and_rejects_stale_callback(self):
        self.ha.sensor="off"
        self.ctrl.configure(self.cfg)
        old=self.ctrl.runtime
        callback=self.ha.listeners[0]
        self.ha.event("before")
        self.until(lambda:len(self.ha.calls)==1)
        disabled={**self.cfg,"enabled":False}
        self.ctrl.configure(disabled)
        self.assertIsNone(self.ctrl.runtime)
        self.assertFalse(old.worker.is_alive())
        self.assertIsNone(old.queue.db)
        self.assertFalse(self.ha.listeners or self.ha.state_listeners or self.ha.status_listeners)
        callback({"event_type":EVENT,"data":{"message":"late"}})
        self.ha.event("disabled")
        with self.assertRaises(NotificationError):
            self.ctrl.test()
        self.assertIsNone(self.ctrl.view()["runtime"])
        self.ctrl.configure(self.cfg)
        self.assertEqual(self.ctrl.runtime.queue.pending(),[{"recipient":"a"*32,"count":1}])
        self.ha.sensor="on"
        self.ha.change()
        self.until(lambda:len(self.ha.calls)==2)
        self.assertEqual(self.ha.calls[-1][2]["message"],OFFLINE_MARKER+"before")
    def test_changed_registry_id_never_reroutes(self):
        self.ha.sensor="off"
        self.ctrl.configure(self.cfg)
        self.ha.event("private")
        self.until(lambda:len(self.ha.calls)==1)
        self.ha.identity="b"*32
        self.ha.sensor="on"
        self.ha.change()
        time.sleep(.1)
        self.assertEqual(len(self.ha.calls),1)
        self.assertEqual(self.ctrl.view()["runtime"]["statuses"]["a"*32]["reason"],"recipient_unavailable")
        self.ha.identity="a"*32
        self.ha.change()
        self.until(lambda:len(self.ha.calls)==2)
    def test_test_title_single_and_all(self):
        self.ctrl.configure(self.cfg)
        self.ctrl.test(PERSISTENT)
        self.until(lambda:len(self.ha.calls)==1)
        self.assertEqual(self.ha.calls[0][2],{"title":"DH Notify","message":"Notification delivery test"})
        self.ctrl.test()
        self.until(lambda:len(self.ha.calls)==3)
        for domain,_,data,_ in self.ha.calls:
            self.assertEqual(data,{"title":"DH Notify","message":"Notification delivery test"} if domain=="persistent_notification" else {"message":"DH Notify\nNotification delivery test"})

    def test_test_message_and_validation(self):
        self.ctrl.configure(self.cfg)
        self.ctrl.test(PERSISTENT)
        self.until(lambda:self.ctrl.view()["runtime"]["test"]["deliveries"][0]["state"]=="sent")
        self.assertEqual(len(self.ha.calls),1)
        self.ha.event("x",route="admins")
        self.assertEqual(self.ctrl.runtime.rejected,1)
        self.ha.event("x",message_id="stable")
        self.ha.event("x",message_id="stable")
        self.assertEqual(self.ctrl.runtime.accepted,1)
        with self.assertRaises(NotificationError):
            self.ctrl.configure({**self.cfg,"recipients":[recipient("forged","notify.telegram")]})
    def test_confirmed_clear_and_capacity_warning(self):
        self.ha.sensor="off"
        self.ctrl.configure(self.cfg)
        rt=self.ctrl.runtime
        rt.queue.pending_limit=2
        self.ha.event("old")
        self.until(lambda:rt.queue.pending()==[{"recipient":"a"*32,"count":1}])
        self.ha.event("second")
        self.assertEqual(rt.capacity_rejected,1)
        self.assertEqual(self.ctrl.view()["runtime"]["capacity_rejected"],1)
        c=self.ctrl.view()["runtime"]["clear_confirmation"]
        self.assertEqual(c["count"],1)
        with self.assertRaises(NotificationError):
            self.ctrl.clear_pending(c["count"],"invalid")
        self.ctrl.clear_pending(**c)
        self.assertEqual(rt.queue.pending(),[])
        self.ha.sensor="on"
        self.ha.change()
        self.assertEqual(len(self.ha.calls),1)

    def test_vacuum_toast_uses_readable_sizes_and_preserves_raw_api(self):
        from dh_lib_journal import Journal
        from journal_events import LOCALES, format_bytes
        from unittest.mock import patch
        for n, expected in [(0,"0.00 KB"),(4096,"4.10 KB"),(102400,"102.40 KB"),(999000,"999.00 KB"),(1000000,"1.00 MB"),(1234567,"1.23 MB")]:
            self.assertEqual(format_bytes(n),expected)
        journal=Journal(self.root/"journal.sqlite3",product="digitalhouses_notify_app",product_name="DH Notify",locales=LOCALES)
        self.addCleanup(journal.close)
        self.addCleanup(self.ctrl.close)
        self.ctrl.journal=journal
        self.ctrl.configure(self.cfg)
        cursor=journal.toast_snapshot()["cursor"]
        sizes={"before_bytes":1234567,"after_bytes":4096,"checkpoint_busy":False}
        with patch.object(self.ctrl.runtime.queue,"vacuum",return_value=sizes):
            self.assertEqual(self.ctrl.vacuum(),sizes)
        row=journal.toast_snapshot(cursor)["rows"][-1]
        self.assertEqual(row["code"],"notification_vacuum_size")
        self.assertEqual(row["level"],"success")
        self.assertEqual(journal.message(row,"en"),"VACUUM: size before 1.23 MB, after 4.10 KB")
        self.assertEqual(journal.message(row,"ru"),"VACUUM: размер до 1.23 MB, после 4.10 KB")
        self.assertEqual(journal.message({"code":"notification_vacuum","params":{"before":100,"after":50}},"en"),"VACUUM: size before 100 bytes, after 50 bytes")

    def test_history_settings_migration_and_manual_vacuum(self):
        from service import Service
        legacy=copy.deepcopy(self.cfg)
        legacy.pop("history_max_records");legacy.pop("history_retention_days")
        self.assertEqual(validate(legacy)["history_max_records"],10000)
        self.assertEqual(validate(legacy)["history_retention_days"],90)
        self.assertEqual(validate({**legacy,"history_max_records":0})["history_max_records"],0)
        with self.assertRaises(NotificationError):
            validate({**legacy,"history_max_records":0,"history_retention_days":0})
        self.ctrl.set_language("ru")
        self.assertEqual(self.ctrl.message_language(),"ru")
        restored=Notifications(self.ha,self.root)
        self.assertEqual(restored.message_language(),"ru")
        restored.set_language("en")
        self.ctrl.set_language("en")
        with self.assertRaises(NotificationError):self.ctrl.set_language("de")
        for key,value in (("history_max_records",100001),("history_retention_days",366),("history_retention_days",True)):
            with self.assertRaises(NotificationError):validate({**legacy,key:value})
        self.assertEqual(self.ctrl.history()["records"],0)
        with self.assertRaises(NotificationError):self.ctrl.vacuum()
        self.ctrl.configure({**self.cfg,"history_max_records":3,"history_retention_days":0})
        svc=Service(self.ctrl,"0.1.11")
        with self.assertRaises(NotificationError):svc.submit("internal/notifications/vacuum",{})
        self.ha.sensor="off"
        self.ha.event("queued")
        self.until(lambda:self.ctrl.history()["records"]==2)
        self.until(lambda:all(s["batch"] is None or s["batch"]["state"]!="sending" for s in self.ctrl.view()["runtime"]["statuses"].values()))
        result=svc.submit("internal/notifications/vacuum",{"confirm":True})
        self.assertIn("before_bytes",result["vacuum"])
        self.assertEqual(self.ctrl.history()["records"],2)
        self.assertTrue(self.ctrl.runtime.queue.pending())
        self.ctrl.configure({**self.ctrl.config,"enabled":False})
        self.assertEqual(self.ctrl.history()["records"],2)
        self.assertFalse(self.ctrl.history()["can_vacuum"])

    def test_startup_history_cleanup_while_ha_unavailable(self):
        from notification_core import NotificationQueue, Recipient, HISTORY_RETENTION
        q=NotificationQueue(self.root/"notifications.sqlite3",clock=lambda:time.time()-HISTORY_RETENTION-100)
        r=Recipient(PERSISTENT,PERSISTENT)
        q.enqueue("old","done",[r])
        q.complete(q.claim(r,ha_ready=True,internet_online=True))
        q.enqueue("pending","keep",[r])
        q.close()
        self.ctrl.configure({**self.cfg,"enabled":False})
        self.ha.ready=False
        self.ctrl.configure(self.cfg)
        rt=self.ctrl.runtime
        self.until(lambda:rt.next_cleanup>0)
        self.assertEqual(rt.queue.message_status("old")["deliveries"],[])
        self.assertEqual(rt.queue.pending(),[{"recipient":PERSISTENT,"count":1}])

    def test_subscription_health_diagnostics_without_reregistration(self):
        self.ctrl.configure(self.cfg)
        rt=self.ctrl.runtime
        reports=[]
        rt.report=reports.append
        self.ha.subscription_state="error"
        self.ha.change()
        self.until(lambda:"notification_subscription_failed" in reports)
        self.ha.subscription_state="active"
        self.ha.change()
        self.until(lambda:"notification_subscription_restored" in reports)
        self.assertEqual(self.ha.subscription_calls,1)
        self.assertEqual(len(self.ha.listeners),1)
        self.ha.event("recovered")
        self.until(lambda:len(self.ha.calls)==2)
        self.ctrl.configure({**self.cfg,"enabled":False})
        self.assertFalse(self.ha.listeners)

    def test_replacement_after_final_catalog_check_fails_closed(self):
        self.ha.sensor="off"
        self.ctrl.configure({**self.cfg,"recipients":[self.cfg["recipients"][0]]})
        self.ha.event("private")
        self.until(lambda:bool(self.ctrl.runtime.queue.pending()))
        original=self.ha.request
        def request(*args,**kwargs):
            # Change identity after the final cache check, at native execution.
            self.ha.identity="b"*32
            return original(*args,**kwargs)
        self.ha.request=request
        self.ha.sensor="on"
        self.ha.change()
        self.until(lambda:bool(self.ha.executed))
        self.until(lambda:(self.ctrl.runtime.queue.status("a"*32) or {}).get("state")=="unknown")
        self.assertEqual(self.ha.calls,[])
        self.assertEqual(self.ha.executed[0][0][0]["target"],{"entity_id":"a"*32})
        self.assertTrue(self.ctrl.runtime.queue.pending())

    def test_disable_during_final_internet_check_never_starts_action(self):
        self.ha.sensor="off"
        self.ctrl.configure({**self.cfg,"recipients":[self.cfg["recipients"][0]]})
        rt=self.ctrl.runtime
        self.ha.event("before stop")
        self.until(lambda:bool(rt.queue.pending()))
        entered,release=threading.Event(),threading.Event()
        self.addCleanup(release.set)
        checks=[0]
        def internet():
            checks[0]+=1
            if checks[0]==2:
                entered.set()
                self.assertTrue(release.wait(3))
            return True
        rt.internet=internet
        self.ha.change()
        self.assertTrue(entered.wait(3))
        close=threading.Thread(target=lambda:self.ctrl.configure({**self.cfg,"enabled":False}))
        close.start()
        try:
            self.assertTrue(rt.closing.wait(3))
            release.set()
            close.join(3)
            self.assertFalse(close.is_alive())
        finally:
            release.set()
            close.join(3)
        self.assertEqual(self.ha.calls,[])
        self.assertIsNone(self.ctrl.runtime)
        self.ctrl.configure({**self.cfg,"enabled":True})
        self.assertEqual(self.ctrl.runtime.queue.pending(),[{"recipient":"a"*32,"count":1}])

    def test_native_action_never_interpolates_message_into_template(self):
        text="  123 {{ states('sensor.private') }} \n {'x': 1} 😀  "
        self.ctrl.configure(self.cfg)
        self.ha.event(text)
        self.until(lambda:len(self.ha.calls)==2)
        seq,variables=self.ha.executed[0]
        self.assertEqual(seq[0]["data"],"{{ {'message': dh_message} }}")
        self.assertEqual(variables,{"dh_message":text})
        self.assertEqual(next(c for c in self.ha.calls if c[0]=="notify")[2]["message"],text)

    def test_service_overall_status_retry_and_ordered_journal(self):
        from service import Service
        from unittest.mock import Mock, patch
        journal=Mock()
        svc=Service(self.ctrl,"0.1.18",journal=journal)
        ready=self.ha.status()
        fault=copy.deepcopy(ready)
        fault["ha_ready"]=fault["cache_ready"]=False
        fault["resources"]["areas"].update(fresh=False,error="Resource timeout")
        with patch.object(self.ha,"status",return_value=fault),patch.object(self.ha,"retry_now",return_value=True) as retry:
            self.assertFalse(svc.view()["ha_ready"])
            self.assertTrue(svc.view()["ha_status"]["connected"])
            svc.submit("internal/ha/retry",{})
            retry.assert_called_once()
            with self.assertRaises(NotificationError):svc.submit("internal/ha/retry",{"invalid":True})
        svc.capture_ha_status(ready)
        svc.capture_ha_status(fault)
        svc.capture_ha_status({**fault,"retry_in":3})
        svc.capture_ha_status(ready)
        journal.ha_status.assert_not_called()
        svc.drain_ha_status()
        self.assertEqual([x.args[0] for x in journal.ha_status.call_args_list],[ready,fault,ready])

    def test_native_registry_timeout_recovers_on_same_session(self):
        from ha_websocket_fixture import HAWebSocketFixture, ws_serve
        from dh_lib_ha import HAClient
        from service import Service
        import websocket
        self.assertIsNotNone(ws_serve)
        fixture=HAWebSocketFixture({"ha":True,"drop_area":1})
        self.addCleanup(fixture.close)
        client=HAClient(token="test",connect=lambda *a,**k:websocket.create_connection(
            fixture.url,timeout=1),timeout=1.5,registries=True,reconnect_max=30)
        self.addCleanup(client.stop)
        ctrl=Notifications(client,self.root)
        self.addCleanup(ctrl.close)
        svc=Service(ctrl,"0.1.18")
        client.start()
        self.until(lambda:client.ready and client.status()["resources"]["areas"]["error"]=="Resource timeout",5)
        before=svc.view()
        self.assertFalse(before["ha_ready"])
        self.assertTrue(before["ha_status"]["connected"])
        self.assertFalse(before["notifications"]["catalog_fresh"])
        self.assertGreater(before["ha_status"]["retry_in"],25)
        svc.submit("internal/ha/retry",{})
        self.until(lambda:svc.view()["ha_ready"],5)
        self.assertTrue(svc.view()["notifications"]["catalog_fresh"])
        self.assertEqual(fixture.requests.count("subscribe_entities"),1)
        self.assertEqual(fixture.requests.count("config/area_registry/list"),2)
        self.assertEqual(fixture.requests.count("config/entity_registry/list"),1)
        self.assertFalse(fixture.errors)

    def test_native_websocket_event_and_delivery(self):
        from ha_websocket_fixture import HAWebSocketFixture, ws_serve
        from dh_lib_ha import HAClient
        if ws_serve is None:
            self.skipTest("native websocket fixture unavailable")
        import websocket
        fixture=HAWebSocketFixture({"ha":True,"reject_notify":1})
        self.addCleanup(fixture.close)
        client=HAClient(token="test",connect=lambda *a,**k:websocket.create_connection(
            fixture.url,timeout=1),timeout=2,registries=True)
        self.addCleanup(client.stop)
        client.start()
        self.until(lambda:client.ready and client.status()["resources"]["entities"]["fresh"])
        ctrl=Notifications(client,self.root)
        self.addCleanup(ctrl.close)
        self.until(lambda:all(client.status()["resources"][x]["fresh"] for x in ("entities","devices","areas")))
        from unittest.mock import patch
        with patch.object(client,"_reconnect_max",0.05):
            ctrl.configure(self.cfg)
            self.until(lambda:client.status()["events"].get(EVENT,{}).get("state")=="active")
        self.assertEqual(fixture.observed["reject_notify"],0)
        self.assertEqual(client.status()["events"][EVENT]["listeners"],1)
        fixture.fire_notify("native event")
        self.until(lambda:len(fixture.service_calls)==2)
        self.until(lambda:not ctrl.runtime.queue.pending())
        direct=next(m for m in fixture.service_calls if m["type"]=="call_service")
        native=next(m for m in fixture.service_calls if m["type"]=="execute_script")
        self.assertEqual(direct["domain"],"persistent_notification")
        self.assertEqual(direct["service_data"]["message"],"native event")
        self.assertEqual(native["sequence"][0]["target"],{"entity_id":"a"*32})
        self.assertEqual(native["variables"],{"dh_message":"native event"})
        ctrl.configure({**self.cfg,"enabled":False})
        self.until(lambda:EVENT not in client.status()["events"])
        self.assertIn("unsubscribe_events",fixture.requests)
        self.assertTrue(client.ready)
        self.assertFalse(fixture.errors)
        self.assertEqual(fixture.requests.count("subscribe_entities"),1)
        self.assertEqual(fixture.requests.count("subscribe_events"),6) # 4 internal + rejected + accepted

    def test_default_group_rejects_other_routes(self):
        self.ctrl.configure(self.cfg)
        self.ha.ready = False
        self.ha.event("private", group_id="admins")
        self.ha.event("bad", group_id=None)
        self.ha.event("allowed", group_id="default")
        self.ha.event("implicit")
        self.assertEqual(self.ctrl.runtime.rejected, 2)
        self.assertEqual(self.ctrl.runtime.accepted, 2)

    def test_config_restart_and_corruption(self):
        self.ctrl.configure(self.cfg)
        self.ctrl.close()
        another=Notifications(self.ha,self.root)
        self.addCleanup(another.close)
        self.assertEqual(another.config,self.cfg)
        another.start()
        self.assertEqual(len(self.ha.listeners),1)
        another.close()
        (self.root/"notification-settings.json").write_text("bad")
        broken=Notifications(self.ha,self.root)
        broken.start()
        self.assertIsNone(broken.runtime)
        self.assertEqual(broken.error,"invalid_settings")

if __name__=="__main__":
    unittest.main()
