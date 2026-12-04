import json
import queue
import hashlib
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
from datetime import datetime,timezone
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import urllib.request

from core import Engine,Store,ContractError,GLOBAL,PRODUCT
from gates import HAResult,ha_probe
from dh_lib_ha import CoreAPI, HAClient, HATimezone, VERSION as HA_VERSION
from discovery import (discovery,translate,projections,FIELD,LEASE,PROBE,LOOP,AVAIL,
                       DISCOVERY,SYNC,GATE_EVENT,CTRL,state_topic,PREFIX)
from lifecycle import Lifecycle
from service import Service
from ingress import serve
from dh_lib_journal import Journal
from journal_events import LOCALES

NOW=datetime(2026,11,26,12,tzinfo=timezone.utc)

def local_core(server):
    # Exercise the actual library transport against an isolated native-API fixture.
    def opener(req, *, timeout):
        path=req.full_url.removeprefix("http://supervisor/core/api")
        return urllib.request.urlopen(urllib.request.Request(
            f"http://127.0.0.1:{server.server_port}"+path,
            headers=dict(req.header_items())),timeout=timeout)
    return CoreAPI("test", timeout=3, opener=opener)


class ContractTests(unittest.TestCase):
    def test_discovery_and_independent_colors(self):
        cfg=discovery("0.1.0")
        self.assertEqual(cfg["device"]["sw_version"],"0.1.0")
        self.assertEqual(cfg["components"]["night_mode"]["command_topic"],GLOBAL+"/set")
        self.assertEqual(cfg["components"]["system_ready"]["state_topic"],LEASE)
        self.assertGreater(cfg["components"]["system_ready"]["expire_after"],0)
        self.assertEqual(cfg["components"]["night_mode_event"]["event_types"],["night_mode_on","night_mode_off"])
        for k,c in cfg["components"].items():
            self.assertEqual(c["default_entity_id"],c["platform"]+"."+PREFIX+"_"+k)
        topic,p=translate(FIELD+"night_rgb_color/set","#0000FF")
        self.assertEqual(topic,PRODUCT+"/profiles/set")
        self.assertEqual(p,{"night":{"rgb_color":[0,0,255]}})
        with tempfile.TemporaryDirectory() as t:
            e=Engine(Store(Path(t)/"state.json"))
            e.command(topic,p,NOW)
            out=e.state
            self.assertIsNone(out["profiles"]["night"]["color_temp_kelvin"])
            q=translate(FIELD+"night_color_temp_kelvin/set","3000")
            e.command(*q,NOW)
            self.assertEqual(e.state["profiles"]["night"]["rgb_color"],[0,0,255])
            self.assertEqual(e.state["profiles"]["night"]["color_temp_kelvin"],3000)
            self.assertIn("3000",[m.payload for m in projections(e.state)])
            self.assertIn("#0000FF",[m.payload for m in projections(e.state)])
            e.command(GLOBAL+"/set","on",NOW)
            active={m.topic:m.payload for m in projections(e.state)}
            self.assertEqual(active[state_topic("active_color_temp_kelvin")],"3000")
            self.assertEqual(active[state_topic("active_rgb_color")],"[0,0,255]")
            e.command(*translate(FIELD+"night_rgb_color/set",""),NOW)
            self.assertEqual(e.state["profiles"]["night"]["color_temp_kelvin"],3000)
            before=e.state
            broken=e.state
            broken["profiles"]["night"]["rgb_color"]=[1,2,300]
            value={k:broken[k] for k in ("night_mode","config","profiles")}
            with self.assertRaises(ContractError):
                e.import_settings(value,NOW)
            self.assertEqual(e.state,before)

    def test_journal_observer_failure_does_not_interrupt_commands(self):
        with tempfile.TemporaryDirectory() as t:
            journal=Journal(Path(t)/"journal.sqlite3",product="test",locales=LOCALES)
            self.addCleanup(journal.close)
            svc=Service(Engine(Store(Path(t)/"state.json")),"0.1.8",{"require_z2m":True},journal=journal)
            self.addCleanup(svc.executor.shutdown)
            def broken(view):
                raise RuntimeError("observer fault")
            svc.journal_observer.observe=broken
            svc.command(GLOBAL+"/set","on")
            svc.update_view()
            self.assertEqual(svc.view()["state"]["night_mode"],"on")
            self.assertEqual(journal.snapshot()["rejected"],1)
            svc.command(GLOBAL+"/set","off")
            svc.update_view()
            self.assertEqual(svc.view()["state"]["night_mode"],"off")

    def test_lifecycle_disconnect_is_not_shutdown(self):
        l=Lifecycle()
        self.assertEqual(l.observe(HAResult("RUNNING",True,True),NOW),[])
        out=l.observe(HAResult(None,False,False),NOW)
        self.assertEqual([m.payload["event_type"] for m in out],["ha_connection_lost"])
        self.assertIsNone(l.values(NOW)["ha_stopped_at"])
        self.assertIsNone(l.values(NOW)["ha_uptime_seconds"])

    def test_pinned_ha_library(self):
        app=Path(__file__).resolve().parents[1]
        lock=json.loads((app/"dh-lib-ha.lock.json").read_text())
        self.assertEqual(lock["version"],HA_VERSION)
        self.assertEqual(lock["tag"],"dh-lib-ha-v2.1.1")
        self.assertEqual(lock["commit"],"b72ee4626815a191a63800787e830c21a56b97f0")
        library=app/"rootfs/app/dh_lib_ha"
        self.assertEqual(set(lock["files"]),{str(p.relative_to(library)) for p in library.rglob("*.py")})
        for name,digest in lock["files"].items():
            self.assertEqual(hashlib.sha256((library/name).read_bytes()).hexdigest(),digest)

    def test_restart_preserves_timezone_not_readiness(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            cache=root/"ha_timezone"
            cache.write_text("Asia/Almaty\n")
            svc=Service(Engine(Store(root/"state.json")),"0.1.18",{"require_z2m":False},
                        ha_timezone=HATimezone(cache))
            self.addCleanup(svc.executor.shutdown)
            self.assertEqual(svc.view()["ha_timezone"],"Asia/Almaty")
            self.assertFalse(svc.view()["gates"]["system_ready"])
            self.assertEqual(svc._ha_wait("fresh"),HAResult(None,False,False))
            self.assertEqual(svc.view()["ha_timezone"],"Asia/Almaty")
            svc.ha_timezone.update("UTC")
            svc.update_view()
            self.assertEqual(svc.view()["ha_timezone"],"UTC")

    def test_ha_probe_actual_http_result(self):
        current={"value":"old","state":"RUNNING","online":True,"entity":"sensor.probe"}
        requests=[]
        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.headers.get("Authorization")!="Bearer test":
                    self.send_error(401);return
                requests.append(self.path)
                if not current["online"]:
                    self.send_error(503);return
                data={"state":current["state"],"time_zone":"Asia/Almaty","language":"ru"} if self.path=="/config" else {"state":current["value"],"entity_id":current["entity"]}
                b=json.dumps(data).encode();self.send_response(200);self.end_headers();self.wfile.write(b)
            def log_message(self,*a):pass
        h=ThreadingHTTPServer(("127.0.0.1",0),H)
        threading.Thread(target=h.serve_forever,daemon=True).start()
        self.addCleanup(h.server_close);self.addCleanup(h.shutdown)
        core=local_core(h)
        self.assertFalse(ha_probe(core,"fresh","sensor.probe").nonce_seen)
        self.assertEqual(requests,["/config","/states/sensor.probe"])
        current["value"]="fresh"
        result=ha_probe(core,"fresh","sensor.probe")
        self.assertTrue(result.nonce_seen)
        self.assertTrue(result.reachable)
        self.assertEqual(result.time_zone,"Asia/Almaty")
        self.assertEqual(result.language,"ru")
        current["entity"]="sensor.other"
        result=ha_probe(core,"fresh","sensor.probe")
        self.assertFalse(result.nonce_seen)
        self.assertTrue(result.reachable)
        current["state"]="STOPPING"
        requests.clear()
        result=ha_probe(core,"fresh","sensor.probe")
        self.assertEqual(result.state,"STOPPING")
        self.assertFalse(result.nonce_seen)
        self.assertEqual(requests,["/config"])
        current["online"]=False
        self.assertEqual(ha_probe(core,"fresh","sensor.probe"),HAResult(None,False,False))
        with tempfile.TemporaryDirectory() as tmp:
            cache=Path(tmp)/"ha_timezone"
            zone=HATimezone(cache)
            zone.update("Asia/Almaty")
            zone.update(ha_probe(core,"fresh","sensor.probe").time_zone)
            self.assertEqual(HATimezone(cache).snapshot(),("Asia/Almaty",False))
            current.update(online=True,state="RUNNING",entity="sensor.probe")
            self.assertTrue(ha_probe(core,"fresh","sensor.probe").nonce_seen)


try:
    from websockets.sync.server import serve as ws_serve
except ImportError:
    ws_serve=None


class HAWebSocketFixture:
    """Native loopback HA wire with compressed entity updates, no REST polling."""
    entity="sensor."+PREFIX+"_ha_probe"

    def __init__(self, observed):
        self.observed=observed
        self.lock=threading.Lock()
        self.active={}
        self.event_subs={}
        self.service_calls=[]
        self.requests=[]
        self.errors=[]
        self.server=ws_serve(self.handle,"127.0.0.1",0,ping_interval=None)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.url="ws://127.0.0.1:"+str(self.server.socket.getsockname()[1])+"/api/websocket"

    def handle(self, ws):
        try:
            if not self.observed["ha"]:
                ws.close()
                return
            ws.send(json.dumps({"type":"auth_required"}))
            auth=json.loads(ws.recv(timeout=3))
            if auth!={"type":"auth","access_token":"test"}:
                raise AssertionError("auth")
            ws.send(json.dumps({"type":"auth_ok"}))
            last_id=0
            for raw in ws:
                m=json.loads(raw)
                ident,kind=m["id"],m["type"]
                if ident<=last_id:
                    raise AssertionError("id reuse")
                last_id=ident
                self.requests.append(kind)
                def result(value=None):
                    ws.send(json.dumps({"type":"result","id":ident,"success":True,"result":value}))
                if kind=="subscribe_entities":
                    with self.lock:
                        result()
                        ws.send(json.dumps({"type":"event","id":ident,"event":{"a":{self.entity:{
                            "s":self.observed["nonce"] or "unknown","a":{},"c":"ctx","lc":1700000000},
                            "notify.telegram":{"s":"unknown","a":{"friendly_name":"Telegram"},"c":"ctx","lc":1700000000},
                            "binary_sensor.internet":{"s":"on","a":{},"c":"ctx","lc":1700000000}}}}))
                        self.active[ws]=ident
                elif kind=="subscribe_events":
                    with self.lock:
                        if m["event_type"]=="dh_notify" and self.observed.get("reject_notify",0)>0:
                            self.observed["reject_notify"]-=1
                            ws.send(json.dumps({"type":"result","id":ident,"success":False,
                                                "error":{"code":"unknown_error","message":"synthetic rejection"}}))
                        else:
                            self.event_subs[(ws,ident)]=m["event_type"]
                            result()
                elif kind=="unsubscribe_events":
                    with self.lock:
                        self.event_subs.pop((ws,m["subscription"]),None)
                        result()
                elif kind in ("call_service","execute_script"):
                    self.service_calls.append(m)
                    result({"context":{"id":"service-context"}})
                elif kind=="get_config":
                    result({"state":"RUNNING","time_zone":"Asia/Almaty","language":"ru"})
                elif kind=="config/entity_registry/list":
                    result([{"id":"a"*32,"entity_id":"notify.telegram","platform":"telegram_bot"},
                            {"id":"c"*32,"entity_id":"binary_sensor.internet","platform":"test"}])
                elif kind.startswith("config/"):
                    result([])
                elif kind=="ping":
                    ws.send(json.dumps({"type":"pong","id":ident}))
                else:
                    raise AssertionError(kind)
        except Exception as e:
            if not type(e).__name__.startswith("ConnectionClosed"):
                self.errors.append(str(e))
        finally:
            with self.lock:
                self.active.pop(ws,None)
                for key in list(self.event_subs):
                    if key[0] is ws:
                        self.event_subs.pop(key)

    def fire_notify(self,text):
        with self.lock:
            for (ws,ident),event_type in list(self.event_subs.items()):
                if event_type=="dh_notify":
                    ws.send(json.dumps({"type":"event","id":ident,"event":{
                        "event_type":event_type,"data":{"message":text},"origin":"LOCAL",
                        "time_fired":"2026-12-02T04:00:00+00:00","context":{"id":"event-context"}}}))

    def update(self, nonce):
        with self.lock:
            for ws,ident in list(self.active.items()):
                try:
                    ws.send(json.dumps({"type":"event","id":ident,"event":{"c":{self.entity:{"+":{"s":nonce}}}}}))
                except Exception as e:
                    if not type(e).__name__.startswith("ConnectionClosed"):
                        self.errors.append(str(e))

    def disconnect(self):
        with self.lock:
            sockets=list(self.active)
        for ws in sockets:
            ws.close(code=1012)

    def close(self):
        self.disconnect()
        self.server.shutdown()
        self.thread.join(3)


class HASimulatedSocket:
    """Dependency-free HA wire fixture for CI without DEV websockets server."""
    def __init__(self, owner):
        self.owner=owner
        self.inbox=queue.Queue()
        self.inbox.put({"type":"auth_required"})
        self.timeout=.1
        self.subscription=None
        self.last_id=0

    def settimeout(self, timeout):
        self.timeout=min(timeout,.1)

    def send(self, raw):
        m=json.loads(raw)
        kind=m["type"]
        if kind=="auth":
            if m.get("access_token")!="test":
                raise AssertionError("auth")
            self.inbox.put({"type":"auth_ok"})
            return
        ident=m["id"]
        if ident<=self.last_id:
            self.owner.errors.append("id reuse")
        self.last_id=ident
        self.owner.requests.append(kind)
        def result(value=None):
            self.inbox.put({"type":"result","id":ident,"success":True,"result":value})
        if kind=="subscribe_entities":
            with self.owner.lock:
                result()
                self.subscription=ident
                self.inbox.put({"id":ident,"type":"event","event":{"a":{
                    HAWebSocketFixture.entity:{"s":self.owner.observed["nonce"] or "unknown",
                    "a":{},"c":"ctx","lc":1700000000}}}})
        elif kind=="subscribe_events":
            result()
        elif kind=="get_config":
            result({"state":"RUNNING","time_zone":"Asia/Almaty","language":"ru"})
        elif kind.startswith("config/"):
            result([])
        elif kind=="ping":
            self.inbox.put({"type":"pong","id":ident})
        else:
            self.owner.errors.append(kind)

    def recv(self):
        try:
            value=self.inbox.get(timeout=self.timeout)
        except queue.Empty:
            raise TimeoutError from None
        return "" if value is None else json.dumps(value)

    def shutdown(self):
        self.inbox.put(None)

    def close(self):
        self.shutdown()


class HASimulatedFixture:
    def __init__(self, observed):
        self.observed=observed
        self.lock=threading.Lock()
        self.active=None
        self.requests=[]
        self.errors=[]

    def connect(self, *args, **kwargs):
        if not self.observed["ha"]:
            raise OSError("fixture offline")
        with self.lock:
            self.active=HASimulatedSocket(self)
            return self.active

    def update(self, nonce):
        with self.lock:
            if self.active and self.active.subscription is not None:
                self.active.inbox.put({"id":self.active.subscription,"type":"event",
                    "event":{"c":{HAWebSocketFixture.entity:{"+":{"s":nonce}}}}})

    def disconnect(self):
        with self.lock:
            if self.active:
                self.active.shutdown()

    def close(self):
        self.disconnect()


@unittest.skipUnless(os.environ.get("DH_TEST_MOSQUITTO"),"isolated broker binary not configured")
class LiveService(unittest.TestCase):
    def wait(self,predicate,timeout=22):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            if predicate():return
            time.sleep(.05)
        self.fail("Timed out waiting for expected live state")

    def _live_scenario(self, scenario):
        import paho.mqtt.client as mqtt
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            with socket.socket() as sock:
                sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
            broker=subprocess.Popen([os.environ["DH_TEST_MOSQUITTO"],"-p",str(port)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            self.addCleanup(self.stop_proc,broker)
            def broker_up():
                try:
                    with socket.create_connection(("127.0.0.1",port),timeout=.1):return True
                except OSError:return False
            self.wait(broker_up,5)
            received=[]
            initial_ready = scenario != "zigbee"
            observed={"nonce":None,"ha":True,"healthy":initial_ready,"accept_nonce":initial_ready}
            ha_wire=HAWebSocketFixture(observed) if ws_serve else HASimulatedFixture(observed)
            self.addCleanup(ha_wire.close)
            connect=None
            if ws_serve:
                ws_patch=patch("dh_lib_ha.client.WS",ha_wire.url)
                ws_patch.start();self.addCleanup(ws_patch.stop)
            else:
                connect=ha_wire.connect
            actor=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,protocol=mqtt.MQTTv5)
            def onmsg(client,u,msg):
                value=msg.payload.decode()
                received.append((msg.topic,value))
                if msg.topic==PROBE and observed["accept_nonce"]:
                    observed["nonce"]=value
                    ha_wire.update(value)
                if msg.topic.endswith("/bridge/request/health_check"):
                    q=json.loads(value)
                    r={"transaction":q["transaction"],"status":"ok","data":{"healthy":observed["healthy"]}}
                    client.publish(msg.topic.replace("/request/","/response/"),json.dumps(r),qos=1)
            actor.on_message=onmsg
            actor.connect("127.0.0.1",port);actor.subscribe("#",qos=1);actor.loop_start()
            self.addCleanup(actor.loop_stop);self.addCleanup(actor.disconnect)
            def pub(topic,value,retain=False):
                actor.publish(topic,value if isinstance(value,str) else json.dumps(value),qos=1,retain=retain).wait_for_publish(timeout=3)
            # Old retained on alone is not positive readiness.
            pub("DigitalHouses/Global/system_ready/state","on",True)
            pub("zigbee2mqtt/bridge/state",{"state":"online"},True)
            pub("zigbee2mqtt/bridge/info",{"version":"2.8.0"},True)
            pub("zigbee2mqtt/bridge/devices",[],True)
            pub("floor/second/zigbee/bridge/state",{"state":"online"},True)
            pub("floor/second/zigbee/bridge/info",{"version":"2.8.0"},True)
            pub("floor/second/zigbee/bridge/devices",[],True)
            pub("homeassistant/status","online",True)
            journal=Journal(root/"journal.sqlite3",product="digitalhouses_system_globals_app",locales=LOCALES)
            journal.start("0.1.0")
            self.addCleanup(journal.close)
            supervisor=Mock();supervisor.restart_self.return_value=True
            svc=Service(Engine(Store(root/"state.json")),"0.1.0",{"require_z2m":True},supervisor_api=supervisor,journal=journal,ha_api=HAClient("test",connect=connect,timeout=2,reconnect_max=.3,heartbeat=.5,pong_timeout=2,registries=True),ha_timezone=HATimezone(root/"ha_timezone"))
            stop=threading.Event()
            errors=[]
            def run():
                try:svc.run("127.0.0.1",port,None,None,stop.is_set)
                except BaseException as e:errors.append(e)
            worker=threading.Thread(target=run,daemon=True);worker.start()
            def stop_service():
                stop.set();worker.join(12)
                self.assertFalse(worker.is_alive())
                self.assertEqual(errors,[])
            self.addCleanup(stop_service)
            http=serve(svc,host="127.0.0.1",port=0,allowed={"127.0.0.1"})
            self.addCleanup(http.server_close);self.addCleanup(http.shutdown)
            def cmd(topic,payload):
                req=urllib.request.Request(f"http://127.0.0.1:{http.server_port}/api/command",data=json.dumps({"topic":topic,"payload":payload}).encode(),headers={"Content-Type":"application/json"})
                with urllib.request.urlopen(req,timeout=20) as r:return json.load(r)
            self.wait(lambda:svc.view()["gates"]["mqtt_ready"])
            if scenario == "zigbee":
                self.assertFalse(svc.view()["gates"]["system_ready"])
                self.assertFalse(svc.view()["gates"]["ha_ready"])
                observed["healthy"]=True;observed["accept_nonce"]=True
            self.wait(lambda:svc.view()["gates"]["system_ready"])
            self.assertEqual(svc.view()["ha_language"],"ru")
            self.assertEqual(svc.view()["ha_timezone"],"Asia/Almaty")
            self.assertEqual(set(svc.view()["zigbee_bridges"]),{"zigbee2mqtt","floor/second/zigbee"})
            self.assertTrue(any(t==SYNC for t,v in received))
            self.assertTrue(any(t==DISCOVERY for t,v in received))
            if scenario == "zigbee":
                cmd(GLOBAL+"/set","on")
                pub(GLOBAL+"/set","off")
                self.wait(lambda:svc.view()["state"]["night_mode"]=="off")
                pub("floor/second/zigbee/bridge/state",{"state":"offline"},True)
                self.wait(lambda:not svc.view()["gates"]["zigbee_ready"])
                self.assertFalse(svc.view()["gates"]["system_ready"])
                cmd(GLOBAL+"/set","on")
                self.assertEqual(svc.view()["state"]["night_mode"],"on")
                pub("floor/second/zigbee/bridge/state",{"state":"online"},True)
                pub("floor/second/zigbee/bridge/info",{"version":"2.8.0"},True)
                pub("floor/second/zigbee/bridge/devices",[],True)
                self.wait(lambda:svc.view()["gates"]["system_ready"])
            elif scenario == "ha":
                observed["ha"]=False
                ha_wire.disconnect()
                # Invalidate via WebSocket even without HA MQTT will.
                self.wait(lambda:not svc.view()["gates"]["ha_ready"])
                pub("homeassistant/status","offline",True)
                self.wait(lambda:not svc.view()["gates"]["ha_ready"])
                self.assertFalse(svc.view()["gates"]["system_ready"])
                self.assertEqual(svc.view()["ha_timezone"],"Asia/Almaty")
                self.assertEqual(HATimezone(root/"ha_timezone").snapshot(),("Asia/Almaty",False))
                observed["ha"]=True
                pub("homeassistant/status","online",True)
                self.wait(lambda:svc.view()["gates"]["system_ready"])
            elif scenario == "management":
                cmd(GLOBAL+"/set","on")
                cmd(CTRL+"refresh","PRESS")
                self.wait(lambda:svc.view()["card"]["state"]=="success",28)
                with self.assertRaises(urllib.error.HTTPError) as old:
                    cmd("internal/check_version",{"confirm":True})
                self.assertEqual(old.exception.code,400)
                pub(CTRL+"check_updates","PRESS")
                self.stop_proc(broker)
                self.wait(lambda:not svc.view()["mqtt_connected"],10)
                cmd("internal/restart",{"confirm":True})
                self.wait(lambda:svc.view()["app_management"]["operation"]=="restart_requested",20)
                supervisor.restart_self.assert_called_once()
                supervisor.app_management_info.assert_not_called()
                self.assertFalse(svc.view()["mqtt_connected"])
                cmd(GLOBAL+"/set","off")
                self.assertEqual(svc.view()["state"]["night_mode"],"off")
                self.assertFalse(any(svc.view()["gates"].values()))
            stop_service()
            self.assertEqual(ha_wire.errors,[])
            self.assertNotIn("get_states",ha_wire.requests)
            self.assertEqual(ha_wire.requests.count("subscribe_entities"),ha_wire.requests.count("get_config"))
            rows=journal.snapshot()["rows"]
            codes=[r["code"] for r in rows]
            self.assertEqual(codes[0],"app_started")
            self.assertEqual(codes.count("mqtt_connected"),1)
            if scenario == "zigbee":
                self.assertIn("night_mode_on",codes)
                self.assertIn("night_mode_off",codes)
            self.assertTrue(any(r["code"]=="gate_ready" and r["params"]["gate"]=="System Ready" for r in rows))
            self.assertTrue(any(r["code"]=="gate_not_ready" and r["params"]["gate"]=="System Ready" for r in rows))
            if scenario == "management":
                self.assertIn("mqtt_disconnected",codes)
                self.assertIn("night_mode_on",codes)
                self.assertIn("night_mode_off",codes)
                self.assertIn("operation_success",codes)
                self.assertIn("restart_requested_by_user",codes)
                self.assertIn("restart_accepted",codes)
            actor.disconnect();actor.loop_stop()

    def test_zigbee_readiness_and_commands(self):
        self._live_scenario("zigbee")

    def test_ha_disconnect_and_reconnect(self):
        self._live_scenario("ha")

    def test_refresh_restart_and_offline_commands(self):
        self._live_scenario("management")

    @staticmethod
    def stop_proc(p):
        if p.poll() is None:
            p.terminate()
            try:p.wait(5)
            except subprocess.TimeoutExpired:p.kill();p.wait()


if __name__=="__main__":
    unittest.main()
