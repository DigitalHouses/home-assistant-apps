"""Isolated real Ingress fixture for the optional Chromium acceptance test."""
from types import SimpleNamespace
import tempfile
from pathlib import Path
import sys

from dh_lib_journal import Journal, LIMIT
from journal_events import LOCALES, PRODUCT_NAME, VALUE_LOCALES, ICONS
from ingress import serve

def main():
    with tempfile.TemporaryDirectory() as tmp:
        journal=Journal(Path(tmp)/"journal.sqlite3",product="digitalhouses_system_globals_app",
                        product_name=PRODUCT_NAME,locales=LOCALES,value_locales=VALUE_LOCALES,icons=ICONS)
        journal.start("0.1.9")
        for i in range(1,LIMIT):
            journal.record("warning" if i%10==0 else "info","gate_not_ready",
                           gate=f"TEST-{i:04d}",reason="awaiting_probe",
                           **{f"detail_{n}":"💡"*500 for n in range(5)})
        facts={"ha_language":"ru","mqtt_connected":True,"gates":{"ha_ready":True,"mqtt_ready":True},"diagnostics":{},"ha_timezone":"Asia/Almaty","telemetry_status":"ok","journal_debug":False}
        profile={"brightness":None,"volume":None,"transition_seconds":None,"color_temp_kelvin":None,"rgb_color":None,"voice_notifications_enabled":None,"noncritical_sound_notifications_enabled":None}
        state={"night_mode":"off","config":{"night_start":"22:00","night_end":"07:00","timezone":"Asia/Almaty","auto_switch":None},"profiles":{"day":dict(profile),"night":dict(profile)}}
        management={"installed_version":"0.1.10","operation":"idle"}
        class Service:
            ha_timezone=SimpleNamespace(snapshot=lambda: ("Asia/Almaty", False))
            def __init__(self,journal):
                self.journal=journal
            def submit(self,topic,payload):
                if topic=="DigitalHouses/Global/night_mode/set":
                    assert payload in ("on","off")
                    state["night_mode"]=payload
                elif topic=="DigitalHouses/digitalhouses_system_globals_app/config/set":
                    state["config"].update(payload)
                elif topic=="DigitalHouses/digitalhouses_system_globals_app/profiles/set":
                    for mode,patch in payload.items():
                        state["profiles"][mode].update(patch)
                elif topic=="internal/restart":
                    assert payload=={"confirm":True}
                    management.update(operation="restart_requested")
                else:
                    raise AssertionError(topic)
                return self.view()
            def view(self):
                return {"state":state,"version":"0.1.10","app_management":management,"card":{"state":"idle"},"zigbee_bridges":{},"lifecycle":{},**facts}
        server=serve(Service(journal),host="127.0.0.1",port=int(sys.argv[1]) if len(sys.argv)>1 else 0,allowed={"127.0.0.1"})
        print(server.server_address[1],flush=True)
        try:
            for line in sys.stdin:
                cmd=line.strip()
                if cmd=="mode":
                    state["night_mode"]="on"
                    journal.info("night_mode_on",notify=True)
                elif cmd=="offline":
                    facts.update(mqtt_connected=False,gates={"ha_ready":False,"mqtt_ready":False},diagnostics={"ha_ready":{"reason":"awaiting_probe"},"mqtt_ready":{"reason":"disconnected"}},telemetry_status="warning")
                elif cmd=="append":
                    journal.success("gate_ready",gate="NEW-ROW")
                elif cmd=="fail":
                    with journal.db:
                        journal.db.execute("CREATE TRIGGER fail_insert BEFORE INSERT ON events BEGIN SELECT RAISE(ABORT,'failure'); END")
                    journal.warning("gate_not_ready",gate="DROPPED-ROW",reason="awaiting_probe")
                elif cmd=="exit":
                    break
                print("ok",flush=True)
        finally:
            server.shutdown()
            server.server_close()
            journal.close()

if __name__=="__main__":
    main()
