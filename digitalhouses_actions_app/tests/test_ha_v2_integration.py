"""HA v2 runtime acceptance: no I/O on cache reads, outage isolation and wire reconnect."""
import json
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch
from types import SimpleNamespace

from actions.control import HAClient as DomainControl
from actions.ha_registry import HARegistryClient
from actions.ingress import lighting_source
from actions import lights
from dh_lib_ha import HAClient, HAUnavailable, HAOutcomeUnknown
import test_ha_native_output as native
from test_schedules import row, ID

try:
    from websockets.sync.server import serve
    import websocket
except ImportError:
    serve=None

def until(predicate,timeout=5):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if predicate():return
        time.sleep(.01)
    raise AssertionError("Condition not reached")

def status(ready=True,generation=1):
    return {"phase":"READY" if ready else "RECONNECTING","connected":ready,
            "ready":ready,"generation":generation,"reason":None if ready else "test outage",
            "resources":{k:{"fresh":ready,"error":None,"available":True}
                         for k in ("config","devices","entities","areas")}}

def sun_state():
    now=datetime.now(timezone.utc)
    return {"entity_id":"sun.sun","state":"below_horizon","attributes":{"elevation":-22.5,
                **{field:(now+timedelta(hours=i+1)).isoformat() for i,field in enumerate(lights.FIELDS)}}}

class MigrationTests(unittest.TestCase):
    def build(self,targets):
        app,_,_=native.NativeLightIntegration().build(targets,physical="ON",route=True)
        core=Mock()
        core.ready=False
        core.status.return_value=status(False)
        core.catalog.side_effect=HAUnavailable("HA unavailable")
        core.state.side_effect=HAUnavailable("HA unavailable")
        app._ha_transport=core
        app.registry=HARegistryClient(core)
        app._ha_client=DomainControl(core,metadata_epoch=lambda:app._ha_status_serial if app._ha_metadata_current() else None)
        return app,core

    def test_physical_and_mixed_keys_during_outage(self):
        for targets in ([native.PHYSICAL],[native.PHYSICAL,native.TV,native.LAB]):
            app,core=self.build(targets)
            # Deliberately leave stale HA metadata that contradicts current MQTT.
            app.target_catalog[native.PHYSICAL]={"state":"off","brightness":True}
            results,mqtt=native.NativeLightIntegration().run_button(app)
            self.assertEqual(mqtt,[(native.BASE+"/led_strip/set",{"state":"OFF"})])
            self.assertIn(results[0]["state"],("sent","partial"))
            core.call_service.assert_not_called()

    def test_generation_change_rejects_old_command_and_no_retry(self):
        core=Mock(ready=True)
        core.status.return_value=status(True,1)
        core.state.return_value={"state":"off"}
        control=DomainControl(core)
        control.begin()
        self.assertEqual(control.read_light_state(native.TV),"off")
        core.status.return_value=status(True,2)
        with self.assertRaises(HAUnavailable):control.toggle(native.TV)
        core.call_service.assert_not_called()
        control.begin()
        core.call_service.side_effect=HAOutcomeUnknown("connection lost")
        with self.assertRaises(HAOutcomeUnknown):control.toggle(native.TV)
        core.call_service.assert_called_once()

    def test_clock_only_mqtt_schedule_retains_timezone_during_ha_outage(self):
        app,core=self.build([native.PHYSICAL])
        due=datetime(2026,12,1,3,0,tzinfo=timezone.utc)
        config=row({"kind":"time","time":"08:00"},[
            {"entity_id":native.PHYSICAL,"operation":"off","data":{}},
            {"entity_id":native.TV,"operation":"on","data":{}}])
        app.config["schedules"]={ID:config}
        app.schedule_engine.baseline("Asia/Almaty",sun_state(),due-timedelta(seconds=1))
        app.schedule_engine.ha_disconnected()
        app.schedule_engine.tick(due)
        job=app._jobs.get_nowait()
        self.assertEqual(job[4],[{"service":"light.turn_off","target":{"entity_id":[native.PHYSICAL]}}])
        self.assertTrue(app._jobs.empty())
        core.call_service.assert_not_called()

    def test_reconnect_sun_snapshot_is_display_only(self):
        app,core=self.build([native.PHYSICAL])
        app._ha_generation=1
        app.sensor_engine.baseline([sun_state()])
        app.solar_clock.reset("Asia/Almaty");app.solar_clock.observe(sun_state())
        app._invalidate_ha()
        source,factor,elevation,fallback=lighting_source(app,app.sensor_engine)
        self.assertEqual((factor,elevation,fallback),(0.,-22.5,True))
        self.assertFalse(app.sensor_engine.ready)
        self.assertIsNone(app.solar_clock.factor())
        self.assertFalse(app._ha_current())

