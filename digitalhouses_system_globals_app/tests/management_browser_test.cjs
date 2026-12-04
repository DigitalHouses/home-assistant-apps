async function until(page,predicate,timeout=30000){
 const end=Date.now()+timeout;
 while(Date.now()<end){if(await page.evaluate(predicate))return;await new Promise(r=>setTimeout(r,50))}
 throw Error("Timed out: "+predicate.toString());
}
// App integration of the shared management panel; all operations use an isolated fixture.
const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const {spawn}=require("node:child_process");
const {createInterface}=require("node:readline");
const {once}=require("node:events");
const path=require("node:path");
(async()=>{
 const child=spawn("python3",[path.join(__dirname,"journal_browser_fixture.py")],{env:{...process.env,PYTHONPATH:path.join(__dirname,"../rootfs/app")},stdio:["pipe","pipe","inherit"]});
 const lines=createInterface({input:child.stdout})[Symbol.asyncIterator]();
 let browser;
 try{
  const port=(await lines.next()).value;
  async function fixture(cmd){child.stdin.write(cmd+"\n");assert.equal((await lines.next()).value,"ok")}
  browser=await chromium.launch({headless:true,...(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH,args:["--no-sandbox"]}:{})});
  const page=await browser.newPage({viewport:{width:1280,height:720}}),sent=[],errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{if(r.method()==="POST"&&r.url().endsWith("/api/command"))sent.push(r.postDataJSON())});
  await page.addInitScript(()=>{if(!localStorage.getItem("dh-journal-toasts:digitalhouses_system_globals_app"))localStorage.setItem("dh-journal-toasts:digitalhouses_system_globals_app",JSON.stringify({enabled:true,minutes:2}))});
  await page.goto("http://127.0.0.1:"+port+"/");
  await until(page,()=>document.querySelector("#mode").textContent==="День");
  await page.locator("input[name=night_start]").fill("21:30");
  await page.getByRole("button",{name:"Настройки",exact:true}).click();
  const panel=page.locator(".dh-lib-ui-app-management"),restart=panel.getByRole("button",{name:"Перезапустить"});
  assert.match(await panel.innerText(),/0\.1\.10/);
  assert.match(await panel.innerText(),/Asia\/Almaty/);
  assert.equal(await panel.locator(".dh-lib-ui-settings-row").count(),2);
  assert.equal(await panel.locator("button").count(),1);
  assert.equal(await panel.locator("a").count(),0);
  assert.equal(await panel.locator(".dh-lib-ui-app-management-status").isVisible(),false);
  assert.equal(await page.getByRole("button",{name:"Проверить версию"}).count(),0);
  const duration=page.locator(".dh-lib-journal-toast-duration");
  assert.equal(await duration.inputValue(),"02:00");
  await duration.fill("01:37");await duration.press("Tab");
  assert.equal(await page.evaluate(()=>JSON.parse(localStorage.getItem("dh-journal-toasts:digitalhouses_system_globals_app")).seconds),97);
  await fixture("offline");
  await until(page,()=>[...document.querySelectorAll(".dh-lib-ui-status-card")].some(n=>n.textContent.includes("MQTT")&&n.dataset.dhLibUiState==="error"));
  assert.equal(await restart.isEnabled(),true);
  await restart.click();
  await page.getByRole("dialog").getByRole("button",{name:"Отмена",exact:true}).click();
  assert.equal(sent.length,0);
  await restart.click();
  await page.keyboard.press("Escape");
  assert.equal(sent.length,0);
  await restart.click();
  page.once("dialog",d=>d.dismiss());
  await page.getByRole("dialog").getByRole("button",{name:"Подтвердить",exact:true}).click();
  assert.equal(sent.length,0);
  await page.getByRole("dialog").getByRole("button",{name:"Отмена",exact:true}).click();
  for(const lang of ["en","ru"]){
   await page.locator(".dh-lib-ui-language").selectOption(lang);
   for(const theme of ["light","dark","auto"]){
    await page.locator(".dh-lib-ui-theme-select").selectOption(theme);
    await page.setViewportSize({width:390,height:844});
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
   }
  }
  await page.getByRole("button",{name:"Главная",exact:true}).click();
  assert.equal(await page.locator("input[name=night_start]").inputValue(),"21:30");
  await page.getByRole("button",{name:"Настройки",exact:true}).click();
  await restart.click();
  page.once("dialog",d=>d.accept());
  await page.getByRole("dialog").getByRole("button",{name:"Подтвердить",exact:true}).click();
  await until(page,()=>document.querySelector(".dh-lib-ui-app-management").innerText.includes("Перезапуск запрошен"));
  assert.equal(sent.length,1);
  assert.deepEqual(sent.at(-1),{topic:"internal/restart",payload:{confirm:true}});
  assert.equal(await restart.isDisabled(),true);

  await page.reload();
  await page.getByRole("button",{name:"Настройки",exact:true}).click();
  assert.equal(await duration.inputValue(),"01:37");
  assert.deepEqual(errors,[]);
  console.log("PASS: restart-only panel, no update controls, HA timezone, offline restart, confirmation/cancel/drafts, duplicate restart latch, RU/EN, all themes and mobile, MM:SS migration/persistence");
 }finally{if(browser)await browser.close();child.stdin.end("exit\n");await once(child,"exit")}
})().catch(e=>{console.error(e);process.exitCode=1});
