"""Isolated Ingress fixture; never accesses live MQTT, HA or GitHub."""
import tempfile
from pathlib import Path
from catalog_web import make_server
from discovery_contract import ProductSources
from event_journal import EventJournal

sources = ProductSources()
sources.apply("DigitalHouses/Global/digitalhouses_pve_agent/sync", '{"repository":"https://github.com/DigitalHouses/home-assistant-apps","product_path":"digitalhouses_pve_agent","version":"0.5.107","type":"agent"}')
report = {"state":"OK","last_run":"2026-11-29T05:00:00+00:00","updated":1,"unchanged":1,"issues":[],
          "restart_required":True,"restart_pending":[{"product":"digitalhouses_pve_agent","path":"packages/dh/pve.yaml","changed_at":1795928400}],
          "resources":[{"name":"digitalhouses_pve_agent / pve.yaml","product":"digitalhouses_pve_agent","kind":"Package","status":"Updated","source":"digitalhouses_pve_agent/packages/common/pve.yaml","local_path":"packages/dh/pve.yaml","github_sha256":"abc123","local_sha256":"abc123"}]}
def sync():
    report.update(restart_required=False,restart_pending=[],updated=0,unchanged=2)
with tempfile.TemporaryDirectory() as tmp:
    journal = EventJournal(Path(tmp)/"journal.db")
    server=make_server(sources,port=0,version="0.6.12",auto_status=lambda:report.copy(),auto_sync=sync,journal=journal,timezone_source=lambda:("Asia/Almaty",False),health_source=lambda:{"language":"ru","ha":"ok","mqtt":"ok","telemetry":"ok"})
    print(server.server_port,flush=True)
    server.serve_forever()
