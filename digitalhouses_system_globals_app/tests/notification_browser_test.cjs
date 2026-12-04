const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const {spawn}=require("node:child_process");
const {createInterface}=require("node:readline");
const path=require("node:path");
async function until(check,timeout=10000){
 const end=Date.now()+timeout;
 while(Date.now()<end){if(await check())return;await new Promise(r=>setTimeout(r,50))}
 throw Error("Timed out waiting for browser state");
}
(async()=>{
 const child=spawn("python3",[path.join(__dirname,"notification_browser_fixture.py")],
 {env:{...process.env,PYTHONPATH:path.join(__dirname,"../rootfs/app")},stdio:["pipe","pipe","inherit"]});
 const lines=createInterface({input:child.stdout})[Symbol.asyncIterator]();
 let browser;
 try{
  const port=(await lines.next()).value;
  browser=await chromium.launch({headless:true,...(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH,args:["--no-sandbox"]}:{})});
  const page=await browser.newPage({viewport:{width:1280,height:800}}),errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  await page.goto("http://127.0.0.1:"+port+"/");
  await page.getByRole("button",{name:"Настройки",exact:true}).click();
  const panel=page.locator("#notification-settings"),toggle=panel.locator("#notifications-enabled");
  await panel.waitFor({state:"visible"});
  assert.equal(await toggle.textContent(),"Включить");
  assert.equal(await toggle.isEnabled(),true);
  assert.equal(await panel.getByRole("button").count(),1);
  assert.equal(await panel.evaluate(e=>e.nextElementSibling.id),"app-settings");
  assert.equal(await toggle.evaluate(e=>e.getBoundingClientRect().height>=36),true);
  await toggle.click();
  await panel.getByRole("button",{name:"Добавить получателя"}).waitFor();
  assert.equal(await toggle.textContent(),"Выключить");
  await panel.getByRole("button",{name:"Добавить получателя"}).click();
  await page.locator('[data-dh-lib-ui-entity="notify.telegram"]').click();
  await page.locator("dialog .dh-lib-ui-primary").click();
  await panel.getByRole("button",{name:"Добавить уведомление HA"}).click();
  await panel.getByRole("button",{name:"Выбрать",exact:true}).click();
  await page.locator('[data-dh-lib-ui-entity="binary_sensor.internet"]').click();
  await page.locator("dialog .dh-lib-ui-primary").click();
  assert.equal(await panel.locator(".notify-recipient").count(),2);
  const tg=panel.locator(".notify-recipient").first(), local=panel.locator(".notify-recipient").last();
  assert.match(await tg.textContent(),/notify.telegram[\s\S]*Telegram/);
  assert.match(await local.textContent(),/persistent_notification.create[\s\S]*Home Assistant/);
  const internet=tg.getByLabel("Требуется интернет",{exact:true});
  const consolidate=tg.getByLabel("Консолидировать очередь",{exact:true});
  assert.equal(await consolidate.isVisible(),true);
  assert.equal(await local.getByLabel("Консолидировать очередь",{exact:true}).isVisible(),false);
  await internet.uncheck();
  assert.equal(await consolidate.isVisible(),false);
  await internet.check();
  assert.equal(await consolidate.isVisible(),true);
  assert.equal(await consolidate.isChecked(),false);
  await consolidate.check();
  await tg.getByLabel("Заметка (необязательно)").fill("Telegram for owners");
  await local.getByLabel("Заметка (необязательно)").fill("Local log");
  assert.equal(await panel.getByRole("button",{name:"Тест всем"}).isDisabled(),true);
  await panel.locator("#notifications-save").click();
  await until(()=>panel.locator("[data-test]").first().isEnabled());
  await panel.getByRole("button",{name:"Тест всем"}).click();
  await until(async()=>{const t=await panel.locator("#notification-test-result").textContent();return t.includes("notify.telegram — Отправлено")&&t.includes("persistent_notification.create — Отправлено")});
  // Unsaved input survives the existing 3 s polling cycle.
  const name=panel.locator(".notify-recipient-format input.dh-lib-ui-input").first();
  await panel.getByRole("combobox",{name:"Формат сообщения"}).first().selectOption("single_line");
  await panel.getByLabel("Добавлять дату и время").first().uncheck();
  await panel.getByLabel("Готовность системы", {exact:true}).check();
  assert.equal(await panel.locator(".notify-yaml").count(),2);
  assert.match(await panel.locator(".notify-yaml").first().textContent(),/event: dh_notify[\s\S]*group_id: default/);
  assert.equal(await panel.getByRole("button",{name:"Скопировать YAML",exact:true}).count(),2);
  await name.fill("Test HOME");
  await page.waitForTimeout(3300);
  assert.equal(await name.inputValue(),"Test HOME");
  await panel.locator("#notifications-save").click();
  await until(()=>panel.locator("#notifications-save").isDisabled());
  const persisted=await page.evaluate(async()=>(await (await fetch("./api/state")).json()).notifications.config);
  assert.equal(persisted.recipients[0].layout,"single_line");
  assert.equal(persisted.recipients[0].include_time,false);
  assert.equal(persisted.recipients[0].home,"Test HOME");
  assert.equal(persisted.recipients[1].layout,"multiline");
  assert.equal(persisted.recipients[0].note,"Telegram for owners");
  assert.equal(persisted.recipients[1].note,"Local log");
  assert.equal(persisted.recipients[1].consolidate,false);
  assert.equal(persisted.system_events.system_ready,true);
  await page.setViewportSize({width:390,height:844});
  assert.equal(await panel.evaluate(e=>e.scrollWidth<=e.clientWidth+2),true);
  await toggle.click();
  await until(async()=>(await panel.textContent()).includes("не запущен"));
  assert.equal(await panel.locator(".notify-recipient").count(),0);
  assert.equal(await toggle.textContent(),"Включить");
  await page.reload();
  await page.getByRole("button",{name:"Настройки",exact:true}).click();
  await toggle.waitFor({state:"visible"});
  assert.equal(await toggle.textContent(),"Включить");
  assert.equal(await toggle.isEnabled(),true);
  // Missing notification payload must not hide the card or expose a live command.
  await page.route("**/api/state",async route=>{
    const response=await route.fetch(), data=await response.json();
    delete data.notifications;await route.fulfill({response,json:data});
  });
  await until(async()=>(await panel.textContent()).includes("Настройки уведомлений недоступны"));
  assert.equal(await toggle.isVisible(),true);
  assert.equal(await toggle.isDisabled(),true);
  assert.deepEqual(errors,[]);
  console.log("Notifications browser: disabled lifecycle, Entity Picker, save, test all, dirty state, mobile layout PASS");
 }finally{if(browser)await browser.close();child.stdin.write("\n");child.stdin.end()}
})().catch(e=>{console.error(e);process.exitCode=1});
