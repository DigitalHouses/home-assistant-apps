"""Entity Picker: HA catalogue metadata and actual JS selection logic."""
import json
import hashlib
from pathlib import Path
import shutil
import subprocess
import unittest

from actions.ingress_catalog import target_catalog
from test_ingress import PROFILE, REGISTRIES, STATES
from copy import deepcopy

WEB = Path(__file__).resolve().parents[1] / "rootfs/app/actions/web"

class EntityPickerTests(unittest.TestCase):
    def test_registry_metadata_and_protected_input(self):
        devices, areas, entities = deepcopy(REGISTRIES)
        devices[1]["name"]="Hardware"
        devices[1]["name_by_user"]="My hardware"
        entities[2]["platform"]="mqtt"
        catalog=target_catalog((devices,areas,entities),STATES,PROFILE)
        rgb=catalog["light.rgb"]
        self.assertEqual(rgb["domain"],"light")
        self.assertEqual(rgb["area_id"],"living")
        self.assertEqual(rgb["integration"],"mqtt")
        self.assertEqual(rgb["device_name"],"My hardware")
        self.assertNotIn("switch.input_relay",catalog)

    def test_javascript_lossless_assignment_merge(self):
        if not shutil.which("node"):
            self.skipTest("Node unavailable")
        code = r"""
const assert=require("node:assert/strict");
require(process.argv[1]);
const p=globalThis.DHActionsAssignments;
const old=[{entity_id:"light.a",operation:"on",data:{rgb_color:[1,2,3],brightness_pct:60}},
           {entity_id:"light.missing",operation:"off",data:{}}];
const merged=p.mergeAssignments(old,["light.missing","light.a","switch.b"]);
assert.deepEqual(merged,[old[1],old[0],{entity_id:"switch.b",operation:"toggle",data:{}}]);

"""
        subprocess.run(["node","-e",code,str(WEB/"assignment_editor.js")],check=True)

    def test_ingress_uses_single_picker_and_serves_script(self):
        html=(WEB/"index.html").read_text()
        js=(WEB/"app.js").read_text()
        self.assertLess(html.index('src="assignment_editor.js"'),html.index('src="app.js"'))
        self.assertIn("DHLibUI.openEntityPicker",js)
        self.assertEqual(js.count("openAssignmentPicker({"),5)
        self.assertLess(html.index('src="dh-lib-ui.js"'),html.index('src="app.js"'))
        self.assertNotIn("entity_picker.js",html)
        self.assertIn("DHActionsAssignments.mergeAssignments",js)
        self.assertNotIn("showSwitch",js)
        self.assertNotIn("Поиск светильников / реле",js)

    def test_pinned_ui_assets(self):
        lock=json.loads((WEB.parents[3]/"dh-lib-ui.lock.json").read_text())
        self.assertEqual(lock["version"],"0.4.0")
        self.assertEqual(lock["commit"],"58851163e67c0fa917757d6934123c95aedf949d")
        for name, expected in lock["files"].items():
            self.assertEqual(hashlib.sha256((WEB/name).read_bytes()).hexdigest(),expected)
