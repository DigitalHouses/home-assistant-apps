async function until(page,predicate,timeout=30000){
 const end=Date.now()+timeout;
 while(Date.now()<end){if(await page.evaluate(predicate))return;await new Promise(r=>setTimeout(r,50))}
 throw Error("Timed out: "+predicate.toString());
}
// Isolated Chromium acceptance for native Page Layout primitives and exact patches.
const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const {spawn}=require("node:child_process");
const {createInterface}=require("node:readline");
const {once}=require("node:events");
const path=require("node:path");
(async()=>{
 const child=spawn("python3",[path.join(__dirname,"journal_browser_fixture.py")],{env:{...process.env,PYTHONPATH:path.join(__dirname,"../rootfs/app")},stdio:["pipe","pipe","inherit"]});
 let browser;
 try {
  const port=(await createInterface({input:child.stdout})[Symbol.asyncIterator]().next()).value;
  browser=await chromium.launch({headless:true,...(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH,args:["--no-sandbox"]}:{})});
  const page=await browser.newPage({viewport:{width:1280,height:720}}),sent=[],errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{if(r.method()==="POST"&&r.url().endsWith("/api/command"))sent.push(r.postDataJSON())});
  await page.goto("http://127.0.0.1:"+port+"/");
  await until(page,()=>document.querySelector("#mode").textContent==="День");
  const day=page.locator("#dayForm"),night=page.locator("#nightForm"),config=page.locator("#config");
  const el=(form,name)=>form.locator('[name="'+name+'"]');
  assert.equal(await el(day,"brightness").inputValue(),"");
  assert.equal(await page.locator("#overview .dh-lib-ui-panel").count(),4);
  const slider=day.locator('input[type="range"][data-for="brightness"]');
  assert.equal(await slider.getAttribute("data-unset"),"true");
  await slider.fill("73");assert.equal(await el(day,"brightness").inputValue(),"73");
  await el(day,"brightness").fill("42");assert.equal(await slider.inputValue(),"42");
  await el(day,"brightness").fill("");assert.equal(await slider.getAttribute("data-unset"),"true");
  assert.equal(await day.locator('.rgb-hex').innerText(),"—");
  for(const width of [1280,1000,775]){
    await page.setViewportSize({width,height:720});
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
    assert.equal(await page.evaluate(()=>{const h=document.querySelector('#chrome .dh-lib-ui-heading');const b=[...h.children].map(x=>x.getBoundingClientRect());return b.every(r=>Math.abs(r.top-b[0].top)<12)}),true);
  }
  await page.setViewportSize({width:1280,height:720});
  await el(day,"brightness").fill("0");
  await el(day,"voice_notifications_enabled").selectOption("false");
  await el(day,"picker").fill("#000000");
  assert.equal(await day.locator(".rgb-hex").innerText(),"#000000");
  await el(night,"volume").fill("15");
  await el(config,"auto_switch").selectOption("false");
  await page.getByRole("button",{name:/Статус/}).click();
  assert.equal(await page.locator("#overview").isVisible(),false);
  await page.getByRole("button",{name:"Главная",exact:true}).click();
  await page.waitForTimeout(3300);
  assert.equal(await el(day,"brightness").inputValue(),"0");
  assert.equal(await el(night,"volume").inputValue(),"15");
  const prefix="DigitalHouses/digitalhouses_system_globals_app";
  async function save(form,expected){const result=page.waitForResponse(r=>r.url().endsWith("/api/command")&&r.request().method()==="POST");await form.locator('button.dh-lib-ui-primary').click();assert.equal((await result).ok(),true);await until(page,()=>!document.querySelector("#day").disabled);assert.equal(await page.locator("#result").textContent(),"");assert.equal(await page.locator("#feedback").isVisible(),false);assert.deepEqual(sent.at(-1),expected)}
  await save(config,{topic:prefix+"/config/set",payload:{auto_switch:false}});
  assert.equal(await el(day,"brightness").inputValue(),"0");
  await save(day,{topic:prefix+"/profiles/set",payload:{day:{brightness:0,voice_notifications_enabled:false,rgb_color:[0,0,0]}}});
  assert.equal(await el(night,"volume").inputValue(),"15");
  assert.equal(await el(day,"volume").inputValue(),"");
  await save(night,{topic:prefix+"/profiles/set",payload:{night:{volume:15}}});
  await el(day,"brightness").fill("");
  await el(day,"voice_notifications_enabled").selectOption("");
  await day.getByRole("button",{name:"Очистить RGB профиля"}).click();
  assert.equal(await day.locator(".rgb-hex").innerText(),"—");
  await save(day,{topic:prefix+"/profiles/set",payload:{day:{brightness:null,voice_notifications_enabled:null,rgb_color:null}}});
  assert.equal(await el(config,"auto_switch").inputValue(),"false");
  await page.locator("#night").click();
  await page.getByLabel("Язык",{exact:true}).selectOption("en");
  assert.match(await page.locator("dialog").innerText(),/Switch the system to Night mode/);
  await page.keyboard.press("Escape");
  assert.equal(sent.length,4);
  for(const lang of ["en","ru"]){
   await page.locator(".dh-lib-ui-language").selectOption(lang);
   for(const theme of ["light","dark","auto"]){
    await page.locator(".dh-lib-ui-theme-select").selectOption(theme);
    await page.setViewportSize({width:390,height:844});
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
   }
  }
  await page.locator(".dh-lib-ui-language").selectOption("ru");
  await page.getByRole("button",{name:"Настройки",exact:true}).click();
  for(const width of [1280,1000,775,390]){
    await page.setViewportSize({width,height:844});
    for(const theme of ["light","dark","auto"]){
      await page.locator(".dh-lib-ui-theme-select").selectOption(theme);
      const geometry=await page.locator("#app-settings .dh-lib-ui-settings-panel").evaluateAll(xs=>xs.map(x=>{const r=x.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height}}));
      assert.equal(geometry.length,4);
      if(width>700){for(const [a,b] of [[0,1],[2,3]]){assert.equal(geometry[a].y,geometry[b].y);assert.equal(geometry[a].h,geometry[b].h);assert.equal(geometry[a].w,geometry[b].w)}}
      else{assert.ok(geometry.every((r,i)=>i===0||r.y>=geometry[i-1].y+geometry[i-1].h))}
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
    }
  }
  await page.getByRole("button",{name:/Статус/}).click();
  for(const width of [1280,775,390]){
    await page.setViewportSize({width,height:844});
    const boxes=await page.locator("#service-status .dh-lib-ui-status-card").evaluateAll(xs=>xs.map(x=>{const r=x.getBoundingClientRect();return {y:r.y,w:r.width,h:r.height}}));
    assert.equal(boxes.length,4);
    if(width>700){for(const [a,b] of [[0,1],[2,3]])assert.deepEqual(boxes[a],boxes[b]);}
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  }
  await page.getByRole("button",{name:"Главная",exact:true}).click();
  await page.route("**/api/command",route=>route.fulfill({status:400,contentType:"application/json",body:JSON.stringify({error:"TEST ERROR"})}));
  await el(day,"brightness").fill("23");
  await day.locator("button.dh-lib-ui-primary").click();
  await until(page,()=>document.querySelector("#result").textContent==="TEST ERROR");
  assert.equal(await page.locator("#feedback").isVisible(),true);
  assert.deepEqual(errors,[]);
  console.log("PASS: independent schedule/day/night saves; exact null/false/zero/black patches; retained drafts, modal locale, mobile RU/EN light/dark/auto");
 }finally{if(browser)await browser.close();child.stdin.end("exit\n");await once(child,"exit")}
})().catch(e=>{console.error(e);process.exitCode=1});
