"use strict";
const assert=require("node:assert/strict"),http=require("node:http"),fs=require("node:fs"),path=require("node:path");
const puppeteer=require(process.env.DH_PUPPETEER||"puppeteer");
const web=path.resolve(__dirname,"../rootfs/app/actions/web");
const targets=[{entity_id:"light.rgb",name:"Lamp",state:"off",rgb:true,area:"Room",area_id:"room"},{entity_id:"switch.relay",name:"Relay",state:"off",area:"Room",area_id:"room"}];
const actions=["hold_left","5_click_left","double_left","single_left","tripple_left","quadruple_left","6_click_left","single_right"];
const assignment={entity_id:"light.rgb",operation:"toggle",data:{}};
const devices=[{id:"switch.panel",name:"Panel",ha_name:"Room Panel",room:"Room",model:"Test",network:"z2m",status:"same",enabled:true,actions,bindings:{double_left:[assignment],single_left:[assignment,{entity_id:"switch.relay",operation:"toggle",data:{}}]},disabled_actions:[]}];
devices.push({id:"switch.spare",name:"Spare",room:"Room",model:"Test",network:"z2m",status:"same",enabled:false,actions:["single"],bindings:{},disabled_actions:[],key_modes:{}});
const sensors=[{entity_id:"binary_sensor.motion",name:"Motion",state:"on",device_class:"motion",area:"Room",config:{enabled:true,assignments:[{...assignment,modes:{day:{enabled:true,data:{},off_delay_seconds:20},night:{enabled:false,data:{}}}}]}}];
sensors.push({entity_id:"binary_sensor.spare",name:"Spare sensor",state:"off",device_class:"motion",area:"Room",config:{enabled:false,assignments:[]}});
const schedules=[{entity_id:"schedule.test",name:"Morning",enabled:true,trigger:{kind:"time",time:"08:00"},assignments:[assignment]}];
let live={},logs=[],posts=[];
const server=http.createServer((req,res)=>{
  const pathname=new URL(req.url,"http://localhost").pathname;
  if(pathname.startsWith("/api/")){
    res.setHeader("Content-Type","application/json");
    if(req.method==="POST"){
      posts.push(pathname);let body="";req.on("data",chunk=>body+=chunk);req.on("end",()=>{
        const payload=JSON.parse(body);
        if(pathname==="/api/save"){const d=devices.find(d=>d.id===payload.id);if(d){d.enabled=payload.enabled;d.bindings=payload.bindings;d.disabled_actions=payload.disabled_actions}}
        res.end("{}");
      });return;
    }
    if(pathname==="/api/state")return res.end(JSON.stringify({version:"0.4.3",targets,devices,sensors,schedules,scan:{state:"idle"},revision:"test",schedule_timezone:"Asia/Almaty",sensor_runtime_ready:true}));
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
  const browser=await puppeteer.launch({headless:true,executablePath:process.env.DH_CHROME,args:["--no-sandbox","--disable-dev-shm-usage"]});
  try{
    const page=await browser.newPage(),errors=[];page.on("pageerror",e=>errors.push(e.message));
    await page.goto("http://127.0.0.1:"+server.address().port);
    await page.waitForSelector(".dh-lib-ui-tree-row");
    const row=".dh-lib-ui-tree-row";
    assert.deepEqual(await page.evaluate(()=>["hold","click_5","2_click","single","triple","quadruple","10_click"].sort((a,b)=>compareActions(a,b,{}))),["single","2_click","triple","quadruple","click_5","10_click","hold"]);
    const labels=()=>page.$$eval(row,xs=>xs.map(x=>x.querySelector(".dh-lib-ui-tree-label").textContent));
    const clickLabel=async(label,disclosure=false)=>page.evaluate((label,disclosure)=>{
      const r=[...document.querySelectorAll(".dh-lib-ui-tree-row")].find(x=>x.querySelector(".dh-lib-ui-tree-label").textContent===label);
      if(!r)throw Error("missing row "+label);
      (disclosure?r.querySelector(".dh-lib-ui-tree-toggle"):r).click();
    },label,disclosure);
    assert.deepEqual((await labels()).filter(x=>actions.includes(x)),["single_left","double_left"]);
    assert.equal((await labels()).filter(x=>x==="Lamp").length,2);
    assert.equal(await page.$eval(row,x=>Math.round(x.getBoundingClientRect().height)),22);
    assert.equal(await page.$eval(".dh-lib-ui-explorer-title",x=>x.textContent),"Клавиши");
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
    await page.evaluate(()=>{window.oldRows=[...document.querySelectorAll(".dh-lib-ui-tree-row")];oldRows[0].focus()});
    await clickLabel("Room Panel",true);
    assert.equal(await page.$eval(row,x=>x.getAttribute("aria-expanded")),"false");
    await page.evaluate(()=>load());
    assert.equal(await page.$eval(row,x=>x.getAttribute("aria-expanded")),"false");
    assert.equal(await page.evaluate(()=>oldRows[0]===document.querySelector(".dh-lib-ui-tree-row")),true);
    assert.equal(await page.evaluate(()=>document.activeElement===oldRows[0]),true);
    await clickLabel("Room Panel",true);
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
    assert.deepEqual(await labels(),["Motion","Lamp"]);
    await page.evaluate(()=>pickerLocale.setLanguage("en"));
    assert.match(await page.$eval("#summary",x=>x.textContent),/Sensors/);
    assert.match(await page.$eval(".dh-lib-ui-tree",x=>x.textContent),/Day: ON/);
    assert.equal((await labels()).includes("Spare sensor"),false);
    await page.click('.dh-lib-ui-explorer-tools button[aria-label="Add sensor"]');
    await menuClick("Add sensor");await menuClick("Room");await menuClick("Spare sensor");
    assert.equal(await page.evaluate(()=>editing.entity_id),"binary_sensor.spare");
    assert.equal((await labels()).includes("Spare sensor"),false);
    await page.evaluate(()=>goBack());
    await clickLabel("Motion");assert.equal(await page.evaluate(()=>editing.sensor),true);
    await page.click("#schedules-nav");await page.waitForSelector(row);assert.deepEqual(await labels(),["Morning","Lamp"]);
    await page.click('.dh-lib-ui-explorer-tools button[aria-label="New schedule"]');
    assert.equal(await page.evaluate(()=>editing.isNew),true);
    assert.deepEqual(await labels(),["Morning","Lamp"]);await page.evaluate(()=>goBack());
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
    await clickLabel("Relay");
    await page.$eval(".action-editor .assigned select",x=>{x.value="off";x.dispatchEvent(new Event("change"))});
    await page.evaluate(()=>save());
    assert.deepEqual(posts,["/api/save","/api/save"]);
    assert.equal(devices[0].bindings.single_left[1].operation,"off");
    assert.deepEqual(devices[0].bindings.double_left,[assignment]);
    assert.deepEqual(devices[0].bindings.single_left[0],assignment);
    await page.click('.dh-lib-ui-explorer-tools button[aria-label="Collapse all"]');
    assert.equal((await labels()).includes("single_left"),false);
    assert.deepEqual(errors,[]);
    console.log("PASS: Compact Explorer, context creation, no phantom actions, Keys order and occurrence IDs, keyed refresh, focus/disclosure, live state/highlight, dirty guard, Sensors and Schedules navigation, RU/EN, Light/Dark/Auto, mobile, no writes before explicit Save");
  }finally{await browser.close();server.close()}
})().catch(e=>{console.error(e);server.close();process.exitCode=1});

