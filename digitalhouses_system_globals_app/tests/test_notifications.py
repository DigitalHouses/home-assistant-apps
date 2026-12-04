import copy
import tempfile
import threading
import time
import unittest
from pathlib import Path
from dh_lib_ha import HAUnavailable, HACommandError
from notifications import Notifications, DEFAULT, EVENT, FORMAT_DEFAULT, SYSTEM_DEFAULT, validate
from notification_core import PERSISTENT, NotificationError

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
        return {"events":{EVENT:{"state":self.subscription_state,"listeners":len(self.listeners)}}}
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
    def test_default_disabled_no_resources(self):
        self.ctrl.start()
        self.assertIsNone(self.ctrl.runtime)
        self.assertFalse((self.root/"notifications.sqlite3").exists())
        self.assertEqual(self.ha.listeners,[])
        with self.assertRaises(NotificationError):
            self.ctrl.test()
    def test_event_and_same_ha_delivery_without_mqtt(self):
        self.ctrl.configure(self.cfg)
        self.ha.event("hello",title="test")
        self.until(lambda:len(self.ha.calls)==2)
        self.until(lambda:not self.ctrl.runtime.queue.pending())
        self.assertEqual(next(c for c in self.ha.calls if c[0]=="notify"),("notify","send_message",{"message":"test\nhello"},{"entity_id":"notify.telegram"}))
        self.assertEqual(next(c for c in self.ha.calls if c[0]=="persistent_notification"),("persistent_notification","create",{"message":"test\nhello"},None))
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
        self.assertEqual([c[2]["message"] for c in self.ha.calls if c[0]=="notify"],["one\n\ntwo"])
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
        self.assertEqual(self.ha.calls[-1][2]["message"],"before")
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
        original=self.ha.catalog
        self.ctrl.configure({**self.cfg,"recipients":[self.cfg["recipients"][0]]})
        self.ha.sensor="off"
        self.ha.event("private")
        self.until(lambda:bool(self.ctrl.runtime.queue.pending()))
        self.ha.sensor="on"
        checks=[0]
        def catalog():
            result=original()
            checks[0]+=1
            if checks[0]==2:
                # Original cached registry result becomes stale just before
                # HA executes the native action.
                self.ha.identity="b"*32
            return result
        self.ha.catalog=catalog
        self.ha.change()
        self.until(lambda:bool(self.ha.executed))
        self.until(lambda:self.ctrl.runtime.queue.status("a"*32)["state"]=="unknown")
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

    def test_native_websocket_event_and_delivery(self):
        from test_service import HAWebSocketFixture, ws_serve
        from dh_lib_ha import HAClient
        if ws_serve is None:
            self.skipTest("native websocket fixture unavailable")
        import websocket
        fixture=HAWebSocketFixture({"ha":True,"nonce":None,"reject_notify":1})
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
        with patch("dh_lib_ha.client._EVENT_RETRY_DELAYS",(0.05,)):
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

    def test_legacy_settings_migration_preserves_recipients_and_queue(self):
        import json
        legacy={"enabled":True,"home":"Old HOME","include_time":False,"internet_sensor":"binary_sensor.internet",
                "recipients":[{k:v for k,v in r.items() if k not in FORMAT_DEFAULT} for r in self.cfg["recipients"]]}
        (self.root/"notification-settings.json").write_text(json.dumps(legacy))
        ctrl=Notifications(self.ha,self.root)
        self.addCleanup(ctrl.close)
        self.assertEqual(ctrl.config,self.cfg)
        self.assertEqual(ctrl.config["recipients"][0]["home"],"")
        self.assertEqual(ctrl.config["system_events"],SYSTEM_DEFAULT)
        ctrl.start()
        self.ha.event("legacy")
        self.until(lambda:len(self.ha.calls)==2)
        self.assertTrue(all(c[2]["message"]=="legacy" for c in self.ha.calls))

    def test_default_group_and_local_system_transitions(self):
        self.cfg["system_events"]={k:True for k in SYSTEM_DEFAULT}
        self.ctrl.configure(self.cfg)
        self.ha.ready=False
        self.ha.event("private",group_id="admins")
        self.ha.event("bad",group_id=None)
        self.ha.event("allowed",group_id="default")
        self.ha.event("implicit")
        self.assertEqual(self.ctrl.runtime.rejected,2)
        baseline={("ha",""):"RUNNING",("mqtt",""):True,("zigbee2mqtt","z1"):True,
                  ("zigbee2mqtt","z2"):True,("system_ready",""):True}
        self.ctrl.observe_system(baseline,"ru")
        self.assertEqual(self.ctrl.runtime.accepted,2)
        self.ctrl.observe_system({**baseline,("ha",""):"UNAVAILABLE",("mqtt",""):False,("system_ready",""):False},"ru")
        self.assertEqual(self.ctrl.runtime.accepted,5)
        self.ctrl.observe_system({("ha",""):"UNAVAILABLE",("mqtt",""):False,("system_ready",""):False},"ru")
        self.assertEqual(self.ctrl.runtime.accepted,5)
        self.ctrl.observe_system({**baseline,("zigbee2mqtt","z2"):False,("system_ready",""):False},"ru")
        self.assertEqual(self.ctrl.runtime.accepted,8)
        self.assertEqual(sum(x["count"] for x in self.ctrl.runtime.queue.pending()),16)
        rows=self.ctrl.runtime.queue.db.execute("SELECT title,message FROM messages ORDER BY seq").fetchall()
        self.assertTrue(any("Связь потеряна"==r["message"] for r in rows))
        self.assertTrue(any("z2" in r["title"] and r["message"]=="Offline" for r in rows))
        self.assertFalse(any("Остановлен"==r["message"] for r in rows))

    def test_system_settings_migration_and_validation(self):
        old=copy.deepcopy(self.cfg)
        old.pop("system_aggregate")
        old["system_events"]={"ha":True,"mqtt":False,"zigbee2mqtt":True,"system_ready":False}
        migrated=validate(old)
        self.assertEqual(migrated["system_events"],{**SYSTEM_DEFAULT,**old["system_events"]})
        self.assertFalse(migrated["system_aggregate"])
        self.assertEqual(migrated["recipients"],old["recipients"])
        bad=copy.deepcopy(migrated)
        bad["system_aggregate"]="true"
        with self.assertRaises(NotificationError):validate(bad)

    def test_aggregated_startup_and_transitions_are_one_durable_message(self):
        self.cfg["system_events"]={k:True for k in SYSTEM_DEFAULT}
        self.cfg["system_aggregate"]=True
        self.ctrl.configure(self.cfg)
        self.ha.ready=False
        r=self.ctrl.runtime
        self.ctrl.lifecycle(True,"ru")
        self.ctrl.observe_system({("ha",""):"STARTING",("mqtt",""):False,("system_ready",""):False,("sync",""):"unknown"},"ru")
        self.ctrl.observe_system({("ha",""):"RUNNING",("mqtt",""):True,("zigbee2mqtt","z1"):True,("system_ready",""):True,("telemetry",""):"ok"},"ru")
        with r.lock:
            self.assertEqual(r.accepted,0)
            self.assertIsNotNone(r.system_deadline)
            # Advance only this pending deadline, exercising the existing worker.
            r.system_deadline=time.monotonic()-1
            r.wake.set()
        self.until(lambda:r.accepted==1)
        rows=r.queue.db.execute("SELECT title,message FROM messages ORDER BY seq").fetchall()
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["title"],"DH System Globals")
        for part in ("Приложение запущено","Home Assistant","MQTT","Zigbee2MQTT · z1","DH Sync — Неизвестно","Telemetry","Система — Готова"):
            self.assertIn(part,rows[0]["message"])
        self.ctrl.observe_system({("mqtt",""):False,("system_ready",""):False,("ha",""):"UNAVAILABLE"},"ru")
        with r.lock:
            r.system_deadline=time.monotonic()-1
            r.wake.set()
        self.until(lambda:r.accepted==2)
        body=r.queue.db.execute("SELECT message FROM messages ORDER BY seq DESC LIMIT 1").fetchone()[0]
        self.assertIn("Zigbee2MQTT · z1 — Неизвестно",body)
        self.assertNotIn("Offline",body)
        self.assertIn("Связь потеряна",body)
        self.ctrl.observe_system({("mqtt",""):False,("system_ready",""):False},"ru")
        self.assertIsNone(r.system_deadline)
        self.ctrl.shutdown_notice("ru")
        self.assertEqual(r.accepted,3)
        self.assertIn("Приложение останавливается",r.queue.db.execute("SELECT message FROM messages ORDER BY seq DESC LIMIT 1").fetchone()[0])
        self.assertEqual(sum(x["count"] for x in r.queue.pending()),6)

    def test_actual_lifecycle_not_settings_restart(self):
        self.cfg["system_events"]["app"]=True
        self.ctrl.configure(self.cfg)
        self.ha.ready=False
        self.assertEqual(self.ctrl.runtime.accepted,0)
        self.ctrl.lifecycle(True,"en")
        self.assertEqual(self.ctrl.runtime.accepted,1)
        self.ctrl.configure(self.cfg)
        self.assertEqual(self.ctrl.runtime.accepted,0)
        self.assertEqual(self.ctrl.runtime.queue.db.execute("SELECT count(*) FROM messages").fetchone()[0],1)
        self.ctrl.shutdown_notice("en")
        self.assertEqual(self.ctrl.runtime.queue.db.execute("SELECT message FROM messages ORDER BY seq DESC LIMIT 1").fetchone()[0],"App stopping")

    def test_shutdown_notice_uses_normal_delivery(self):
        self.cfg["system_events"]["app"]=True
        self.cfg["recipients"]=[recipient(PERSISTENT,PERSISTENT)]
        self.ctrl.configure(self.cfg)
        self.ctrl.shutdown_notice("en")
        self.assertTrue(any("App stopping" in c[2]["message"] for c in self.ha.calls))
        self.assertFalse(self.ctrl.runtime.queue.pending())

    def test_v028_settings_migration_and_notes(self):
        import json
        legacy=copy.deepcopy(self.cfg)
        for r in legacy["recipients"]:
            r.pop("note")
        legacy["recipients"][1]["consolidate"]=True
        (self.root/"notification-settings.json").write_text(json.dumps(legacy))
        ctrl=Notifications(self.ha,self.root)
        self.addCleanup(ctrl.close)
        self.assertEqual(ctrl.config,self.cfg)
        cfg=copy.deepcopy(ctrl.config)
        cfg["recipients"][0]["note"]="Private note — not a message"
        ctrl.configure(cfg)
        ctrl.close()
        restored=Notifications(self.ha,self.root)
        self.addCleanup(restored.close)
        self.assertEqual(restored.config,cfg)
        restored.start()
        restored.test()
        self.until(lambda:len(self.ha.calls)==2)
        self.assertTrue(all("Private note" not in c[2]["message"] for c in self.ha.calls))
        bad=copy.deepcopy(cfg)
        bad["recipients"][0]["note"]="x"*1025
        with self.assertRaises(NotificationError):
            restored.configure(bad)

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
