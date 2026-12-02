import copy
import tempfile
import threading
import time
import unittest
from pathlib import Path
from dh_lib_ha import HAUnavailable, HACommandError
from notifications import Notifications, DEFAULT, EVENT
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
        self.identity="registry-id"
        self.block=None
    def subscribe_event(self, typ, callback):
        assert typ==EVENT
        self.listeners.append(callback)
        return lambda:self.listeners.remove(callback)
    def subscribe(self, callback):
        self.state_listeners.append(callback)
        return lambda:self.state_listeners.remove(callback)
    def on_status(self, callback):
        self.status_listeners.append(callback)
        return lambda:self.status_listeners.remove(callback)
    def status(self):
        return {"events":{EVENT:{"state":"active","listeners":len(self.listeners)}}}
    def catalog(self):
        if not self.ready:
            raise HAUnavailable("offline")
        return {"states":[{"entity_id":"notify.telegram","state":"unknown","attributes":{}},
                          {"entity_id":"binary_sensor.internet","state":self.sensor,"attributes":{}}],
                "entities":[{"entity_id":"notify.telegram","id":self.identity,"platform":"telegram_bot"},
                            {"entity_id":"binary_sensor.internet","id":"sensor-id"}]}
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
    def event(self,message="hello",**kw):
        for callback in list(self.listeners):
            callback({"event_type":EVENT,"time_fired":"2026-12-02T04:00:00+00:00",
                      "data":{"message":message,**kw}})
    def change(self):
        for callback in list(self.status_listeners):
            callback(self.status())

def recipient(key,target,internet=False):
    return dict(key=key,target=target,requires_internet=internet,consolidate=True,max_length=4000,enabled=True)

class RuntimeTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.ha=HA()
        self.ctrl=Notifications(self.ha,self.root)
        self.addCleanup(self.ctrl.close)
        self.cfg=copy.deepcopy(DEFAULT)
        self.cfg.update(enabled=True,include_time=False,internet_sensor="binary_sensor.internet",
                        recipients=[recipient("registry-id","notify.telegram",True),recipient(PERSISTENT,PERSISTENT)])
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
        self.until(lambda:self.ctrl.runtime.queue.status("registry-id") is not None and self.ctrl.runtime.queue.status("registry-id")["state"]=="unknown")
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
        self.assertEqual(self.ctrl.runtime.queue.pending(),[{"recipient":"registry-id","count":1}])
        self.ha.sensor="on"
        self.ha.change()
        self.until(lambda:len(self.ha.calls)==2)
        self.assertEqual(self.ha.calls[-1][2]["message"],"before")
    def test_changed_registry_id_never_reroutes(self):
        self.ha.sensor="off"
        self.ctrl.configure(self.cfg)
        self.ha.event("private")
        self.until(lambda:len(self.ha.calls)==1)
        self.ha.identity="replacement"
        self.ha.sensor="on"
        self.ha.change()
        time.sleep(.1)
        self.assertEqual(len(self.ha.calls),1)
        self.assertEqual(self.ctrl.view()["runtime"]["statuses"]["registry-id"]["reason"],"recipient_unavailable")
        self.ha.identity="registry-id"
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
    def test_native_websocket_event_and_delivery(self):
        from test_service import HAWebSocketFixture, ws_serve
        from dh_lib_ha import HAClient
        if ws_serve is None:
            self.skipTest("native websocket fixture unavailable")
        import websocket
        fixture=HAWebSocketFixture({"ha":True,"nonce":None})
        self.addCleanup(fixture.close)
        client=HAClient(token="test",connect=lambda *a,**k:websocket.create_connection(
            fixture.url,timeout=1),timeout=2,registries=True)
        self.addCleanup(client.stop)
        client.start()
        self.until(lambda:client.ready and client.status()["resources"]["entities"]["fresh"])
        ctrl=Notifications(client,self.root)
        self.addCleanup(ctrl.close)
        self.until(lambda:all(client.status()["resources"][x]["fresh"] for x in ("entities","devices","areas")))
        ctrl.configure(self.cfg)
        self.until(lambda:client.status()["events"].get(EVENT,{}).get("state")=="active")
        fixture.fire_notify("native event")
        self.until(lambda:len(fixture.service_calls)==2)
        self.until(lambda:not ctrl.runtime.queue.pending())
        self.assertEqual({m["domain"] for m in fixture.service_calls},{"notify","persistent_notification"})
        self.assertTrue(all(m["service_data"]["message"]=="native event" for m in fixture.service_calls))
        ctrl.configure({**self.cfg,"enabled":False})
        self.until(lambda:EVENT not in client.status()["events"])
        self.assertIn("unsubscribe_events",fixture.requests)
        self.assertTrue(client.ready)
        self.assertFalse(fixture.errors)
        self.assertEqual(fixture.requests.count("subscribe_entities"),1)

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
