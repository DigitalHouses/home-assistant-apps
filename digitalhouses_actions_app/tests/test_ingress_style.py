"""Ingress visual contract: Network-style chrome, full-width Aqara layout."""
from pathlib import Path
from unittest import TestCase

WEB = Path(__file__).resolve().parents[1] / "rootfs/app/actions/web"

class IngressStyleTests(TestCase):
    def test_lights_smart_filter(self):
        import shutil, subprocess
        html=(WEB/"index.html").read_text()
        js=(WEB/"app.js").read_text()
        self.assertIn('id="lights-filter" hidden',html)
        self.assertIn('id="smart-lights-only" type="checkbox" checked',html)
        self.assertIn('targets=targets.filter(isSmartLight)',js)
        self.assertIn('lightsFilter.hidden=id!=="lights"',js)
        self.assertIn('lights:lightsDraft',js)
        if shutil.which("node"):
            source=js[js.index("function isSmartLight("):js.index("smartLightsOnly.onchange=")]
            subprocess.run(["node","-e",source+"""
const assert=require('node:assert/strict');
assert.equal(isSmartLight({brightness:true}),true);
assert.equal(isSmartLight({cct:true}),true);
assert.equal(isSmartLight({rgb:true}),true);
assert.equal(isSmartLight({brightness:false,cct:false,rgb:false}),false);
assert.equal(isSmartLight({missing:true}),false);
"""],check=True)

    def test_shared_header_workbench_and_theme_tokens(self):
        html=(WEB/"index.html").read_text()
        js=(WEB/"app.js").read_text()
        css=(WEB/"style.css").read_text()
        for item in ('id="app-header"','id="workbench-host"','id="scan"'):
            self.assertIn(item,html)
        for component in ("DHLibUI.mount(","DHLibUI.mountWorkbench(","DHLibUI.mountActionBar(","DHLibUI.mountBreadcrumbs(","DHLibUI.mountAppManagement("):
            self.assertIn(component,js)
        self.assertIn('layout:"workbench"',js)
        self.assertNotIn("onCheck:",js)
        self.assertIn("var(--dh-lib-ui-surface)",css)
        self.assertIn("var(--dh-lib-ui-text)",css)
        self.assertIn(".bindings{display:flex;gap:8px 16px;flex-wrap:wrap",css)

    def test_target_type_icons_and_existing_actions(self):
        js=(WEB/"app.js").read_text()
        for kind in ("switch","rgb","cct","dimmer","bulb"):
            self.assertIn('"'+kind+'"',js)
        self.assertIn('targetIcon(t,id)',js)
        self.assertIn('targetIcon(t,a.entity_id)',js)
        self.assertIn('api("scan",{})',js)
        self.assertIn('api("save",',js)
        self.assertIn('draft.disabled_actions',js)

    def test_import_preserves_raw_document_for_strict_server_validation(self):
        js=(WEB/"app.js").read_text()
        self.assertIn("const documentText=await file.text()",js)
        self.assertIn('JSON.parse(documentText)',js)
        self.assertIn("+documentText+",js)
        self.assertIn("body:raw?data:JSON.stringify(data)",js)

    def test_key_type_and_hold_controls_and_test_callback(self):
        js=(WEB/"app.js").read_text()
        picker=(WEB/"dh-lib-ui.js").read_text()
        self.assertIn('["control_relay","Физическая"],["decoupled","Логическая"]',js)
        self.assertIn('if(logicalPolicy(policy))',js)
        self.assertIn('["ON","ON"],["OFF","OFF"]',js)
        self.assertIn('api("test-light",{entity_id:id})',js)
        self.assertIn("renderAction:pickerTestAction",js)
        self.assertIn("if(action)line.append(action)",picker)
        self.assertIn("if(test)row.append(test)",js)

    def test_tree_selection_opens_device_and_shows_ha_name(self):
        js=(WEB/"app.js").read_text()
        self.assertIn('treeObjects.set(id,()=>open(d))',js)
        self.assertIn('DHLibUI.mountTree',js)
        self.assertIn('onSelect:selectTreeNode',js)
        self.assertIn('d.ha_name&&d.ha_name!==d.name',js)
        self.assertIn('deviceTitle(draft)',js)
        self.assertNotIn('button("⚙"',js)

    def test_window_guard_shows_friendly_name_and_entity_id(self):
        js=(WEB/"app.js").read_text()
        self.assertIn('sensor?.name&&sensor.name!==id?sensor.name+" · "+id:id',js)
        self.assertIn('label,"window-guard-name"+(sensor?" muted":" problem")',js)

    def test_climate_editor_uses_advertised_operations_and_temperature(self):
        js=(WEB/"app.js").read_text()
        picker=(WEB/"dh-lib-ui.js").read_text()
        self.assertIn('assignmentDomains=["light","switch","cover","climate","media_player"]',js)
        self.assertIn('function climateControls(a,t,row)',js)
        self.assertIn('t.hvac_modes||[]',js)
        self.assertIn('n.min=t.min_temp',js)
        self.assertIn('n.max=t.max_temp',js)
        self.assertIn('n.step=t.target_temp_step',js)

    def test_bound_targets_show_compact_name_with_full_entity_identity(self):
        import shutil
        import subprocess
        js=(WEB/"app.js").read_text()
        self.assertIn('label:t?.name||id,entity:id,tooltip:[id,description]',js)
        self.assertIn('assignmentNode(ap,t,delayLabel(',js)
        self.assertIn('state=t?(liveStates[id]??t.state):undefined',js)
        if shutil.which("node"):
            source=next(line for line in js.splitlines() if line.startswith("function targetLabel("))
            subprocess.run(["node","-e",source+"""
const assert=require('node:assert/strict');
for(const domain of ['light','switch','cover','climate','media_player','future_domain']){
    const id=domain+'.living_room';
    assert.equal(targetLabel(id,{name:'Зал'}),id+' - Зал');
    assert.equal(targetLabel(id,{name:id}),id);
    assert.equal(targetLabel(id,undefined),id);
}
"""],check=True)

    def test_media_picker_and_volume_editor(self):
        js=(WEB/"app.js").read_text()
        picker=(WEB/"dh-lib-ui.js").read_text()
        self.assertIn('function chooseMedia(a,action)',js)
        self.assertIn('api("browse-media",{entity_id:a.entity_id',js)
        self.assertIn('if(item.can_play)line.append(button("Выбрать"',js)
        self.assertIn('n.min=0;n.max=100;n.step=1;n.value=a.data.volume_pct',js)
        self.assertIn('assignmentDomains=["light","switch","cover","climate","media_player"]',js)

    def test_profile_modes_and_fixed_source_selection(self):
        js=(WEB/"app.js").read_text()
        self.assertIn('[["simple","ON/OFF"]]',js)
        self.assertIn('["fixed","Фиксированные"],["current","День/Ночь"]',js)
        self.assertIn('[["day","День"],["night","Ночь"],["custom","Свои"]]',js)
        self.assertIn('if(profileSelect(a,t,p,action))',js)
        self.assertIn('if(!(t.brightness||t.cct||t.rgb)&&!Object.keys(a.data).length)return',js)
        self.assertIn('if(a.operation==="volume"&&profileSelect(a,t,p,action,true))',js)

    def test_explicit_global_color_source_in_shared_editor(self):
        js=(WEB/"app.js").read_text()
        self.assertIn("if(!volume&&t.cct&&t.rgb)",js)
        self.assertIn('color.value=a.data.color_source||""',js)
        self.assertIn("color.required=true",js)
        self.assertIn('a.data.color_source=color.value',js)
        self.assertIn('main.querySelector(".params select:invalid")',js)

    def test_log_light_parameters_formatter(self):
        import shutil
        import subprocess
        js=(WEB/"app.js").read_text()
        self.assertIn("logLightParameters(t.parameters||{})",js)
        self.assertIn("logLightParameters(t.observed_parameters)",js)
        self.assertIn('t.dispatch_ms!=null',js)
        self.assertIn('t.confirmation_ms!=null',js)
        self.assertIn('"Подтверждение: "',js)
        self.assertIn('api("action-log/export")',js)
        self.assertIn('id="export-log"',(WEB/"index.html").read_text())
        self.assertIn('t.status==="accepted"',js)
        self.assertIn('t.status==="skipped"&&t.reason',js)
        if not shutil.which("node"):
            self.skipTest("node unavailable")
        source=js[js.index("function logLightParameters("):js.index("function renderLogRow(")]
        subprocess.run(["node","-e",source+"""
const assert=require('node:assert/strict');
assert.equal(logLightParameters({brightness_pct:40,rgb_color:[0,255,0],transition:2}),"Яркость 40% · RGB (0, 255, 0) · переход 2 с");
assert.equal(logLightParameters({brightness_pct:0,color_temp_kelvin:2700,transition:0}),"Яркость 0% · CCT 2700 K · переход 0 с");
assert.equal(logLightParameters({}),"");
"""],check=True)

    def test_minutes_seconds_duration_controls(self):
        import shutil
        import subprocess
        js=(WEB/"app.js").read_text()
        self.assertIn('durationControl("Авто-OFF после включения",draft.relay_timers?.[key],1',js)
        self.assertIn('durationControl("Авто-OFF после включения",a.off_delay_seconds,1',js)
        self.assertIn('durationControl("Авто-OFF после отсутствия",block.off_delay_seconds,0',js)
        self.assertIn('delayLabel(t.off_delay_seconds,',js)
        self.assertIn('formatDuration(b.off_delay_seconds)',js)
        self.assertIn('formatDuration(remaining)',js)
        self.assertIn('main.querySelector(".duration-control input:invalid")',js)
        self.assertIn('heading=el("div",undefined,"sensor-profile-heading")',js)
        self.assertIn('for(const block of Object.values(result.modes))block.off_delay_seconds=0',js)
        css=(WEB/"style.css").read_text()
        self.assertIn(".sensor-profile-heading{display:flex;align-items:center;justify-content:flex-start",css)
        if not shutil.which("node"):
            self.skipTest("Node unavailable")
        source=js[js.index("function formatDuration("):js.index("function modeControls(")]
        subprocess.run(["node","-e",source+"""
const assert=require('node:assert/strict');
for(const n of [0,1,59,60,61,90,1800,1830,86399,86400]){
  assert.equal(parseDuration(formatDuration(n),0),n);
}
assert.equal(formatDuration(0),'00:00');
assert.equal(formatDuration(1830),'30:30');
assert.equal(formatDuration(86400),'1440:00');
assert.equal(parseDuration('',1),undefined);
assert.equal(parseDuration('2:15',1),135);
assert.equal(parseDuration('00:00',0),0);
for(const [v,min] of [['00:00',1],['1:60',0],['1440:01',0],['-1:00',0],['1.5:00',0],['1e2:00',0],['1:5',0],['1',0],[' 1:00',0]]){
  assert.throws(()=>parseDuration(v,min));
}
function el(tag,text,cls){
  return {tag,textContent:text,className:cls,value:'',children:[],
    append(...c){this.children.push(...c)},setAttribute(){},setCustomValidity(v){this.error=v}};
}
function button(text,fn,cls){const b=el('button',text,cls);b.onclick=fn;return b}
function update(){}
let result=1830;
const control=durationControl('Авто-OFF',result,1,v=>result=v);
const field=control.children[0].children[0],clear=control.children[1],status=control.children[2];
assert.equal(field.value,'30:30');
field.value='2:15';field.oninput();assert.equal(result,135);
field.onblur();assert.equal(field.value,'02:15');
field.value='02:60';field.oninput();assert.equal(result,135);assert.ok(field.error);
field.value='00:05';field.oninput();assert.equal(result,5);assert.equal(field.error,'');
clear.onclick();assert.equal(result,undefined);assert.equal(field.value,'');assert.equal(field.placeholder,'00:00');assert.equal(status.textContent,'Отключён');
const sensor=durationControl('Авто-OFF',0,0,v=>result=v);
const sf=sensor.children[0].children[0];
assert.equal(sf.value,'00:00');assert.equal(sensor.children[2].textContent,'');
sf.value='00:00';sf.oninput();assert.equal(result,0);
const disabled=durationControl('Авто-OFF',undefined,0,v=>result=v);
assert.equal(disabled.children[0].children[0].value,'');
assert.equal(disabled.children[2].textContent,'Отключён');
"""],check=True)

    def test_schedule_editor_uses_existing_assignment_picker(self):
        js=(WEB/"app.js").read_text()
        html=(WEB/"index.html").read_text()
        self.assertIn('"schedules-nav"',js)
        self.assertIn('function renderScheduleEdit()',js)
        self.assertIn('["time","Время"],["sunrise","Рассвет"],["sunset","Закат"]',js)
        self.assertIn('n.min=-720;n.max=720;n.step=1',js)
        self.assertIn('for(const a of existing)assignedRow(action,a,main)',js)
        self.assertIn('api("save-schedule",{revision:draft.revision,config})',js)
        self.assertIn('api("delete-schedule",{revision:draft.revision,entity_id:draft.id})',js)
