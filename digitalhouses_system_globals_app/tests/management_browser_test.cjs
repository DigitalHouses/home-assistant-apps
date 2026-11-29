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
  browser=await chromium.launch({headless:true});
  const page=await browser.newPage({viewport:{width:1280,height:720}}),sent=[],errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{if(r.method()==="POST"&&r.url().endsWith("/api/command"))sent.push(r.postDataJSON())});
  await page.goto("http://127.0.0.1:"+port+"/");
  await page.waitForFunction(()=>document.querySelector("#mode").textContent==="День");
  await page.locator("input[name=night_start]").fill("21:30");
  await page.getByRole("button",{name:"Настройки",exact:true}).click();
  const panel=page.locator(".dh-lib-ui-app-management"),check=panel.getByRole("button",{name:"Проверить версию"}),restart=panel.getByRole("button",{name:"Перезапустить"});
  assert.match(await panel.innerText(),/0\.1\.10/);
  await fixture("offline");
  await page.waitForFunction(()=>document.querySelector(".dh-lib-ui-app-management")&&!document.querySelector(".dh-lib-ui-app-management button").disabled);
  assert.equal(await check.isEnabled(),true);
  await fixture("management_wait");
  await page.waitForFunction(()=>document.querySelector(".dh-lib-ui-app-management").innerText.includes("ожидается Supervisor"));
  assert.equal(await panel.locator("a.dh-lib-ui-primary").getAttribute("href"),null);
  await fixture("management_github_error");
  await page.waitForFunction(()=>document.querySelector(".dh-lib-ui-app-management").innerText.includes("Ошибка проверки GitHub"));
  assert.match(await panel.innerText(),/0\.1\.11/);
  await fixture("management_supervisor_error");
  await page.waitForFunction(()=>document.querySelector(".dh-lib-ui-app-management").innerText.includes("Ошибка проверки Supervisor"));
  assert.match(await panel.innerText(),/0\.1\.12/);
  await check.click();
  await page.waitForFunction(()=>document.querySelector(".dh-lib-ui-app-management").innerText.includes("Доступно обновление"));
  assert.deepEqual(sent,[{topic:"internal/check_version",payload:{confirm:true}}]);
  assert.equal(await panel.locator("a.dh-lib-ui-primary").getAttribute("href"),"/config/app/test_digitalhouses_system_globals_app/info");
  assert.match(await panel.innerText(),/Asia\/Almaty/);
  await page.context().route("**/config/app/test_digitalhouses_system_globals_app/info",route=>route.fulfill({status:200,body:"Native HA fixture"}));
  const popup=page.waitForEvent("popup");
  page.once("dialog",d=>d.accept());
  await panel.locator("a.dh-lib-ui-primary").click();
  const native=await popup;
  await native.waitForLoadState();
  assert.match(native.url(),/\/config\/app\/test_digitalhouses_system_globals_app\/info$/);
  await native.close();
  await restart.click();
  await page.getByRole("dialog").getByRole("button",{name:"Отмена",exact:true}).click();
  assert.equal(sent.length,1);
  await restart.click();
  await page.keyboard.press("Escape");
  assert.equal(sent.length,1);
  await restart.click();
  page.once("dialog",d=>d.dismiss());
  await page.getByRole("dialog").getByRole("button",{name:"Подтвердить",exact:true}).click();
  assert.equal(sent.length,1);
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
  await page.waitForFunction(()=>document.querySelector(".dh-lib-ui-app-management").innerText.includes("Перезапуск запрошен"));
  assert.equal(sent.length,2);
  assert.deepEqual(sent.at(-1),{topic:"internal/restart",payload:{confirm:true}});
  assert.equal(await restart.isDisabled(),true);
  assert.equal(await check.isDisabled(),true);
  assert.deepEqual(errors,[]);
  console.log("PASS: offline check, independent source errors, waiting/native URL, HA timezone, confirmation/cancel/drafts, duplicate restart latch, RU/EN, all themes and mobile");
 }finally{if(browser)await browser.close();child.stdin.end("exit\n");await once(child,"exit")}
})().catch(e=>{console.error(e);process.exitCode=1});