@unittest.skipUnless(serve,"DEV native WebSocket dependencies not installed")
class WirePilot(unittest.TestCase):
    def test_runtime_native_wire_reconnect_and_physical_mqtt(self):
        sessions=[];commands=[];errors=[]
        permit=threading.Event();permit.set()
        first_sun=sun_state()
        snapshot={eid:{"s":state,"a":attrs,"c":"ctx","lc":time.time()}
                  for eid,state,attrs in [(native.TV,"off",{}),(native.PHYSICAL,"on",{}),
                                            ("sun.sun","below_horizon",first_sun["attributes"])]}
        def handler(ws):
            last=0
            try:
                if not permit.is_set():
                    ws.close(code=1012);return
                sessions.append(ws)
                ws.send(json.dumps({"type":"auth_required","ha_version":"2026.11.0"}))
                self.assertEqual(json.loads(ws.recv(timeout=2))["type"],"auth")
                ws.send(json.dumps({"type":"auth_ok","ha_version":"2026.11.0"}))
                for raw in ws:
                    msg=json.loads(raw);ident=msg["id"];kind=msg["type"];commands.append(msg)
                    if ident<=last:errors.append("id_reuse")
                    last=ident
                    def result(value=None):
                        ws.send(json.dumps({"type":"result","id":ident,"success":True,"result":value}))
                    if kind=="subscribe_entities":
                        result();ws.send(json.dumps({"id":ident,"type":"event","event":{"a":snapshot}}))
                    elif kind=="subscribe_events":result()
                    elif kind=="get_config":result({"time_zone":"Asia/Almaty","unit_system":{"temperature":"°C"}})
                    elif kind=="config/entity_registry/list":result([
                        {"entity_id":native.TV,"platform":"template"},{"entity_id":native.PHYSICAL,"platform":"mqtt"}])
                    elif kind.startswith("config/"):result([])
                    elif kind=="ping":ws.send(json.dumps({"id":ident,"type":"pong"}))
                    elif kind=="call_service":result()
                    else:errors.append(kind)
            except Exception as exc:
                if not type(exc).__name__.startswith("ConnectionClosed"):errors.append(type(exc).__name__)
        server=serve(handler,"127.0.0.1",0,ping_interval=None)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.shutdown)
        endpoint=f"ws://127.0.0.1:{server.socket.getsockname()[1]}/api/websocket"
        app,_,_=native.NativeLightIntegration().build([native.PHYSICAL,native.TV],physical="ON",route=True)
        core=HAClient("test-token",heartbeat=.15,pong_timeout=.6,timeout=1,reconnect_max=.4,registries=True)
        app._ha_transport=core;app.registry=HARegistryClient(core)
        app._ha_client=DomainControl(core,metadata_epoch=lambda:app._ha_status_serial if app._ha_metadata_current() else None)
        app.diagnostic=Mock()
        results=[]
        app._publish_action=lambda **kw:results.append(kw) if kw["state"]!="queued" else None
        worker=threading.Thread(target=app._run_actions,daemon=True)
        def cleanup():
            app._stop.set();app._stop_ha();worker.join(2)
        self.addCleanup(cleanup)
        with patch("dh_lib_ha.client.WS",endpoint):
            app._start_ha();worker.start()
            until(app._ha_metadata_current)
            self.assertEqual(app._ha_generation,1)
            self.assertEqual(app.solar_clock.factor(),0.)
            until(lambda:sum(m["type"]=="ping" for m in commands)>=3)
            self.assertEqual(len(sessions),1)
            self.assertTrue(app._jobs.empty())
            permit.clear();sessions[0].close(code=1012,reason="restart")
            until(lambda:not app.sensor_engine.ready)
            self.assertEqual(lighting_source(app,app.sensor_engine)[1:],(0.,-22.5,True))
            app._on_message(None,None,native.packet(native.BASE+"/"+native.NAME,{"action":"double"}))
            until(lambda:len(results)==1)
            published=[(topic,json.loads(body)) for topic,body,_ in app.client.published if topic.endswith("/set")]
            self.assertEqual(published,[(native.BASE+"/led_strip/set",{"state":"OFF"})])
            self.assertFalse(any(m["type"]=="call_service" for m in commands))
            permit.set()
            until(lambda:app._ha_generation==2 and app._ha_metadata_current())
            self.assertEqual(len(results),1)
            self.assertEqual(app.solar_clock.factor(),0.)
            self.assertFalse(lighting_source(app,app.sensor_engine)[3])
            self.assertFalse(any(m["type"]=="get_states" for m in commands))
            self.assertEqual(errors,[])
            self.assertEqual(sum(m["type"]=="config/entity_registry/list" for m in commands),2)
            self.assertEqual(sum(m["type"]=="get_config" for m in commands),2)
            self.assertEqual([c.args[1] for c in app.diagnostic.call_args_list if c.args[1] in ("ha_connected","ha_disconnected")],
                             ["ha_connected","ha_disconnected","ha_connected"])
            cleanup()
