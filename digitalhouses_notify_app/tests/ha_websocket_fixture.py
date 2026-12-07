"""Loopback HA protocol fixture adapted from the Globals notification test."""
import json
import threading

try:
    from websockets.sync.server import serve as ws_serve
except ImportError:
    ws_serve=None


class HAWebSocketFixture:
    """Native loopback HA wire with compressed entity updates, no REST polling."""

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
                        ws.send(json.dumps({"type":"event","id":ident,"event":{"a":{"notify.telegram":{"s":"unknown","a":{"friendly_name":"Telegram"},"c":"ctx","lc":1700000000},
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
                elif kind=="config/area_registry/list" and self.observed.get("drop_area",0)>0:
                    self.observed["drop_area"]-=1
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

    def disconnect(self):
        with self.lock:
            sockets=list(self.active)
        for ws in sockets:
            ws.close(code=1012)

    def close(self):
        self.disconnect()
        self.server.shutdown()
        self.thread.join(3)
