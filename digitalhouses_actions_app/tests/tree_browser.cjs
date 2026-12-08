"use strict";
const assert=require("node:assert/strict"),http=require("node:http"),fs=require("node:fs"),path=require("node:path");
const puppeteer=require(process.env.DH_PUPPETEER||"puppeteer");
const web=path.resolve(__dirname,"../rootfs/app/actions/web");
const targets=[{entity_id:"light.rgb",name:"Lamp",state:"off",rgb:true,area:"Room",area_id:"room"},{entity_id:"switch.relay",name:"Relay",state:"off",area:"Room",area_id:"room"}];
targets.push({entity_id:"light.cct",name:"Temperature lamp",state:"on",brightness:true,cct:true,min_kelvin:2200,max_kelvin:6500,area:"Room",area_id:"room"});
const actions=["hold_left","5_click_left","double_left","single_left","tripple_left","quadruple_left","6_click_left","single_right"];
const assignment={entity_id:"light.rgb",operation:"toggle",data:{}};
const devices=[{id:"switch.panel",name:"Panel",ha_name:"Room Panel",room:"Room",area_id:"room",model:"Test",network:"z2m",status:"same",enabled:true,actions,bindings:{double_left:[assignment],single_left:[assignment,{entity_id:"switch.relay",operation:"toggle",data:{}}]},disabled_actions:[],power_meter:true,power_w:12.5,key_observations:{left:{mode:"decoupled",relay:"ON"}},relay_remaining:{left:135}}];
devices.push({id:"switch.spare",name:"Spare",room:"Room",area_id:"room",model:"Test",network:"z2m",status:"same",enabled:false,actions:["single"],bindings:{},disabled_actions:[],key_modes:{}});
const sensors=[{entity_id:"binary_sensor.motion",name:"Motion",state:"on",device_class:"motion",area:"Room",area_id:"room",config:{enabled:true,assignments:[{...assignment,modes:{day:{enabled:true,data:{},off_delay_seconds:20},night:{enabled:false,data:{}}}}]}}];
sensors.push({entity_id:"binary_sensor.spare",name:"Spare sensor",state:"off",device_class:"motion",area:"Room",area_id:"room",config:{enabled:false,assignments:[]}});
const schedules=[{entity_id:"schedule.test",name:"Morning",enabled:true,trigger:{kind:"time",time:"08:00"},assignments:[assignment]}];
sensors[0].sensitivity=[{property:"sensitivity",type:"numeric",min:1,max:100,step:1,unit:"%",actual:60,target:10,online:true}];
let lightingFallback=false,cctStep=50;
let lightReadings={"light.cct":{actual:{brightness:50,cct:3600},desired:{brightness:30,cct:3500}}};
let live={},logs=[],posts=[],lighting={"light.cct":{day_night:true,adaptive:true,color_source:"cct"}};
const server=http.createServer((req,res)=>{
  const pathname=new URL(req.url,"http://localhost").pathname;
  if(pathname.startsWith("/api/")){
    res.setHeader("Content-Type","application/json");
    if(req.method==="POST"){
      posts.push(pathname);let body="";req.on("data",chunk=>body+=chunk);req.on("end",()=>{
        const payload=JSON.parse(body);
        if(pathname==="/api/save"){const d=devices.find(d=>d.id===payload.id);if(d){d.enabled=payload.enabled;d.bindings=payload.bindings;d.disabled_actions=payload.disabled_actions}}
        if(pathname==="/api/save-lights")lighting=payload.lights;
        if(pathname==="/api/apply-sensitivity"){sensors[0].sensitivity[0].target=payload.value;return res.end(JSON.stringify({saved:true,sent:true,result:"sent"}))}
        if(pathname==="/api/save-sensor"){const sensor=sensors.find(s=>s.entity_id===payload.config.entity_id);if(sensor)sensor.config=payload.config}
        if(pathname==="/api/save-schedule"){const i=schedules.findIndex(s=>s.entity_id===payload.config.entity_id);if(i>=0)schedules[i]=payload.config}

        if(pathname==="/api/parameters"){cctStep=payload.adaptive_cct_step_k;return res.end(JSON.stringify({adaptive_cct_step_k:cctStep}))}
        res.end("{}");
      });return;
    }
    if(pathname==="/api/state")return res.end(JSON.stringify({version:"0.4.18",adaptive_cct_step_k:cctStep,targets,devices,sensors,schedules,lights:lighting,light_readings:lightReadings,lighting_fallback:lightingFallback,lights_revision:"lights-test",home_profiles:{day:{brightness:100,color_temp_kelvin:4300},night:{brightness:30,color_temp_kelvin:2700}},home_mode:"night",home_schedule:{auto_switch:true,night_start:"23:00",night_end:"07:00",timezone:"Asia/Almaty"},solar_factor:.5,solar_elevation:-24.5,solar:{phase:.5,target:3500,timezone:"Asia/Almaty",events:{next_rising:"06:00",next_noon:"12:00",next_setting:"18:00"},estimated:[],points:[[0,2700],[.25,2700],[.375,3500],[.5,4300],[.75,2700],[1,2700]],now:.375,time:"09:00",anchors:{next_rising:.25,next_noon:.5,next_setting:.75},ticks:[{x:0,label:"00:00"},{x:.5,label:"12:00"},{x:1,label:"24:00"}]},scan:{state:"idle"},revision:"test",schedule_timezone:"Asia/Almaty",ha_timezone:"Asia/Almaty",schedule_next:{"schedule.test":"2026-12-01T03:00:00Z"},sensor_runtime_ready:true,sensor_deadlines:{"light.rgb":Date.now()/1000+90},sensor_deadline_sources:{"light.rgb":"binary_sensor.motion"}}));
    if(pathname==="/api/bindings")return res.end(JSON.stringify({schema:1,rows:[]}));
    if(pathname==="/api/action-log")return res.end(JSON.stringify({rows:logs,states:live,cursor:logs.length,generation:"test",limit:500,timezone:"Asia/Almaty"}));
    res.writeHead(404);return res.end("{}");
  }
  const file=path.join(web,pathname==="/"?"/index.html":pathname);
  if(!file.startsWith(web+"/")||!fs.existsSync(file)){res.writeHead(404);return res.end()}
  res.setHeader("Content-Type",pathname.endsWith(".css")?"text/css":pathname.endsWith(".js")?"text/javascript":"text/html");
  res.end(fs.readFileSync(file));
});
(async()=>{
  await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
  const browser=await puppeteer.launch({headless:true,executablePath:process.env.DH_CHROME,args:["--no-sandbox","--disable-dev-shm-usage","--no-proxy-server","--host-resolver-rules=MAP actions.test 127.0.0.1"]});
  try{
    const page=await browser.newPage(),errors=[];page.on("pageerror",e=>errors.push(e.message));
    await page.goto("http://127.0.0.1:"+server.address().port);
    await page.waitForSelector(".dh-lib-ui-tree-row");
    // Native Clipboard is unavailable on ordinary HTTP (not localhost).
    const httpPage=await browser.newPage();
    try{
      await httpPage.goto("http://actions.test:"+server.address().port);
      await httpPage.waitForSelector(".dh-lib-ui-tree-row");
      assert.equal(await httpPage.evaluate(()=>isSecureContext),false);
      await httpPage.evaluate(async()=>{await showJSON()});
      const expected=await httpPage.$eval("#json-text",x=>x.value);
      await httpPage.click("#json-copy");
      assert.equal(await httpPage.$eval("#json-status",x=>x.textContent),"Скопировано");
      await httpPage.evaluate(()=>{
        const area=document.createElement("textarea");area.id="paste-check";
        document.querySelector("#json-dialog").append(area);area.focus();
      });
      await httpPage.keyboard.down("Control");await httpPage.keyboard.press("v");await httpPage.keyboard.up("Control");
      assert.equal(await httpPage.$eval("#paste-check",x=>x.value),expected);
      await httpPage.evaluate(()=>{document.execCommand=()=>false});
      await httpPage.click("#json-copy");
      assert.equal(await httpPage.$eval("#json-status",x=>x.textContent),"Нажмите Ctrl+C / Cmd+C");
      assert.equal(await httpPage.$eval("#json-text",x=>x.selectionEnd-x.selectionStart),expected.length);
    }finally{await httpPage.close()}
    const row=".dh-lib-ui-tree-row";
    assert.equal(await page.evaluate(()=>{
      const bulbs=[{}, {rgb:true}, {cct:true}, {brightness:true}, {group:true}].map(t=>targetIcon(t,"light.test"));
      return bulbs.every(b=>b.classList.contains("standard-bulb")&&b.querySelector("svg").innerHTML===bulbs[0].querySelector("svg").innerHTML)&&!targetIcon({},"switch.test").classList.contains("standard-bulb");
    }),true);

    assert.deepEqual(await page.evaluate(()=>["hold","click_5","2_click","single","triple","quadruple","10_click"].sort((a,b)=>compareActions(a,b,{}))),["single","2_click","triple","quadruple","click_5","10_click","hold"]);
    const labels=()=>page.$$eval(row,xs=>xs.map(x=>x.querySelector(".dh-lib-ui-tree-label").textContent));
    const tableCells=label=>page.$$eval(".dh-lib-ui-tree-grid-row",(xs,label)=>xs.filter(x=>x.querySelector(".dh-lib-ui-tree-label")?.textContent===label).map(x=>[...x.querySelectorAll(".dh-lib-ui-tree-grid-cell")].map(c=>c.textContent)),label);
    const clickLabel=async(label,disclosure=false)=>page.evaluate((label,disclosure)=>{
      const r=[...document.querySelectorAll(".dh-lib-ui-tree-row")].find(x=>x.querySelector(".dh-lib-ui-tree-label").textContent===label);
      if(!r)throw Error("missing row "+label);
      (disclosure?r.querySelector(".dh-lib-ui-tree-toggle"):r).click();
    },label,disclosure);
    assert.deepEqual((await labels()).filter(x=>actions.includes(x)),["single_left","double_left"]);
    assert.equal((await labels())[0],"Room");
    assert.equal(await page.$eval(row,x=>x.getAttribute("aria-level")),"1");
    assert.equal(await page.$$eval(row,x=>x[1].getAttribute("aria-level")),"2");
    assert.equal(await page.evaluate(()=>{
      const make=(id,label)=>({id,label});
      const grouped=groupByRoom("keys",[{id:"a",room:"r1",name:"Same"},{id:"b",room:"r2",name:"Same"},{id:"c",room:null,name:"No"}],x=>haRoom(x.room,x.name),x=>make(x.id,x.id));
      return grouped.length===3&&grouped[0].id!==grouped[1].id&&grouped[2].children[0].id==="c";
    }),true);
    assert.equal(await page.evaluate(()=>{
      const original=model.targets;model.targets=[{entity_id:"light.a",area_id:"a",area:"A"},{entity_id:"light.b",area_id:"b",area:"B"},{entity_id:"light.c"}];
      try{
        const room=(...ids)=>scheduleRoom({assignments:ids.map(entity_id=>({entity_id}))});
        return room("light.a").id==="a"&&room("light.a","light.b").kind==="common"&&room("light.a","light.c").kind==="common"&&room("light.c").kind==="none"&&room("light.unknown").kind==="none"&&room().kind==="none";
      }finally{model.targets=original}
    }),true);

    assert.equal((await labels()).filter(x=>x==="Lamp").length,2);
    assert.equal(await page.$eval(row,x=>Math.round(x.getBoundingClientRect().height)),22);
    assert.equal(await page.$eval(".dh-lib-ui-explorer-title",x=>x.textContent),"Клавиши");
    assert.deepEqual(await tableCells("Room Panel"),[["Доступно","","","12.5 W","",""]]);
    assert.deepEqual(await tableCells("Клавиша Левая"),[["","ON","Логическая","","02:15",""]]);
    await page.evaluate(()=>activeTree.setColumnWidth("power",91));
    assert.equal(await page.evaluate(()=>activeTree.getState().columnWidths.power),91);
    // Existing objects only: creating a binding opens a draft; no tree node/write until Save.
    await page.evaluate(()=>pickerLocale.setLanguage("en"));
    const context=async label=>page.evaluate(label=>{
      const r=[...document.querySelectorAll(".dh-lib-ui-tree-row")].find(x=>x.querySelector(".dh-lib-ui-tree-label").textContent===label);
      if(!r)throw Error("missing context row "+label);
      const rect=r.getBoundingClientRect();r.dispatchEvent(new MouseEvent("contextmenu",{bubbles:true,cancelable:true,clientX:rect.x+15,clientY:rect.y+10}));
    },label);
    const menuClick=async label=>page.evaluate(label=>{
      const b=[...document.querySelectorAll('[role="menuitem"]')].find(x=>x.textContent.trim()===label);
      if(!b)throw Error("missing menu item "+label);b.click();
    },label);
    assert.equal((await labels()).includes("Spare"),false);
    await page.click('.dh-lib-ui-explorer-tools button[aria-label="Add device"]');
    await menuClick("Add device");await menuClick("Room");await menuClick("Spare");
    assert.equal(await page.evaluate(()=>editing.id),"switch.spare");
    assert.equal((await labels()).includes("Spare"),false);
    await page.evaluate(()=>goBack());
    await context("Room Panel");await menuClick("Add assignment");await menuClick("hold_left");
    assert.equal(await page.evaluate(()=>editing.id),"switch.panel");
    assert.equal(await page.$eval(".action-editor",x=>x.dataset.action),"hold_left");
    assert.equal(await page.$$eval(".action-editor",xs=>xs.length),1);
    assert.equal((await labels()).includes("hold_left"),false);
    assert.deepEqual(posts,[]);
    await page.evaluate(()=>{goBack();pickerLocale.setLanguage("ru")});
    await page.evaluate(()=>{window.oldRows=[...document.querySelectorAll(".dh-lib-ui-tree-row")];oldRows[1].focus()});
    await clickLabel("Room Panel",true);
    assert.equal(await page.$$eval(row,x=>x[1].getAttribute("aria-expanded")),"false");
    await page.evaluate(()=>load());
    assert.equal(await page.$$eval(row,x=>x[1].getAttribute("aria-expanded")),"false");
    assert.equal(await page.evaluate(()=>oldRows[1]===document.querySelectorAll(".dh-lib-ui-tree-row")[1]),true);
    assert.equal(await page.evaluate(()=>document.activeElement===oldRows[1]),true);
    await clickLabel("Room Panel",true);
    await clickLabel("Room",true);
    assert.deepEqual(await labels(),["Room"]);
    await page.click("#sensors-nav");await page.click("#devices-nav");
    assert.deepEqual(await labels(),["Room"]);
    await page.reload();await page.waitForSelector(row);
    assert.deepEqual(await labels(),["Room"]);
    await clickLabel("Room",true);
    assert.ok((await labels()).includes("single_left"));
    live={"light.rgb":"on"};logs=[{id:1,at:new Date().toISOString(),action:"double_left",device:"Panel",network:"z2m",targets:{}}];
    await page.evaluate(()=>pollLog());
    assert.equal(await page.$eval('[data-highlight="true"] .dh-lib-ui-tree-label',x=>x.textContent),"double_left");
    assert.equal(await page.$$eval(".actions-tree .target-icon.is-on",x=>x.length),2);
    await page.evaluate(()=>{recent.clear();applyLiveState()});assert.equal(await page.$$eval('[data-highlight="true"]',x=>x.length),0);
    await clickLabel("Room Panel");assert.equal(await page.$$eval(".action-editor",xs=>xs.length),0);
    await clickLabel("Клавиша Левая");assert.equal(await page.$$eval(".action-editor",xs=>xs.length),0);
    await clickLabel("single_left");await page.waitForSelector(".action-editor");
    assert.ok(await page.$(".dh-lib-ui-explorer-content .dh-lib-ui-tree"));
    assert.ok(await page.$(".dh-lib-ui-editor-content .action-editor"));
    assert.equal(await page.$$eval(".action-editor",xs=>xs.length),1);
    assert.equal(await page.$eval(".action-editor",x=>x.dataset.action),"single_left");
    assert.equal(await page.$$eval(".action-editor .assigned",xs=>xs.length),2);
    await clickLabel("Relay");
    assert.equal(await page.$$eval(".action-editor .assigned",xs=>xs.length),1);
    assert.match(await page.$eval(".action-editor .assigned",x=>x.textContent),/switch.relay/);
    await page.$eval(".action-editor .assigned select",x=>{x.value="off";x.dispatchEvent(new Event("change"))});
    assert.equal(await page.$$eval(".action-editor .assigned",xs=>xs.length),1);
    assert.equal(await page.evaluate(()=>keyEditorView.entity),"switch.relay");
    assert.equal(await page.evaluate(()=>draft.bindings.single_left[0].operation),"toggle");
    await page.evaluate(()=>{window.confirm=()=>true});
    await page.evaluate(()=>[...document.querySelectorAll(".dh-lib-ui-breadcrumb-link")].find(b=>b.textContent==="single_left").click());
    assert.equal(await page.evaluate(()=>draft.bindings.single_left[1].operation),"toggle");
    assert.equal(await page.$$eval(".action-editor .assigned",xs=>xs.length),2);
    assert.equal(await page.$$eval(".dh-lib-ui-action-bar button",xs=>xs.length),2);
    assert.match(await page.$eval(".dh-lib-ui-editor-context",x=>x.textContent),/Panel/);
    const separator=".dh-lib-ui-split-separator";
    const width=Number(await page.$eval(separator,x=>x.getAttribute("aria-valuenow")));
    await page.focus(separator);await page.keyboard.press("ArrowRight");
    assert.equal(Number(await page.$eval(separator,x=>x.getAttribute("aria-valuenow"))),width+10);
    await page.evaluate(()=>{dirty=true;window.confirm=()=>false});
    await clickLabel("double_left");
    assert.equal(await page.$eval('[aria-selected="true"] .dh-lib-ui-tree-label',x=>x.textContent),"single_left");
    assert.equal(await page.evaluate(()=>dirty),true);
    await page.evaluate(()=>{dirty=false;window.confirm=()=>true});

    assert.deepEqual(await page.evaluate(()=>orderedActions(draft)),["single_left","double_left","tripple_left","quadruple_left","5_click_left","6_click_left","hold_left","single_right"]);
    assert.equal(await page.$$eval("details.action",xs=>xs.length),0);
    await page.evaluate(()=>{dirty=true;window.confirm=()=>false});
    await page.click("#sensors-nav");assert.equal(await page.evaluate(()=>section),"keys");
    await page.evaluate(()=>{window.confirm=()=>true});await page.click("#sensors-nav");await page.waitForSelector(row);
    assert.deepEqual(await labels(),["Room","Motion","Lamp"]);
    await page.evaluate(()=>pickerLocale.setLanguage("en"));
    assert.match(await page.$eval("#summary",x=>x.textContent),/Sensors/);
    assert.deepEqual(await tableCells("Motion"),[["Enabled","on","07:00–23:00","23:00–07:00","","60% / 10%"]]);
    const sensorCells=(await tableCells("Lamp"))[0];
    assert.deepEqual(sensorCells.slice(0,4),["","on","✓","—"]);
    assert.match(sensorCells[4],/^01:[0-5][0-9]$/);
    await page.evaluate(()=>activeTree.setColumnWidth("day",112));
    assert.equal((await labels()).includes("Spare sensor"),false);
    await page.click('.dh-lib-ui-explorer-tools button[aria-label="Add sensor"]');
    await menuClick("Add sensor");await menuClick("Room");await menuClick("Spare sensor");
    assert.equal(await page.evaluate(()=>editing.entity_id),"binary_sensor.spare");
    assert.equal((await labels()).includes("Spare sensor"),false);
    await page.evaluate(()=>goBack());
    await clickLabel("Motion");assert.equal(await page.evaluate(()=>editing.sensor),true);
    await clickLabel("Lamp");
    assert.equal(await page.evaluate(()=>sensorEditorTarget),"light.rgb");
    assert.equal(await page.$$eval("#main .assigned",xs=>xs.length),1);
    assert.match(await page.$eval("#main .target-links",x=>x.textContent),/Room Panel · double_left/);
    assert.match(await page.$eval("#main .target-links",x=>x.textContent),/Motion/);
    assert.match(await page.$eval("#main .target-links",x=>x.textContent),/Morning/);
    await page.click("#schedules-nav");await page.waitForSelector(row);assert.deepEqual(await labels(),["Room","Morning","Lamp"]);
    assert.deepEqual(await tableCells("Morning"),[["Enabled","08:00","01/12 08:00","",""]]);
    assert.deepEqual(await tableCells("Lamp"),[["","toggle","","","on"]]);
    await page.click('.dh-lib-ui-explorer-tools button[aria-label="New schedule"]');
    assert.equal(await page.evaluate(()=>editing.isNew),true);
    assert.deepEqual(await labels(),["Room","Morning","Lamp"]);await page.evaluate(()=>goBack());
    await page.evaluate(()=>pickerTheme.setMode("light"));
    assert.equal(await page.$eval(".actions-tree",x=>getComputedStyle(x).backgroundColor),"rgb(255, 255, 255)");
    await page.evaluate(()=>pickerTheme.setMode("dark"));
    assert.equal(await page.$eval(".actions-tree",x=>getComputedStyle(x).backgroundColor),"rgb(32, 43, 57)");
    await page.evaluate(()=>pickerTheme.setMode("auto"));await page.emulateMediaFeatures([{name:"prefers-color-scheme",value:"light"}]);
    await page.setViewport({width:375,height:740});
    assert.equal(await page.$eval(".actions-tree",x=>x.scrollWidth<=x.clientWidth),true);
    await clickLabel("Morning");assert.equal(await page.evaluate(()=>editing.schedule),true);
    await page.click("#devices-nav");await page.waitForSelector(row);
    assert.equal(await page.$eval('[aria-selected="true"] .dh-lib-ui-tree-label',x=>x.textContent),"single_left");
    assert.equal(await page.evaluate(()=>activeTree.getState().columnWidths.power),91);
    assert.equal(await page.evaluate(()=>JSON.stringify(model.devices[0].bindings)),JSON.stringify(devices[0].bindings));
    await page.setViewport({width:1200,height:800});
    await page.click("#parameters-nav");
    assert.ok(await page.$(".dh-lib-ui-app-management"));
    assert.equal(await page.$$eval(".dh-lib-ui-app-management-actions button",xs=>xs.length),1);
    assert.equal(await page.$(".dh-lib-ui-explorer"),null);
    await page.click("#devices-nav");
    assert.equal(Number(await page.$eval(".dh-lib-ui-split-separator",x=>x.getAttribute("aria-valuenow"))),width+10);
    await page.reload();await page.waitForSelector(row);
    assert.equal(await page.$eval('[aria-selected="true"] .dh-lib-ui-tree-label',x=>x.textContent),"single_left");
    assert.equal(Number(await page.$eval(".dh-lib-ui-split-separator",x=>x.getAttribute("aria-valuenow"))),width+10);
    assert.deepEqual(posts,[]);
    // A saved configuration appears only after the mock server accepts Save.
    await page.evaluate(()=>pickerLocale.setLanguage("en"));
    await page.click('.dh-lib-ui-explorer-tools button[aria-label="Add device"]');
    await menuClick("Add device");await menuClick("Room");await menuClick("Spare");
    await page.evaluate(()=>{draft.enabled=true;draft.bindings.single=[{entity_id:"light.rgb",operation:"toggle",data:{}}];update()});
    assert.equal((await labels()).includes("Spare"),false);
    await page.evaluate(()=>save());
    assert.deepEqual(posts,["/api/save"]);
    assert.equal((await labels()).includes("Spare"),true);
    assert.equal(await page.evaluate(()=>editing.id),"switch.spare");
    assert.equal(await page.$eval('[aria-selected="true"] .dh-lib-ui-tree-label',x=>x.textContent),"Spare");
    await clickLabel("Relay");
    await page.$eval(".action-editor .assigned select",x=>{x.value="off";x.dispatchEvent(new Event("change"))});
    await page.evaluate(()=>save());
    assert.deepEqual(posts,["/api/save","/api/save"]);
    assert.equal(devices[0].bindings.single_left[1].operation,"off");
    assert.equal(await page.evaluate(()=>keyEditorView.entity),"switch.relay");
    assert.equal(await page.$eval('[aria-selected="true"] .dh-lib-ui-tree-label',x=>x.textContent),"Relay");
    assert.equal(await page.evaluate(()=>dirty),false);
    assert.deepEqual(devices[0].bindings.double_left,[assignment]);
    assert.deepEqual(devices[0].bindings.single_left[0],assignment);
    await page.click('.dh-lib-ui-explorer-tools button[aria-label="Collapse all"]');
    assert.equal((await labels()).includes("single_left"),false);
    await page.click("#lights-nav");await page.waitForSelector(row);
    assert.equal((await labels()).filter(x=>x==="Temperature lamp").length,2);
    assert.equal((await labels()).includes("Lamp"),false);
    assert.equal((await labels()).filter(x=>x==="Room").length,2);
    assert.ok(await page.$(".dh-lib-ui-tree-grid-header"));
    const cells=()=>page.$$eval(".dh-lib-ui-tree-grid-row",xs=>xs.filter(x=>x.querySelector(".dh-lib-ui-tree-label")?.textContent==="Temperature lamp").map(x=>[...x.querySelectorAll(".dh-lib-ui-tree-grid-cell")].map(c=>c.textContent)));
    assert.deepEqual(await cells(),[["on","50%","30%"],["on","3600 K","3500 K"]]);
    const policyCells=label=>page.$$eval(".dh-lib-ui-tree-grid-row",(xs,label)=>xs.filter(x=>x.querySelector(".dh-lib-ui-tree-label")?.textContent===label).map(x=>[...x.querySelectorAll(".dh-lib-ui-tree-grid-cell")].map(c=>c.textContent)),label);
    assert.deepEqual(await policyCells("Day / Night"),[["Night","","30%"],["Night","","2700 K"],["Night","",""]]);
    assert.deepEqual(await policyCells("Sun"),[["50%","","3500 K"]]);
    const hierarchyIcons=await page.$$eval(".lighting-table .dh-lib-ui-tree-grid-row",rows=>rows.map(r=>({label:r.querySelector(".dh-lib-ui-tree-label").textContent,icon:r.querySelector(".dh-lib-ui-tree-icon")})).map(({label,icon})=>({label,hidden:icon.hidden,kind:icon.querySelector("[data-lighting-icon]")?.dataset.lightingIcon||null,bulb:!!icon.querySelector(".standard-bulb")})));
    for(const row of hierarchyIcons){
      if(["Day / Night","Sun","Fixed"].includes(row.label))assert.equal(row.hidden,true,row.label);
      if(["Brightness","Temperature","Color"].includes(row.label))assert.ok(row.kind?.startsWith("lighting-")&&!row.hidden,row.label);
      if(row.label==="Room")assert.equal(row.kind,"lighting-room");
      if(row.label==="Temperature lamp")assert.equal(row.bulb,true);
    }

    assert.deepEqual(await policyCells("Room"),[["1/1 ON","",""],["1/1 ON","",""]]);
    const changed=()=>page.$$eval(".lighting-table .dh-lib-ui-tree-status[data-tone=changed]",xs=>xs.map(x=>x.closest(".dh-lib-ui-tree-grid-row").querySelectorAll(".dh-lib-ui-tree-grid-cell")[1].textContent));
    assert.deepEqual(await changed(),["50%"]);
    lightingFallback=true;
    await page.evaluate(()=>load());
    assert.match(await page.$eval("#summary",x=>x.textContent),/cached snapshot/);
    assert.deepEqual(await cells(),[["on","50%","30%"],["on","3600 K","3500 K"]]);
    assert.deepEqual(await policyCells("Sun"),[["50%","","3500 K"]]);
    lightingFallback=false;await page.evaluate(()=>load());
    assert.doesNotMatch(await page.$eval("#summary",x=>x.textContent),/cached snapshot/);
    await page.evaluate(()=>activeTree.setColumnWidth("actual",111));
    await page.evaluate(()=>activeTree.setSort({id:"actual",direction:"asc"}));
    const gridState=await page.evaluate(()=>activeTree.getState());
    lightReadings["light.cct"].actual.cct=3450;
    await page.evaluate(()=>load());
    assert.deepEqual(await cells(),[["on","50%","30%"],["on","3450 K","3500 K"]]);
    assert.deepEqual(await page.evaluate(()=>activeTree.getState().columnWidths),gridState.columnWidths);
    live["light.cct"]="off";await page.evaluate(()=>pollLog());
    assert.deepEqual(await cells(),[["off","","30%"],["off","","3500 K"]]);
    assert.deepEqual(await changed(),[]);
    assert.deepEqual(await policyCells("Room"),[["0/1 ON","",""],["0/1 ON","",""]]);
    live["light.cct"]="on";await page.evaluate(()=>pollLog());
    assert.deepEqual(await changed(),["50%"]);
    await page.click("#devices-nav");await page.click("#lights-nav");
    assert.equal(await page.evaluate(()=>activeTree.getState().columnWidths.actual),111);
    assert.deepEqual(await page.evaluate(()=>activeTree.getState().sort),{id:"actual",direction:"asc"});
    await page.reload();await page.waitForSelector(".dh-lib-ui-tree-grid-header");
    assert.equal(await page.evaluate(()=>activeTree.getState().columnWidths.actual),111);
    await clickLabel("Sun");
    assert.match(await page.$eval("#main",x=>x.textContent),/3500 K/);
    assert.match(await page.$eval("#main .solar-metrics",x=>x.textContent),/Solar phase50%/);
    assert.ok(await page.$("#main .solar-chart .solar-line"));
    assert.ok(await page.$("#main .solar-chart .solar-marker"));
    assert.match(await page.$eval("#main .solar-events",x=>x.textContent),/06:00.*12:00.*18:00/);
    assert.equal(await page.evaluate(()=>editorActions),null);
    assert.doesNotMatch(await page.$eval("#main",x=>x.textContent),/24.5°/);
    assert.equal(await page.$("#main input"),null);
    assert.equal(await page.$("#main .dh-lib-ui-tree"),null);
    await page.click('.dh-lib-ui-explorer-tools button[aria-label="Add lights"]');
    await menuClick("Color");await menuClick("Fixed");
    const picker=".dh-lib-ui-entity-picker";
    await page.waitForSelector(picker);
    await page.click(picker+' [data-dh-lib-ui-entity="light.rgb"]');
    await page.click(picker+" .dh-lib-ui-primary");
    assert.equal((await labels()).includes("Lamp"),false);
    assert.deepEqual(posts,["/api/save","/api/save"]);
    await page.$eval('#main input[type="color"]',input=>{input.value="#123456";input.dispatchEvent(new Event("input"))});
    assert.deepEqual(await page.evaluate(()=>lightsDraft["light.rgb"]),{rgb:{mode:"fixed",value:[18,52,86]}});
    await page.evaluate(()=>save());
    assert.deepEqual(posts,["/api/save","/api/save","/api/save-lights"]);
    assert.deepEqual(lighting["light.rgb"],{rgb:{mode:"fixed",value:[18,52,86]}});
    assert.equal((await labels()).includes("Lamp"),true);
    assert.equal(await page.$eval('[aria-selected="true"] .dh-lib-ui-tree-label',x=>x.textContent),"Lamp");
    assert.equal(await page.$eval('#main input[type="color"]',x=>x.value),"#123456");
    await clickLabel("Lamp");assert.equal(await page.$eval('#main input[type="color"]',x=>x.value),"#123456");
    await page.evaluate(()=>pickerLocale.setLanguage("ru"));
    assert.match(await page.$eval(".dh-lib-ui-tree",x=>x.textContent),/Температура/);
    await page.setViewport({width:375,height:740});
    assert.equal(await page.$eval(".actions-tree",x=>x.scrollWidth<=x.clientWidth),true);
    await page.click("#parameters-nav");
    const step='input[aria-label="Минимальный шаг температуры, K"]';
    await page.waitForSelector(step);
    assert.equal(await page.$eval(step,x=>x.value),"50");
    await page.$eval(step,x=>{x.value="100";x.dispatchEvent(new Event("input"))});
    await page.$eval(step,x=>x.parentElement.querySelector("button").click());
    await page.waitForFunction(()=>model.adaptive_cct_step_k===100&&!parametersBusy);
    assert.equal(cctStep,100);
    await page.setViewport({width:1200,height:800});
    await page.evaluate(()=>pickerLocale.setLanguage("en"));
    await page.click("#sensors-nav");await clickLabel("Lamp");
    await page.evaluate(()=>{draft.bindings.presence[0].modes.night.enabled=true;update()});
    await page.evaluate(()=>save());
    assert.equal(await page.evaluate(()=>sensorEditorTarget),"light.rgb");
    assert.equal(await page.$eval('[aria-selected="true"] .dh-lib-ui-tree-label',x=>x.textContent),"Lamp");
    assert.equal(await page.evaluate(()=>dirty),false);
    assert.equal(sensors[0].config.assignments[0].modes.night.enabled,true);
    assert.deepEqual((await tableCells("Lamp"))[0].slice(0,4),["","on","✓","✓"]);
    await page.click("#schedules-nav");await clickLabel("Morning");
    await page.evaluate(()=>{draft.name="Morning updated";update()});
    await page.evaluate(()=>save());
    assert.equal(await page.$eval('[aria-selected="true"] .dh-lib-ui-tree-label',x=>x.textContent),"Morning updated");
    assert.equal(await page.evaluate(()=>editing.schedule&&draft.name==="Morning updated"&&!dirty),true);
    await page.click("#sensors-nav");await clickLabel("Motion");
    assert.ok(await page.$(".sensor-sensitivity .standard-motion"));
    assert.equal(await page.$eval(".sensor-sensitivity .sensitivity-actual",x=>x.textContent),"60%");
    assert.equal(await page.$eval(".sensor-sensitivity .sensitivity-target",x=>x.textContent),"10%");
    await page.$eval(".sensitivity-value",x=>{x.value="25";x.dispatchEvent(new Event("input"))});
    await page.$eval(".sensitivity-controls button",x=>x.click());
    await page.waitForFunction(()=>!busy&&document.querySelector(".sensitivity-target").textContent==="25%");
    assert.equal(sensors[0].sensitivity[0].actual,60);
    assert.equal(sensors[0].sensitivity[0].target,25);
    assert.equal(posts.at(-1),"/api/apply-sensitivity");
    // Check actual Editor Area geometry, not only CSS declarations.
    await page.setViewport({width:1800,height:1000});
    await page.evaluate(()=>{
      const a=draft.bindings.presence[0];
      a.modes.day.data={profile:"day"};a.modes.night.data={};a.modes.night.enabled=true;
      a.modes.day.off_delay_seconds=0;a.modes.night.off_delay_seconds=0;renderSensorEdit();
    });
    const geometry=()=>page.$$eval(".sensor-profile",panels=>panels.map(p=>{
      const rect=e=>{const {x,y,width,height}=e.getBoundingClientRect();return {x,y,width,height}};
      return {panel:rect(p),select:rect(p.querySelector("select")),timer:rect(p.querySelector(".duration-control input")),clear:rect(p.querySelector(".duration-clear")),overflow:p.scrollWidth>p.clientWidth};
    }));
    const equal=(x,y)=>assert.ok(Math.abs(x-y)<1.1,JSON.stringify({x,y}));
    const aligned=async()=>{const [d,n]=await geometry();assert.ok(n.panel.x>d.panel.x,JSON.stringify([d,n]));equal(d.panel.width,n.panel.width);equal(d.panel.height,n.panel.height);equal(d.panel.y,n.panel.y);equal(d.select.y,n.select.y);equal(d.timer.y,n.timer.y);equal(d.timer.y,d.clear.y);equal(n.timer.y,n.clear.y);assert.equal(d.overflow||n.overflow,false)};
    await aligned();
    assert.equal(await page.$eval(".sensor-profile[data-mode=day]",p=>p.textContent.includes("Глобальные параметры дома")),false);
    assert.ok(await page.$(".sensor-remove svg"));
    await page.$eval(".sensor-profile[data-mode=night] .sensor-profile-heading input",e=>e.click());
    assert.equal(await page.$$eval(".sensor-profile[data-mode=night] .sensor-profile-settings input,.sensor-profile[data-mode=night] .sensor-profile-settings select,.sensor-profile[data-mode=night] .duration-control input,.sensor-profile[data-mode=night] .duration-clear",xs=>xs.every(x=>x.disabled)),true);
    await aligned();
    await page.$eval(".sensor-profile[data-mode=night] .sensor-profile-heading input",e=>e.click());
    await page.$eval(".sensor-profile[data-mode=night] select",e=>{e.value="custom";e.dispatchEvent(new Event("change"))});
    assert.ok(await page.$(".sensor-profile[data-mode=night] input[type=color]"));
    await aligned();
    // Narrow editor (mobile or split pane): one column even if viewport is wide.
    await page.$eval(".sensor-profile-layout",e=>e.style.width="340px");
    const [d,n]=await geometry();equal(d.panel.x,n.panel.x);equal(d.panel.width,n.panel.width);assert.ok(n.panel.y>=d.panel.y+d.panel.height);assert.equal(d.overflow||n.overflow,false);
    await page.$eval(".sensor-profile-layout",e=>e.style.width="");
    await page.evaluate(()=>pickerTheme.setMode("light"));await aligned();
    await page.evaluate(()=>pickerTheme.setMode("dark"));await aligned();
    await page.setViewport({width:375,height:740});
    const mobile=await geometry();
    assert.ok(mobile[1].panel.y>mobile[0].panel.y,JSON.stringify(mobile));
    assert.equal(mobile.some(x=>x.overflow),false);
    assert.deepEqual(errors,[]);
    console.log("PASS: Compact Explorer, context creation, no phantom actions, Keys order and occurrence IDs, keyed refresh, focus/disclosure, live state/highlight, dirty guard, Sensors and Schedules navigation, RU/EN, Light/Dark/Auto, mobile, no writes before explicit Save, Lighting policy tree and fixed RGB picker");
  }finally{await browser.close();server.close()}
})().catch(e=>{console.error(e);server.close();process.exitCode=1});

