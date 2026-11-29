"""Isolated Ingress fixture; never accesses live MQTT, HA or GitHub."""
import tempfile
from pathlib import Path
from catalog_web import make_server
from discovery_contract import ProductSources
from event_journal import EventJournal

sources = ProductSources()
sources.apply("DigitalHouses/Global/digitalhouses_pve_agent/sync", '{"repository":"https://github.com/DigitalHouses/home-assistant-apps","product_path":"digitalhouses_pve_agent","version":"0.5.107","type":"agent"}')
sources.apply("DigitalHouses/Global/digitalhouses_pbs_agent/sync", '{"repository":"https://github.com/DigitalHouses/home-assistant-apps","product_path":"digitalhouses_pbs_agent","version":"0.1.21","type":"agent"}')
report = {"state":"OK","last_run":"2026-11-29T05:00:00+00:00","updated":7,"unchanged":1,"issues":[],
          "restart_required":True,"restart_pending":[{"product":"digitalhouses_pve_agent","path":"packages/dh/pve.yaml","changed_at":1795928400}],
          "resources":[{"name":"digitalhouses_pve_agent / pve.yaml","product":"digitalhouses_pve_agent","kind":"Package","status":"Updated","source":"digitalhouses_pve_agent/packages/common/pve.yaml","local_path":"packages/dh/pve.yaml","github_sha256":"abc123","local_sha256":"abc123"}]}
report["resources"].extend({"name":f"digitalhouses_pbs_agent / dh-system/view{i}","product":"digitalhouses_pbs_agent","kind":"View","status":"Updated","source":f"digitalhouses_pbs_agent/dashboards/ru/{i}_pbs.yaml","storage_dashboard":"dh-system","view_path":f"view{i}"} for i in range(5))
report["resources"].append({"name":"dh-system","kind":"Dashboard","status":"Updated"})
def sync():
    report.update(restart_required=False,restart_pending=[],updated=0,unchanged=7,
                  resources=[dict(r,status="Current") for r in report["resources"]])
with tempfile.TemporaryDirectory() as tmp:
    journal = EventJournal(Path(tmp)/"journal.db")
    server=make_server(sources,port=0,version="0.6.12",auto_status=lambda:report.copy(),auto_sync=sync,journal=journal,timezone_source=lambda:("Asia/Almaty",False),health_source=lambda:{"language":"ru","ha":"ok","mqtt":"ok","telemetry":"ok"})
    print(server.server_port,flush=True)
    server.serve_forever()
