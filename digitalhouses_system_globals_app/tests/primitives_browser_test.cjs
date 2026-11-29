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
  browser=await chromium.launch({headless:true});
  const page=await browser.newPage({viewport:{width:1280,height:720}}),sent=[],errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{if(r.method()==="POST"&&r.url().endsWith("/api/command"))sent.push(r.postDataJSON())});
  await page.goto("http://127.0.0.1:"+port+"/");
  await page.waitForFunction(()=>document.querySelector("#mode").textContent==="День");
  const day=page.locator("#dayForm"),night=page.locator("#nightForm"),config=page.locator("#config");
  const el=(form,name)=>form.locator('[name="'+name+'"]');
  assert.equal(await el(day,"brightness").inputValue(),"");
  await el(day,"brightness").fill("0");
  await el(day,"voice_notifications_enabled").selectOption("false");
  await el(day,"picker").fill("#000000");
  await el(night,"volume").fill("15");
  await el(config,"auto_switch").selectOption("false");
  await page.getByRole("button",{name:/Статус/}).click();
  assert.equal(await page.locator("#overview").isVisible(),false);
  await page.getByRole("button",{name:"Главная",exact:true}).click();
  await page.waitForTimeout(3300);
  assert.equal(await el(day,"brightness").inputValue(),"0");
  assert.equal(await el(night,"volume").inputValue(),"15");
  const prefix="DigitalHouses/digitalhouses_system_globals_app";
  async function save(form,expected){const result=page.waitForResponse(r=>r.url().endsWith("/api/command")&&r.request().method()==="POST");await form.locator('button.dh-lib-ui-primary').click();assert.equal((await result).ok(),true);await page.waitForFunction(()=>document.querySelector("#result").textContent==="Команда принята");assert.deepEqual(sent.at(-1),expected)}
  await save(config,{topic:prefix+"/config/set",payload:{auto_switch:false}});
  assert.equal(await el(day,"brightness").inputValue(),"0");
  await save(day,{topic:prefix+"/profiles/set",payload:{day:{brightness:0,voice_notifications_enabled:false,rgb_color:[0,0,0]}}});
  assert.equal(await el(night,"volume").inputValue(),"15");
  assert.equal(await el(day,"volume").inputValue(),"");
  await save(night,{topic:prefix+"/profiles/set",payload:{night:{volume:15}}});
  await el(day,"brightness").fill("");
  await el(day,"voice_notifications_enabled").selectOption("");
  await day.getByRole("button",{name:"Очистить RGB профиля"}).click();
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
  assert.deepEqual(errors,[]);
  console.log("PASS: independent schedule/day/night saves; exact null/false/zero/black patches; retained drafts, modal locale, mobile RU/EN light/dark/auto");
 }finally{if(browser)await browser.close();child.stdin.end("exit\n");await once(child,"exit")}
})().catch(e=>{console.error(e);process.exitCode=1});
