"use strict";
const assert=require("node:assert/strict"),http=require("node:http"),fs=require("node:fs"),path=require("node:path");
const puppeteer=require(process.env.DH_PUPPETEER||"puppeteer");
const web=path.resolve(__dirname,"../rootfs/app/actions/web");
const targets=[{entity_id:"light.rgb",name:"Lamp",state:"off",rgb:true,area:"Room",area_id:"room"}];
const actions=["hold_left","5_click_left","double_left","single_left","tripple_left","quadruple_left","6_click_left","single_right"];
const assignment={entity_id:"light.rgb",operation:"toggle",data:{}};
const devices=[{id:"switch.panel",name:"Panel",ha_name:"Room Panel",room:"Room",model:"Test",network:"z2m",status:"same",enabled:true,actions,bindings:{double_left:[assignment],single_left:[assignment]},disabled_actions:[]}];
const sensors=[{entity_id:"binary_sensor.motion",name:"Motion",state:"on",device_class:"motion",area:"Room",config:{enabled:true,assignments:[{...assignment,modes:{day:{enabled:true,data:{},off_delay_seconds:20},night:{enabled:false,data:{}}}}]}}];
const schedules=[{entity_id:"schedule.test",name:"Morning",enabled:true,trigger:{kind:"time",time:"08:00"},assignments:[assignment]}];
let live={},logs=[],posts=[];
const server=http.createServer((req,res)=>{
  const pathname=new URL(req.url,"http://localhost").pathname;
  if(pathname.startsWith("/api/")){
    res.setHeader("Content-Type","application/json");
    if(req.method==="POST"){posts.push(pathname);return res.end("{}")}
    if(pathname==="/api/state")return res.end(JSON.stringify({version:"0.3.18",targets,devices,sensors,schedules,scan:{state:"idle"},revision:"test",schedule_timezone:"Asia/Almaty",sensor_runtime_ready:true}));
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
    assert.deepEqual((await labels()).filter(x=>actions.includes(x)),["single_left","double_left","tripple_left","quadruple_left","5_click_left","6_click_left","hold_left","single_right"]);
    assert.equal((await labels()).filter(x=>x==="light.rgb - Lamp").length,2);
    await page.evaluate(()=>{window.oldRows=[...document.querySelectorAll(".dh-lib-ui-tree-row")];oldRows[0].focus()});
    await clickLabel("Panel - Room Panel",true);
    assert.equal(await page.$eval(row,x=>x.getAttribute("aria-expanded")),"false");
    await page.evaluate(()=>load());
    assert.equal(await page.$eval(row,x=>x.getAttribute("aria-expanded")),"false");
    assert.equal(await page.evaluate(()=>oldRows[0]===document.querySelector(".dh-lib-ui-tree-row")),true);
    assert.equal(await page.evaluate(()=>document.activeElement===oldRows[0]),true);
    await clickLabel("Panel - Room Panel",true);
    live={"light.rgb":"on"};logs=[{id:1,at:new Date().toISOString(),action:"double_left",device:"Panel",network:"z2m",targets:{}}];
    await page.evaluate(()=>pollLog());
    assert.equal(await page.$eval('[data-highlight="true"] .dh-lib-ui-tree-label',x=>x.textContent),"double_left");
    assert.equal(await page.$$eval(".actions-tree .target-icon.is-on",x=>x.length),2);
    await page.evaluate(()=>{recent.clear();applyLiveState()});assert.equal(await page.$$eval('[data-highlight="true"]',x=>x.length),0);
    await clickLabel("single_left");await page.waitForSelector("details.action");
    assert.ok(await page.$(".dh-lib-ui-explorer-content .dh-lib-ui-tree"));
    assert.ok(await page.$(".dh-lib-ui-editor-content details.action"));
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

    assert.deepEqual(await page.evaluate(()=>[...document.querySelectorAll("details.action summary")].map(x=>x.textContent.split(" · ")[0])),["single_left","double_left","tripple_left","quadruple_left","5_click_left","6_click_left","hold_left","single_right"]);
    await page.evaluate(()=>{dirty=true;window.confirm=()=>false});
    await page.click("#sensors-nav");assert.equal(await page.evaluate(()=>section),"keys");
    await page.evaluate(()=>{window.confirm=()=>true});await page.click("#sensors-nav");await page.waitForSelector(row);
    assert.deepEqual(await labels(),["binary_sensor.motion - Motion","light.rgb - Lamp"]);
    await page.evaluate(()=>pickerLocale.setLanguage("en"));
    assert.match(await page.$eval("#summary",x=>x.textContent),/Sensors/);
    assert.match(await page.$eval(".dh-lib-ui-tree",x=>x.textContent),/Day: ON/);
    await clickLabel("binary_sensor.motion - Motion");assert.equal(await page.evaluate(()=>editing.sensor),true);
    await page.click("#schedules-nav");await page.waitForSelector(row);assert.deepEqual(await labels(),["Morning","light.rgb - Lamp"]);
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
    assert.deepEqual(posts,[]);assert.deepEqual(errors,[]);
    console.log("PASS: Keys order and occurrence IDs, keyed refresh, focus/disclosure, live state/highlight, dirty guard, Sensors and Schedules navigation, RU/EN, Light/Dark/Auto, mobile, no writes");
  }finally{await browser.close();server.close()}
})().catch(e=>{console.error(e);server.close();process.exitCode=1});

