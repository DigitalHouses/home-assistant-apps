"""Real Ingress + real notification runtime, isolated fake HA transport."""
from pathlib import Path
import tempfile
from core import Engine, Store
from ingress import serve
from notifications import Notifications
from service import Service
from test_notifications import HA

with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    ha=HA()
    ctrl=Notifications(ha,root)
    svc=Service(Engine(Store(root/"state.json")),"0.1.25",{"require_z2m":False,"ha_language":"ru"},
                ha_api=ha, notifications=ctrl)
    # Only local Ingress commands; no MQTT, HA token or production destination.
    def submit(topic,payload):
        svc.command(topic,payload)
        svc.update_view()
        return svc.view()
    svc.submit=submit
    server=serve(svc,host="127.0.0.1",port=0,allowed={"127.0.0.1"})
    print(server.server_address[1],flush=True)
    try:
        input()
    finally:
        server.shutdown()
        server.server_close()
        ctrl.close()
        svc.executor.shutdown(wait=False)
