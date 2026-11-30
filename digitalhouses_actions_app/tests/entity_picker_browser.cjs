"use strict";
// DEV Chromium acceptance with the real Actions scripts and an isolated API fixture.
const assert=require("node:assert/strict"), http=require("node:http"), fs=require("node:fs"), path=require("node:path");
const puppeteer=require(process.env.DH_PUPPETEER || "puppeteer");
const web=path.resolve(__dirname,"../rootfs/app/actions/web");
const targets=[
  {entity_id:"light.rgb",name:"Люстра",area:"Гостиная",area_id:"living",device_name:"Panel",integration:"mqtt",state:"on",rgb:true},
  {entity_id:"light.offline",name:"Offline light",area:"Гостиная",area_id:"living",integration:"mqtt",state:"unavailable"},
  {entity_id:"switch.relay",name:"Relay",area:"Спальня",area_id:"bedroom",integration:"esphome",state:"off"},
  {entity_id:"light.noarea",name:"No room",area:"Без комнаты",state:"off"},
  {entity_id:"cover.unsupported",name:"Unsupported",state:"open",operations:[]},
  {entity_id:"binary_sensor.window",name:"Window",state:"off"}
];
let posts=[], unexpected=[], phase="idle";
const server=http.createServer((req,res)=>{
  const name=new URL(req.url,"http://localhost").pathname;
  if(name==="/api/state"||name==="/api/action-log"||name==="/api/test-light"){
    res.setHeader("Content-Type","application/json");
    if(name==="/api/state")return res.end(JSON.stringify({version:"0.3.18",targets,devices:[],scan:{state:"idle"},revision:"test"}));
    if(name==="/api/action-log"){
      const status=phase==="confirmed"?"confirmed":"sent";
      return res.end(JSON.stringify({rows:phase==="idle"?[]:[{id:1,action:"TEST",at:new Date().toISOString(),targets:{"light.rgb":{status,before:"on",desired:"off",observed:phase==="confirmed"?"off":undefined}}}],states:phase==="confirmed"?{"light.rgb":"off"}:{},cursor:phase==="idle"?0:1,generation:"test",limit:500,timezone:"Asia/Almaty"}));
    }
    let body="";req.on("data",chunk=>body+=chunk);req.on("end",()=>{posts.push(JSON.parse(body));phase='sent';res.end('{"id":1}')});return;
  }
  const file=path.join(web,name==="/"?"/index.html":name);
  if(!file.startsWith(web+"/")||!fs.existsSync(file)){unexpected.push(name);res.writeHead(404);return res.end()}
  res.setHeader("Content-Type",name.endsWith(".css")?"text/css":name.endsWith(".js")?"text/javascript":"text/html");
  res.end(fs.readFileSync(file));
});
const dialog=".dh-lib-ui-entity-picker", row=id=>dialog+' [data-dh-lib-ui-entity="'+id+'"]', filters=dialog+" select", search=dialog+' input[type="search"]';
(async()=>{
  await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
  const browser=await puppeteer.launch({headless:true,executablePath:process.env.DH_CHROME,args:["--no-sandbox","--disable-dev-shm-usage"]});
  try{
    const page=await browser.newPage(),errors=[];page.on("pageerror",e=>errors.push(e.message));
    await page.goto("http://127.0.0.1:"+server.address().port);
    await page.waitForFunction(()=>model?.targets.length===6);
    await page.evaluate(()=>{
      window.original=[{entity_id:"light.rgb",operation:"on",data:{rgb_color:[1,2,3],brightness_pct:42}},{entity_id:"light.missing",operation:"off",data:{}}];
      window.result=null;
      window.openTest=()=>openAssignmentPicker({items:model.targets,values:original.map(x=>x.entity_id),areaHint:"Гостиная",usage:{"light.rgb":["Button / single"]},renderAction:pickerTestAction,onConfirm:ids=>{window.result=DHActionsAssignments.mergeAssignments(original,ids,model.targets)}});
      openTest();
    });
    await page.waitForSelector(dialog);
    const text=()=>page.$eval(dialog,x=>x.textContent);
    const ids=()=>page.$$eval(dialog+" [data-dh-lib-ui-entity]",xs=>xs.map(x=>x.dataset.dhLibUiEntity));
    const setFilter=async(i,value)=>{const list=await page.$$(filters);await list[i].select(value)};
    assert.deepEqual(await ids(),["light.rgb","light.missing","light.offline"]);
    assert.match(await text(),/Назначено: Button \/ single/);assert.match(await text(),/Не найдено/);
    assert.equal(await page.$eval(dialog+' [data-test-entity="light.offline"] button',x=>x.disabled),true);
    await setFilter(0,"*");await setFilter(1,"v:switch");assert.deepEqual(await ids(),["light.rgb","light.missing","switch.relay"]);
    await setFilter(1,"*");await setFilter(2,"v:esphome");assert.deepEqual(await ids(),["light.rgb","light.missing","switch.relay"]);
    await setFilter(2,"*");await setFilter(3,"no");assert.deepEqual(await ids(),["light.rgb","light.missing","light.offline"]);
    await setFilter(3,"*");await setFilter(0,"-");assert.deepEqual(await ids(),["light.rgb","light.missing","light.noarea"]);
    await setFilter(0,"*");await page.type(search,"Panel");assert.deepEqual(await ids(),["light.rgb","light.missing"]);
    await page.evaluate(()=>{pickerLocale.setLanguage("en");pickerTheme.setMode("light")});
    assert.match(await text(),/Select entities/);assert.equal(await page.$eval(search,x=>x.value),"Panel");
    assert.equal(await page.$eval(dialog,x=>getComputedStyle(x).backgroundColor),"rgb(255, 255, 255)");
    await page.evaluate(()=>pickerTheme.setMode("dark"));assert.equal(await page.$eval(dialog,x=>getComputedStyle(x).backgroundColor),"rgb(32, 43, 57)");
    await page.evaluate(()=>pickerTheme.setMode("auto"));await page.emulateMediaFeatures([{name:"prefers-color-scheme",value:"light"}]);
    assert.equal(await page.$eval(dialog,x=>getComputedStyle(x).backgroundColor),"rgb(255, 255, 255)");
    await page.$eval(search,x=>{x.value="";x.dispatchEvent(new Event("input"))});
    await page.click(row("switch.relay"));assert.equal(await page.$eval(row("switch.relay"),x=>x.getAttribute("aria-pressed")),"true");
    const testSelector=dialog+' [data-test-entity="light.rgb"] button';
    const geometry=()=>page.$eval(row("light.rgb"),x=>{
      const line=x.parentElement,b=line.querySelector(".light-test-button"),r=line.getBoundingClientRect(),q=b.getBoundingClientRect();
      return [r.width,r.height,q.x-r.x,q.y-r.y,q.width,q.height];
    });
    const before=await geometry();
    assert.equal(await page.$eval(row("light.rgb")+" .dh-lib-ui-picker-state",x=>getComputedStyle(x).display),"none");
    await page.click(testSelector);
    await page.waitForFunction(()=>document.querySelector('.dh-lib-ui-entity-picker [data-test-entity="light.rgb"] button')?.disabled);
    assert.equal(await page.$eval(testSelector,x=>x.textContent),"Test");
    assert.deepEqual(await geometry(),before);
    phase="confirmed";await page.evaluate(()=>pollLog());
    await page.waitForFunction(()=>document.querySelector('.dh-lib-ui-entity-picker [data-test-entity="light.rgb"] .light-test-state')?.textContent==="OFF");
    assert.equal(await page.$eval(testSelector,x=>x.disabled),false);
    assert.equal(await page.$eval(dialog+' [data-test-entity="light.rgb"] .light-test-result',x=>x.textContent),"✓✓");
    assert.deepEqual(await geometry(),before);
    assert.equal(await page.$eval(row("light.rgb"),x=>x.getAttribute("aria-pressed")),"true");
    assert.deepEqual(posts,[{entity_id:"light.rgb"}]);assert.equal(await page.evaluate(()=>window.result),null);
    await page.keyboard.press("Escape");assert.equal(await page.$(dialog),null);assert.equal(await page.evaluate(()=>window.result),null);
    await page.evaluate(()=>openTest());await setFilter(0,"*");await page.click(row("switch.relay"));
    await page.click(dialog+" .dh-lib-ui-primary");assert.equal(await page.$(dialog),null);
    assert.deepEqual(await page.evaluate(()=>window.result),[{entity_id:"light.rgb",operation:"on",data:{rgb_color:[1,2,3],brightness_pct:42}},{entity_id:"light.missing",operation:"off",data:{}},{entity_id:"switch.relay",operation:"toggle",data:{}}]);
    await page.evaluate(()=>openTest());await setFilter(0,"*");await page.click(row("switch.relay"));
    const cancel=await page.$(dialog+" .dh-lib-ui-actions button:not(.dh-lib-ui-primary)");await cancel.click();assert.equal(await page.$(dialog),null);
    assert.equal((await page.evaluate(()=>window.result)).length,3);
    await page.evaluate(()=>openTest());await page.click(dialog+" .dh-lib-ui-picker-head button");assert.equal(await page.$(dialog),null);
    await page.reload();await page.waitForFunction(()=>model?.targets.length===6);
    assert.equal(await page.$eval("#picker-language",x=>x.value),"en");assert.equal(await page.$eval("#picker-theme",x=>x.value),"auto");
    assert.deepEqual(errors,[]);assert.deepEqual(unexpected.filter(x=>x!=="/favicon.ico"),[]);assert.equal(posts.length,1);
    console.log("PASS: Actions actual Picker: filters, selection, missing/unavailable, draft merge, cancel, Test, RU/EN, Light/Dark/Auto, persistence, stable Test geometry and live state, no additional API calls");
  }finally{await browser.close();server.close()}
})().catch(e=>{console.error(e);server.close();process.exitCode=1});

