import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from actions import sensitivity
from actions.catalog import CatalogError
from actions.binding_store import BindingStore
from actions.entity_options import parse_rows,project
from actions.ingress import apply_sensitivity,save_sensor,revision

IEEE="0x0123456789abcdef"
COORD="0x1111111111111111"
EID="binary_sensor.presence"
EXPOSES=[{"name":"sensitivity","property":"sensitivity","type":"numeric","access":7,"value_min":1,"value_max":100,"value_step":1,"unit":"%"},
         {"name":"motion_sensitivity","property":"motion_sensitivity","type":"enum","access":3,"values":["low","high"]},
         {"name":"distance","property":"distance","type":"numeric","access":7,"value_min":0,"value_max":10}]
DEVICE={"ieee_address":IEEE,"type":"Router","friendly_name":"presence","definition":{"exposes":EXPOSES}}
REG=([{"id":"dev","identifiers":[["mqtt","zigbee2mqtt_"+IEEE]],"connections":[]}],[],[])
SOURCES={EID:{"device_id":"dev","integration":"mqtt","state":"off","lux_sources":[]}}

def networks(device=DEVICE):
    return {"z2m":{"info":json.dumps({"coordinator":{"ieee_address":COORD}}).encode(),"devices":json.dumps([{"type":"Coordinator","ieee_address":COORD},device]).encode(),"bridge_state":"online","states":{"presence":{"sensitivity":60,"motion_sensitivity":"low"}}}}

class SensitivityTests(unittest.TestCase):
    def test_verified_types_and_actual(self):
        fields=sensitivity.features(DEVICE)
        for prop in ("sensitivity_level","pir_sensitivity","pir_sensitivity_level","move_sensitivity","far_movement_sensitivity","presence_sensor_sensitivity","motion_detect_sensitivity_level"):
            self.assertTrue(sensitivity.PROPERTY.fullmatch(prop))
        for prop in ("temperature_sensitivity","vibration_sensitivity","sensitivity_distance","sensitivity/set"):
            self.assertIsNone(sensitivity.PROPERTY.fullmatch(prop))
        self.assertEqual(set(fields),{"sensitivity","motion_sensitivity"})
        for v in (0,101,1.5,True,"10"):
            self.assertFalse(sensitivity.valid(fields["sensitivity"],v))
        self.assertTrue(sensitivity.valid(fields["sensitivity"],10))
        self.assertTrue(sensitivity.valid(fields["motion_sensitivity"],"high"))
        rs=sensitivity.routes(networks(),REG,SOURCES,{("z2m","presence","sensitivity")},{})
        self.assertEqual(rs[EID]["fields"]["sensitivity"]["actual"],60)
        self.assertIsNone(rs[EID]["fields"]["motion_sensitivity"]["actual"])
        self.assertEqual(sensitivity.routes(networks(),([],[],[]),SOURCES,set(),{}),{})
        self.assertFalse(sensitivity.routes(networks(),REG,SOURCES,set(),{("z2m","presence"):"offline"})[EID]["online"])
        net=networks();net["other"]=net["z2m"]
        self.assertEqual(sensitivity.routes(net,REG,SOURCES,set(),{}),{})

    def test_explicit_apply_persist_and_no_restore(self):
        with tempfile.TemporaryDirectory() as td:
            supervisor=Mock();supervisor.read.return_value={"switches":"[]"}
            store=BindingStore(supervisor,Path(td)/"bindings.json")
            net=networks();fresh={("z2m","presence","sensitivity")}
            available={}
            app=SimpleNamespace(options=store,_scan_lock=threading.Lock(),_mutex=threading.RLock(),
                 config=project({"rooms":[]},store.read()),sensor_catalog=SOURCES,target_catalog={},_publish=Mock(return_value=True),
                 sensitivity_routes=lambda:sensitivity.routes(net,REG,SOURCES,fresh,available))
            def apply(value,key="sensitivity"):
                return apply_sensitivity(app,{"revision":revision(parse_rows(store.read())),"entity_id":EID,"property":key,"value":value})
            self.assertEqual(apply(10)["result"],"sent")
            app._publish.assert_called_once_with("z2m/presence/set",{"sensitivity":10},retain=False)
            saved=BindingStore(supervisor,store.path)
            rows=parse_rows(saved.read())
            self.assertEqual(rows[0]["sensitivity"]["sensitivity"]["value"],10)
            app._publish.reset_mock()
            project({"rooms":[]},saved.read())
            app._publish.assert_not_called()
            save_sensor(app,{"revision":revision(rows),"config":{"entity_id":EID,"enabled":False,"assignments":[]}})
            self.assertEqual(parse_rows(store.read())[0]["sensitivity"]["sensitivity"]["value"],10)
            with self.assertRaises(CatalogError):apply(101)
            with self.assertRaises(CatalogError):apply(1,"distance")
            available[("z2m","presence")]="offline"
            self.assertEqual(apply(25)["result"],"offline")
            self.assertEqual(parse_rows(store.read())[0]["sensitivity"]["sensitivity"]["value"],25)
            app._publish.assert_not_called()
            available.clear()
            self.assertEqual(apply(60)["result"],"same")
            app._publish.assert_not_called()
            self.assertEqual(apply("high","motion_sensitivity")["result"],"sent")
            app._publish.assert_called_once_with("z2m/presence/set",{"motion_sensitivity":"high"},retain=False)
            supervisor.write.assert_not_called()
