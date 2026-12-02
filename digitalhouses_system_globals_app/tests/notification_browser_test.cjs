const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const {spawn}=require("node:child_process");
const {createInterface}=require("node:readline");
const path=require("node:path");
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
  assert.equal(await toggle.isChecked(),false);
  assert.equal(await panel.getByRole("button").count(),0);
  await toggle.click();
  await panel.getByRole("button",{name:"Добавить получателя"}).waitFor();
  await panel.getByRole("button",{name:"Добавить получателя"}).click();
  await page.locator('[data-dh-lib-ui-entity="notify.telegram"]').click();
  await page.locator("dialog .dh-lib-ui-primary").click();
  await panel.getByRole("button",{name:"Добавить уведомление HA"}).click();
  await panel.getByRole("button",{name:"Выбрать",exact:true}).click();
  await page.locator('[data-dh-lib-ui-entity="binary_sensor.internet"]').click();
  await page.locator("dialog .dh-lib-ui-primary").click();
  assert.equal(await panel.locator(".notify-recipient").count(),2);
  assert.equal(await panel.getByRole("button",{name:"Тест всем"}).isDisabled(),true);
  await panel.locator("#notifications-save").click();
  await page.waitForFunction(()=>!document.querySelector("#notification-settings [data-test]").disabled);
  await panel.getByRole("button",{name:"Тест всем"}).click();
  await page.waitForFunction(()=>document.querySelector("#notification-test-result").textContent.includes("notify.telegram — Отправлено")&&document.querySelector("#notification-test-result").textContent.includes("persistent_notification.create — Отправлено"));
  // Unsaved input survives the existing 3 s polling cycle.
  const name=panel.locator(".notify-format input").first();
  await name.fill("Test HOME");
  await page.waitForTimeout(3300);
  assert.equal(await name.inputValue(),"Test HOME");
  await panel.locator("#notifications-save").click();
  await page.waitForFunction(()=>document.querySelector("#notifications-save").disabled);
  await page.setViewportSize({width:390,height:844});
  assert.equal(await panel.evaluate(e=>e.scrollWidth<=e.clientWidth+2),true);
  await toggle.click();
  await page.waitForFunction(()=>document.querySelector("#notification-settings").textContent.includes("не запущен"));
  assert.equal(await panel.locator(".notify-recipient").count(),0);
  assert.deepEqual(errors,[]);
  console.log("Notifications browser: disabled lifecycle, Entity Picker, save, test all, dirty state, mobile layout PASS");
 }finally{if(browser)await browser.close();child.stdin.write("\n");child.stdin.end()}
})().catch(e=>{console.error(e);process.exitCode=1});
