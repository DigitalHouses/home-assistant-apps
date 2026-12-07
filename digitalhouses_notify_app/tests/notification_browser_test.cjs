const {chromium}=require(process.env.CHROMIUM_PATH ? "playwright-core" : "playwright");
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
  assert.match(port??"",/^\d+$/,"Browser fixture did not start");
  browser=await chromium.launch({headless:true,...(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH,args:["--no-sandbox"]}:{})});
  const page=await browser.newPage({viewport:{width:1280,height:800}}),errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("dialog",async d=>{errors.push("Unexpected browser dialog: "+d.message());await d.dismiss()});
  const appUrl="http://127.0.0.1:"+port+"/";
  await page.goto(appUrl);
  // Product shell must not load stale scripts or styles after an upgrade.
  for(const asset of ["notify-ui.js","notify-ui.css","dh-lib-ui.js","dh-lib-ui.css"]){
    const url=await page.locator('[src^="./'+asset+'?"], [href^="./'+asset+'?"]').evaluate(e=>e.getAttribute("src")||e.getAttribute("href"));
    assert.match(url,/\?v=[a-f0-9]{16}$/);
    const response=await page.request.get(new URL(url,appUrl).href);
    assert.equal(response.ok(),true);
    assert.equal(response.headers()["cache-control"],"no-store");
    assert.equal(require("node:crypto").createHash("sha256").update(await response.body()).digest("hex").slice(0,16),url.split("?v=")[1]);
  }
  const messages=page.getByRole("button",{name:"СООБЩЕНИЯ",exact:true});
  const settings=page.getByRole("button",{name:"Настройки",exact:true});
  const frameElement=page.locator("#messages-workspace iframe");
  const viewer=page.frameLocator("#messages-workspace iframe");
  await page.locator("#messages-workspace .notify-disabled-screen").waitFor();
  assert.equal(await frameElement.count(),0);
  const messageEnable=page.locator("#messages-enable");
  assert.equal(await messageEnable.isEnabled(),true);
  await messageEnable.click();
  assert.equal(await page.locator("dialog").getByText("Включить диспетчер уведомлений?",{exact:true}).isVisible(),true);
  await page.locator("dialog.dh-lib-ui-dialog .dh-lib-ui-button").first().click();
  assert.equal(await messageEnable.isVisible(),true);
  await page.getByRole("button",{name:"Просмотреть историю",exact:true}).click();
  await viewer.getByText("Нет записей").waitFor();
  assert.equal(await messages.getAttribute("aria-current"),"page");
  assert.equal(await page.locator("#workspace-settings").isVisible(),false);
  assert.equal(await viewer.locator("#back").isVisible(),false);
  assert.equal(await viewer.locator("#dh-lib-journal-close").isVisible(),false);
  assert.equal(await viewer.locator("#heading").isVisible(),false);
  assert.equal(await viewer.locator("#search").evaluate(e=>getComputedStyle(e).fontFamily),"system-ui, sans-serif");
  const messageFrame=await (await frameElement.elementHandle()).contentFrame();
  await page.getByRole("button",{name:/^Статус/}).click();
  assert.equal(await messageFrame.isDetached(),true);
  assert.equal(await page.locator("#service-status").isVisible(),true);
  const summary=page.locator(".dh-lib-ui-status-summary");
  await summary.waitFor({state:"visible"});
  assert.match(await summary.innerText(),/0.1.19-dev.2/);
  assert.equal(await page.locator("#app-management").count(),0);
  assert.equal(await page.locator(".dh-lib-ui-ha-table tbody tr").count(),5);
  assert.equal(await page.locator(".dh-lib-ui-ha-top").evaluate(e=>getComputedStyle(e).gridTemplateColumns.split(" ").length),2);
  await page.setViewportSize({width:375,height:700});
  assert.equal(await page.locator(".dh-lib-ui-ha-top").evaluate(e=>getComputedStyle(e).gridTemplateColumns.split(" ").length),1);
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await page.setViewportSize({width:1280,height:800});
  assert.equal(await frameElement.count(),0);
  await settings.click();
  assert.equal(await frameElement.count(),0);
  const parameter=k=>page.locator('[data-dh-lib-ui-tree-id="parameter:'+k+'"]');
  assert.equal(await parameter("application").count(),0);
  assert.equal(await summary.isVisible(),false);
  const panel=page.locator("#notification-settings"),toggle=panel.locator("#notifications-enabled");
  await toggle.waitFor({state:"visible"});
  assert.equal(await toggle.textContent(),"Включить");
  assert.deepEqual(await panel.evaluate(e=>{
    const style=getComputedStyle(e);
    return [!!e.closest(".dh-lib-ui"),style.fontFamily,style.fontSize,style.lineHeight];
  }),[true,"system-ui, sans-serif","14px","20.3px"]);
  assert.equal(await toggle.isEnabled(),true);
  assert.equal(await panel.getByRole("treegrid").count(),0);
  assert.equal(await panel.locator(".notify-disabled-screen").isVisible(),true);
  assert.equal(await toggle.evaluate(e=>e.getBoundingClientRect().height>=36),true);
  await toggle.click();
  await page.locator("dialog.dh-lib-ui-dialog").waitFor();
  await page.locator("dialog.dh-lib-ui-dialog .dh-lib-ui-button").first().click();
  assert.equal(await toggle.textContent(),"Включить");
  await messages.click();
  await messageEnable.click();
  assert.equal(await page.locator("dialog").getByText("Включить диспетчер уведомлений?",{exact:true}).isVisible(),true);
  await page.locator("dialog.dh-lib-ui-dialog .dh-lib-ui-primary").click();
  await viewer.getByText("Нет записей").waitFor();
  await settings.click();
  await panel.locator(".dh-lib-ui-explorer-tools").getByRole("button",{name:"Добавить получателя",exact:true}).waitFor();
  await until(async()=>await toggle.textContent()==="Выключить");
  await page.locator(".dh-lib-journal-toast-message").getByText("Диспетчер уведомлений включён",{exact:true}).waitFor();
  await page.locator(".dh-lib-journal-toast-message").getByText("Мониторинг интернета не настроен",{exact:true}).waitFor();
  async function dismissToasts(){
    const close=page.locator(".dh-lib-journal-toast-close");
    while(await close.count())await close.first().click();
  }
  await dismissToasts();
  await parameter("toast").click();
  await page.locator("#toast-settings").waitFor({state:"visible"});
  assert.equal(await summary.isVisible(),false);
  await parameter("history").click();
  const maxRecords=page.getByLabel("Максимум записей",{exact:true});
  const days=page.getByLabel("Глубина хранения (дней)",{exact:true});
  const limitDays=page.getByLabel("Ограничивать глубину хранения",{exact:true});
  const limitCount=page.getByLabel("Ограничивать количество записей",{exact:true});
  assert.equal(await maxRecords.inputValue(),"10000");
  assert.equal(await days.inputValue(),"90");
  assert.equal(await page.locator("#history-vacuum").isEnabled(),true);
  assert.match(await page.locator(".notify-parameter").textContent(),/Не удаляет сохранённые сообщения/);
  await parameter("internet").click();
  assert.equal(await page.locator("#internet-discovery").textContent(),"Не обнаружено");
  assert.equal(await page.getByRole("link",{name:"DH Internet App",exact:true}).getAttribute("href"),"https://github.com/DigitalHouses/home-assistant-apps/tree/main/digitalhouses_internet_app");
  await parameter("history").click();
  await until(()=>page.locator("#history-vacuum").isEnabled());
  await maxRecords.fill("9999");
  await limitDays.uncheck();
  assert.equal(await days.isVisible(),false);
  assert.equal(await limitCount.isDisabled(),true);
  await limitDays.check();
  await limitCount.uncheck();
  assert.equal(await maxRecords.isVisible(),false);
  assert.equal(await limitDays.isDisabled(),true);
  await limitCount.check();
  assert.equal(await maxRecords.inputValue(),"9999");
  assert.equal(await days.inputValue(),"90");
  await days.fill("91");
  await page.locator("#notifications-save").click();
  await until(()=>page.locator("#history-vacuum").isEnabled());
  await page.locator(".dh-lib-journal-toast-message").getByText("Настройки сохранены",{exact:true}).waitFor();
  await dismissToasts();
  await page.locator("#history-vacuum").click();
  await page.locator("dialog.dh-lib-ui-dialog .dh-lib-ui-primary").click();
  await until(async()=>(await page.locator("#history-vacuum-result").textContent()).includes("После"));
  await page.locator(".dh-lib-journal-toast-message").getByText(/^VACUUM: размер до \d+\.\d{2} (KB|MB), после \d+\.\d{2} (KB|MB)$/).waitFor();
  assert.match(await page.locator("#history-vacuum-result").textContent(),/\d+\.\d{2} (KB|MB)/);
  await dismissToasts();
  const historyCfg=await page.evaluate(async()=>(await (await fetch("./api/state")).json()).notifications.config);
  assert.equal(historyCfg.history_max_records,9999);
  assert.equal(historyCfg.history_retention_days,91);
  const tree=panel.getByRole("treegrid");
  assert.equal(await tree.evaluate(e=>e.classList.contains("dh-lib-ui-tree-grid")),true);
  const group=tree.locator('[data-dh-lib-ui-tree-id="default"]');
  await group.waitFor();
  await group.click();
  assert.equal(await group.count(),1);
  assert.equal(await tree.locator('[aria-level="1"]').count(),1);
  const root=tree.locator('[data-dh-lib-ui-tree-id="dh_notify_app"]');
  assert.equal(await root.locator(".dh-lib-ui-tree-label").textContent(),"dh_notify_app");
  assert.equal(await tree.locator('[aria-level="2"]').count(),2);
  assert.equal(await group.getAttribute("aria-level"),"2");
  assert.match(await group.textContent(),/Группа по умолчанию/);
  assert.match(await group.textContent(),/Группа уведомлений/);
  assert.equal(await panel.locator("table,[role=tree],[role=grid]").count(),0);
  assert.equal(await panel.locator(".notify-recipient").count(),0);
  assert.equal(await panel.locator(".dh-lib-ui-split-view").count(),1);
  assert.equal(await panel.locator(".dh-lib-ui-explorer").count(),1);
  assert.equal(await panel.locator(".dh-lib-ui-editor-area").count(),1);
  const split=panel.locator(".dh-lib-ui-split-view");
  const sep=split.locator(".dh-lib-ui-split-separator");
  assert.equal(await split.evaluate(e=>{
    const l=e.querySelector(".dh-lib-ui-split-left").getBoundingClientRect(),r=e.querySelector(".dh-lib-ui-split-right").getBoundingClientRect();
    return l.right<r.left&&Math.abs(l.top-r.top)<2&&l.width+r.width>1000;
  }),true);
  async function fullWorkspace(){
    return split.evaluate(e=>{
      const r=e.getBoundingClientRect(),panel=document.getElementById("notification-settings").getBoundingClientRect();
      const chrome=document.getElementById("chrome").getBoundingClientRect();
      const ok=Math.abs(panel.top-chrome.bottom)<3&&panel.width>=innerWidth-2&&
        Math.abs(panel.bottom-innerHeight)<3&&Math.abs(r.bottom-panel.bottom)<12&&
        r.width>=innerWidth-24&&r.height>innerHeight-(innerWidth<=640?300:200)&&document.documentElement.scrollHeight<=innerHeight+2;
      return {ok,r:r.toJSON(),panel:panel.toJSON(),chrome:chrome.toJSON(),viewport:[innerWidth,innerHeight],scrollHeight:document.documentElement.scrollHeight};
    });
  }
  {const g=await fullWorkspace();assert.equal(g.ok,true,JSON.stringify(g));}
  await page.setViewportSize({width:1600,height:1200});
  {const g=await fullWorkspace();assert.equal(g.ok,true,JSON.stringify(g));}
  assert.ok(await split.evaluate(e=>e.getBoundingClientRect().height>900));
  await page.setViewportSize({width:1280,height:800});
  {const g=await fullWorkspace();assert.equal(g.ok,true,JSON.stringify(g));}
  const widthBefore=Number(await sep.getAttribute("aria-valuenow"));
  await sep.focus();await sep.press("ArrowRight");
  assert.equal(Number(await sep.getAttribute("aria-valuenow")),widthBefore+10);
  await group.click({button:"right"});
  await page.getByRole("menuitem",{name:"Добавить получателя",exact:true}).click();
  await page.locator('[data-dh-lib-ui-entity="notify.telegram"]').click();
  await page.locator("dialog .dh-lib-ui-primary").click();
  const editor=panel.locator(".notify-recipient");
  const recommendation=editor.locator("[data-rate-recommended]");
  const recommendationReason=editor.locator("[data-rate-reason]");
  assert.equal(await editor.getByLabel("Сообщений в минуту",{exact:true}).inputValue(),"15");
  assert.equal(await recommendation.textContent(),"Рекомендуется: 15");
  assert.match(await recommendationReason.textContent(),/20\/мин/);
  await editor.getByLabel("Заметка (необязательно)").fill("Telegram for owners");
  await panel.locator(".dh-lib-ui-explorer-tools").getByRole("button",{name:"Добавить получателя",exact:true}).click();
  await page.getByRole("menuitem",{name:"Добавить постоянное уведомление HA",exact:true}).click();
  await parameter("internet").click();
  assert.equal(await page.locator("#internet-discovery").textContent(),"Не обнаружено");
  let fakeDiscovery=true,cacheFailed=false;
  await page.route("**/api/state",async route=>{
    const response=await route.fetch(),data=await response.json(),c=data.notifications.runtime??data.notifications;
    if(fakeDiscovery)c.catalog.push({entity_id:"binary_sensor.renamed_internet",key:"d".repeat(32),name:"Internet",integration:"mqtt",state:"on",dh_internet:true});
    if(cacheFailed){
      c.catalog=[];c.catalog_fresh=false;data.ha_ready=false;
      data.ha_status.ha_ready=false;data.ha_status.cache_ready=false;
      data.ha_status.resources.areas={fresh:false,error:"Resource timeout"};
      data.ha_status.retry_in=20;
    }
    await route.fulfill({response,json:data});
  });
  await page.getByRole("button",{name:"Обновить данные"}).click();
  await until(async()=>await page.locator("#internet-discovery").textContent()==="Обнаружено");
  await page.locator("#internet-use-dh").click();
  assert.equal(await page.locator("#internet-source").textContent(),"binary_sensor.renamed_internet");
  assert.match(await page.locator("#internet-state").textContent(),/Доступен/);
  cacheFailed=true;
  await page.getByRole("button",{name:"Обновить данные"}).click();
  await until(()=>panel.getByRole("button",{name:"Выбрать",exact:true}).isDisabled());
  assert.equal(await page.locator("#internet-source").textContent(),"binary_sensor.renamed_internet");
  assert.equal(await page.locator(".dh-lib-ui-ha-field-dot").isVisible(),false);
  assert.match(await page.locator(".dh-lib-ui-ha-field-message").textContent(),/Кеш Home Assistant недоступен/);
  await page.getByRole("button",{name:/^Статус/}).click();
  const retry=page.getByRole("button",{name:"Подключить",exact:true});
  await retry.waitFor({state:"visible"});
  assert.equal(await retry.isEnabled(),true);
  // Actual Ingress command (not a mocked API response).
  const requested=page.waitForRequest(r=>r.method()==="POST"&&r.url().endsWith("/api/command")&&r.postDataJSON().topic==="internal/ha/retry");
  await retry.click();
  const req=await requested;assert.deepEqual(req.postDataJSON().payload,{});
  assert.equal((await req.response()).ok(),true);
  cacheFailed=false;
  await settings.click();
  await page.getByRole("button",{name:"Обновить данные"}).click();
  await until(()=>panel.getByRole("button",{name:"Выбрать",exact:true}).isEnabled());
  assert.equal(await page.locator("#internet-source").textContent(),"binary_sensor.renamed_internet");
  assert.equal(await page.locator(".dh-lib-ui-ha-field-dot").isVisible(),true);
  fakeDiscovery=false;
  await page.unroute("**/api/state");
  await panel.getByRole("button",{name:"Выбрать",exact:true}).click();
  await page.locator('[data-dh-lib-ui-entity="binary_sensor.internet"]').click();
  await page.locator("dialog .dh-lib-ui-primary").click();
  const tg=tree.locator('[aria-level="3"]').filter({hasText:"notify.telegram"});
  await tg.click();
  const local=tree.locator('[aria-level="3"]').filter({hasText:"persistent_notification.create"});
  assert.equal(await tree.locator('[data-dh-lib-ui-tree-id^="recipient:"]').count(),2);
  const rowIcon=row=>row.locator(".dh-lib-ui-tree-icon svg").getAttribute("data-notify-icon");
  const rowPath=row=>row.locator(".dh-lib-ui-tree-icon svg path").getAttribute("d");
  assert.equal(await rowIcon(group),"folder");assert.equal(await rowIcon(tg),"send");assert.equal(await rowIcon(local),"bell");
  const distinctPaths=new Set([await rowPath(group),await rowPath(tg),await rowPath(local)]);
  assert.equal(await page.evaluate(()=>{try{DHLibUI.createIcon("send");return false}catch{return true}}),true);
  const originalRow=await tg.elementHandle();
  const originalNote=await editor.getByLabel("Заметка (необязательно)").inputValue();
  let simulatedPlatform="smtp",matching=true,fresh=true;
  await page.route("**/api/state",async route=>{
    const response=await route.fetch(),data=await response.json(),c=data.notifications.runtime;
    if(c){const entry=c.catalog.find(x=>x.entity_id==="notify.telegram");if(entry){entry.integration=simulatedPlatform;if(!matching)entry.key="f".repeat(32)}c.catalog_fresh=fresh;}
    await route.fulfill({response,json:data});
  });
  for(const [platform,name,recommendedRate] of [["smtp","mail",5],["file","fileText",60],["mobile_app","smartphone",10],["mqtt","network",60],["rest","globe",10],["notify","messageSquare",10],["constructor","messageSquare",10],["telegram_bot","send",15]]){
    simulatedPlatform=platform;await page.getByRole("button",{name:"Обновить данные"}).click();
    await until(async()=>await rowIcon(tg)===name);distinctPaths.add(await rowPath(tg));
    await until(async()=>await recommendation.textContent()==="Рекомендуется: "+recommendedRate);
    assert.ok((await recommendationReason.textContent()).length>20);
    assert.equal(await editor.getByLabel("Сообщений в минуту",{exact:true}).inputValue(),"15");
    assert.equal(await tg.getAttribute("aria-selected"),"true");assert.equal(await editor.getByLabel("Заметка (необязательно)").inputValue(),originalNote);
    assert.equal(await originalRow.evaluate(e=>e.isConnected),true);
    assert.equal(await tg.locator(".dh-lib-ui-tree-icon svg path").evaluate(e=>e.getTotalLength()>0&&getComputedStyle(e).stroke!=="none"),true);
  }
  assert.equal(distinctPaths.size,9);
  const initialRate=editor.getByLabel("Сообщений в минуту",{exact:true});
  assert.equal(await initialRate.inputValue(),"15");
  matching=false;await page.getByRole("button",{name:"Обновить данные"}).click();await until(async()=>await rowIcon(tg)==="messageSquare");
  matching=true;fresh=false;await page.getByRole("button",{name:"Обновить данные"}).click();await until(async()=>await rowIcon(tg)==="messageSquare");
  await until(async()=>await recommendation.textContent()==="Рекомендуется: 10");
  await page.unroute("**/api/state");await page.getByRole("button",{name:"Обновить данные"}).click();await until(async()=>await rowIcon(tg)==="send");
  await until(async()=>await recommendation.textContent()==="Рекомендуется: 15");
  const identities=await tree.locator('[data-dh-lib-ui-tree-id^="recipient:"]').evaluateAll(rows=>rows.map(row=>row.dataset.dhLibUiTreeId));
  assert.equal(new Set(identities).size,2);
  assert.equal(await tree.getByRole("columnheader",{name:"Статус"}).count(),1);
  assert.equal(await tree.getByRole("columnheader",{name:"В очереди"}).count(),1);
  assert.equal(await tg.getAttribute("aria-selected"),"true");
  assert.equal(await editor.count(),1);
  assert.equal(await editor.evaluate(e=>!!e.closest(".dh-lib-ui-editor-area")),true);
  assert.equal(await tree.evaluate(e=>!!e.closest(".dh-lib-ui-explorer")),true);
  assert.equal(await panel.locator(".notify-general").count(),0);
  assert.match(await editor.textContent(),/notify.telegram[\s\S]*Telegram/);
  const internet=editor.getByLabel("Требуется интернет",{exact:true});
  const consolidate=editor.getByLabel("Консолидировать очередь",{exact:true});
  assert.equal(await consolidate.isVisible(),true);
  async function aligned(){
    return editor.locator(".notify-recipient-fields").evaluate(form=>{
      const fields=[...form.querySelectorAll(".notify-field:not([hidden])")];
      const a=fields.map(x=>({label:x.firstElementChild.getBoundingClientRect(),control:x.lastElementChild.getBoundingClientRect(),row:x.getBoundingClientRect()}));
      return fields[0].querySelector('input[type=checkbox]')!==null
        &&fields[1].querySelector('input[type=checkbox]')!==null
        &&fields[2].querySelector("select")!==null
        &&a.every(x=>Math.abs(x.label.left-a[0].label.left)<1&&Math.abs(x.control.left-a[0].control.left)<1)
        &&a.every((x,i)=>i===0||x.row.top>=a[i-1].row.bottom);
    });
  }
  assert.equal(await aligned(),true);
  assert.equal(await editor.locator(".notify-field").first().textContent(),"Включено");
  assert.equal(await editor.locator(".notify-field").nth(1).textContent(),"Добавлять дату и время");
  await internet.uncheck();
  assert.equal(await consolidate.isVisible(),false);
  await internet.check();
  assert.equal(await consolidate.isVisible(),true);
  assert.equal(await consolidate.isChecked(),false);
  await consolidate.check();
  assert.equal(await editor.getByLabel("Заметка (необязательно)").inputValue(),"Telegram for owners");
  assert.equal(await tg.locator(".dh-lib-ui-tree-label").textContent(),"Telegram for owners");
  await local.click();
  assert.equal(await editor.count(),1);
  assert.match(await editor.textContent(),/persistent_notification.create[\s\S]*Home Assistant/);
  assert.equal(await editor.getByLabel("Консолидировать очередь",{exact:true}).isVisible(),false);
  await editor.getByLabel("Заметка (необязательно)").fill("Local log");
  const rate=editor.getByLabel("Сообщений в минуту",{exact:true});
  const limited=editor.getByLabel("Ограничивать количество сообщений в минуту",{exact:true});
  assert.equal(await rate.inputValue(),"60");
  assert.equal(await recommendation.textContent(),"Рекомендуется: 60");
  assert.equal(await limited.isChecked(),true);
  await rate.fill("17");
  await limited.uncheck();
  assert.equal(await rate.isVisible(),false);
  assert.equal(await recommendation.isVisible(),true);
  assert.equal(await recommendationReason.isVisible(),true);
  await limited.check();
  assert.equal(await rate.isVisible(),true);
  assert.equal(await rate.inputValue(),"17");
  await rate.fill("0");
  assert.equal(await panel.locator("#notifications-save").isDisabled(),true);
  await rate.fill("17");
  await limited.uncheck();
  assert.equal(await rate.isVisible(),false);
  await tg.click();
  assert.equal(await editor.getByLabel("Заметка (необязательно)").inputValue(),"Telegram for owners");
  assert.equal(await limited.isChecked(),true);
  assert.equal(await rate.inputValue(),"15");
  await rate.fill("30");
  assert.equal(await recommendation.textContent(),"Рекомендуется: 15");
  await local.click();
  assert.equal(await limited.isChecked(),false);
  await limited.check();
  assert.equal(await rate.inputValue(),"17");
  await limited.uncheck();
  await tg.click();
  assert.equal(await rate.inputValue(),"30");
  assert.equal(await panel.getByRole("button",{name:"Тест всем"}).isDisabled(),true);
  await panel.locator("#notifications-save").click();
  await until(()=>panel.locator("[data-test]").first().isEnabled());
  await page.locator(".dh-lib-journal-toast-message").getByText("Добавлено получателей: 2",{exact:true}).waitFor();
  await page.locator(".dh-lib-journal-toast-message").getByText("Интернет доступен",{exact:true}).waitFor();
  await dismissToasts();
  await page.addLocatorHandler(page.locator(".dh-lib-journal-toast-close").first(),async()=>{await dismissToasts()});
  assert.equal(await tg.getAttribute("aria-selected"),"true");
  await panel.getByRole("button",{name:"Тест всем"}).click();
  await until(async()=>{const t=await panel.locator("#notification-test-result").textContent();return t.includes("notify.telegram — Отправлено")&&t.includes("persistent_notification.create — Отправлено")});
  await messages.click();
  const liveRows=viewer.locator("#rows .entry");
  await liveRows.first().waitFor();
  const count=await liveRows.count();
  const accepted=await page.evaluate(async()=>{
    const response=await fetch("./api/command",{
      method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({topic:"internal/notifications/test",payload:{key:null}})
    });
    return response.ok;
  });
  assert.equal(accepted,true);
  await until(async()=>await liveRows.count()>count);
  await settings.click();
  // Unsaved input survives the existing 3 s polling cycle.
  assert.equal(await editor.getByLabel("Название дома (необязательно)").count(),0);
  const note=editor.getByLabel("Заметка (необязательно)");
  await panel.getByRole("combobox",{name:"Формат сообщения"}).first().selectOption("single_line");
  await panel.getByLabel("Добавлять дату и время").first().uncheck();
  await parameter("integration").click();
  assert.equal(await panel.locator(".notify-yaml").count(),2);
  assert.match(await panel.locator(".notify-yaml").first().textContent(),/event: dh_notify[\s\S]*group_id: default/);
  assert.equal(await panel.getByRole("button",{name:"Скопировать YAML",exact:true}).count(),2);
  await tg.click();
  await note.fill("Telegram updated");
  // Rejecting discard leaves both the current draft and selected editor intact.
  await page.getByRole("link",{name:"LOG",exact:true}).click();
  const discard=page.locator("dialog.dh-lib-ui-dialog");
  await discard.waitFor();
  assert.match(await discard.textContent(),/несохранённые настройки/);
  await discard.locator(".dh-lib-ui-button").first().click();
  assert.equal(await note.inputValue(),"Telegram updated");
  assert.equal(await tg.getAttribute("aria-selected"),"true");
  await toggle.click();
  await discard.waitFor();
  await discard.locator(".dh-lib-ui-button").first().click();
  assert.equal(await note.inputValue(),"Telegram updated");
  await note.focus();
  const activeInput=await note.elementHandle();
  await page.waitForResponse(response => response.url().endsWith("/api/state") && response.ok());
  assert.equal(await activeInput.evaluate(e=>e===document.activeElement&&e.value==="Telegram updated"),true);
  const collapseAll=panel.getByRole("button",{name:"Свернуть всё",exact:true});
  const expandAll=panel.getByRole("button",{name:"Развернуть всё",exact:true});
  const params=tree.locator('[data-dh-lib-ui-tree-id="parameters"]');
  for(let i=0;i<2;i++){
    await collapseAll.click();
    assert.equal(await root.getAttribute("aria-expanded"),"true");
    assert.equal(await group.getAttribute("aria-expanded"),"false");
    assert.equal(await params.getAttribute("aria-expanded"),"false");
    assert.equal(await tg.count(),0);
    assert.equal(await note.inputValue(),"Telegram updated");
    await group.locator(".dh-lib-ui-tree-toggle").click();
    assert.equal(await tg.getAttribute("aria-selected"),"true");
    await params.press("ArrowRight");
    assert.equal(await parameter("history").count(),1);
    await collapseAll.click();
    await expandAll.click();
    assert.equal(await group.getAttribute("aria-expanded"),"true");
    assert.equal(await params.getAttribute("aria-expanded"),"true");
    assert.equal(await tg.getAttribute("aria-selected"),"true");
  }
  assert.equal(await activeInput.evaluate(e=>e.isConnected&&e.value==="Telegram updated"),true);
  await collapseAll.click();
  assert.equal(await group.getAttribute("aria-expanded"),"false");
  await Promise.all([
    page.waitForResponse(response=>response.url().endsWith("/api/state")&&response.ok()),
    page.getByRole("button",{name:"Обновить данные"}).click()
  ]);
  assert.equal(await group.getAttribute("aria-expanded"),"false");
  await panel.locator("#notifications-save").click();
  await until(()=>panel.getByRole("button",{name:"Тест всем"}).isEnabled());
  assert.equal(await group.getAttribute("aria-expanded"),"false");
  assert.equal(await activeInput.evaluate(e=>e.isConnected&&e.value==="Telegram updated"),true);
  await group.locator(".dh-lib-ui-tree-toggle").click();
  assert.equal(await tg.getAttribute("aria-selected"),"true");
  assert.deepEqual(await tree.locator('[data-dh-lib-ui-tree-id^="recipient:"]').evaluateAll(rows=>rows.map(row=>row.dataset.dhLibUiTreeId)),identities);
  const persisted=await page.evaluate(async()=>(await (await fetch("./api/state")).json()).notifications.config);
  assert.equal(persisted.recipients[0].layout,"single_line");
  assert.equal(persisted.recipients[0].include_time,false);
  assert.equal(persisted.recipients[0].home,"");
  assert.equal(persisted.recipients[1].layout,"multiline");
  assert.equal(persisted.recipients[0].note,"Telegram updated");
  assert.equal(persisted.recipients[1].note,"Local log");
  assert.equal(persisted.recipients[1].consolidate,false);
  assert.equal(persisted.recipients[0].messages_per_minute,30);
  assert.equal(persisted.recipients[1].messages_per_minute,0);
  // A different authenticated session changes settings while this draft is dirty.
  await note.fill("local unsaved edit");
  const state=(await (await page.request.get(appUrl+"api/state")).json()).notifications;
  const newer=structuredClone(state.config);newer.recipients[0].note="remote edit";
  const remote=await page.request.post(appUrl+"api/command",{data:{topic:"internal/notifications/config",payload:{config:newer,revision:state.config_revision}}});
  assert.equal(remote.ok(),true);
  await page.getByRole("button",{name:"Обновить данные"}).click();
  const conflict=page.locator("#notifications-conflict-reload");
  await conflict.waitFor({state:"visible"});
  assert.equal(await note.inputValue(),"local unsaved edit");
  assert.equal(await panel.locator("#notifications-save").isDisabled(),true);
  await conflict.click();await page.locator("dialog.dh-lib-ui-dialog .dh-lib-ui-primary").click();
  await until(async()=>await note.inputValue()==="remote edit");
  await note.fill("Telegram updated");await panel.locator("#notifications-save").click();
  await until(()=>panel.getByRole("button",{name:"Тест всем"}).isEnabled());
  const language=page.locator(".dh-lib-ui-language");
  await language.selectOption("en");
  await until(async()=>(await (await page.request.get(appUrl+"api/state")).json()).notification_language==="en");
  await panel.getByRole("button",{name:"Collapse all",exact:true}).click();
  assert.equal(await root.getAttribute("aria-expanded"),"true");
  await panel.getByRole("button",{name:"Expand all",exact:true}).click();
  assert.equal(await tg.getAttribute("aria-selected"),"true");
  assert.match(await group.textContent(),/Default group/);
  assert.match(await group.textContent(),/Notification group/);
  assert.equal(await aligned(),true);
  assert.equal(await editor.locator(".notify-field").first().textContent(),"Enabled");
  assert.equal(await editor.locator(".notify-field").nth(1).textContent(),"Add date and time");
  assert.equal(await tg.getAttribute("aria-selected"),"true");
  assert.equal(await editor.getByLabel("House name (optional)").count(),0);
  assert.equal(await editor.getByLabel("Note (optional)").inputValue(),"Telegram updated");
  assert.equal(await editor.getByLabel("Limit messages per minute",{exact:true}).isChecked(),true);
  assert.equal(await editor.getByLabel("Messages per minute",{exact:true}).inputValue(),"30");
  assert.equal(await recommendation.textContent(),"Recommended: 15");
  assert.match(await recommendationReason.textContent(),/Group limit: 20\/min/);
  const theme=page.locator(".dh-lib-ui-theme-select");
  await page.emulateMedia({colorScheme:"dark"});
  for(const mode of ["light","dark","auto"]){
    await theme.selectOption(mode);
    assert.deepEqual(await tree.evaluate(e=>[
      document.documentElement.dataset.dhLibUiTheme,getComputedStyle(e).colorScheme
    ]),[mode,mode==="light"?"light":"dark"]);
  }
  await language.selectOption("ru");
  await page.setViewportSize({width:390,height:844});
  {const g=await fullWorkspace();assert.equal(g.ok,true,JSON.stringify(g));}
  assert.equal(await split.evaluate(e=>{
    const l=e.querySelector(".dh-lib-ui-split-left").getBoundingClientRect(),r=e.querySelector(".dh-lib-ui-split-right").getBoundingClientRect();
    return l.bottom<=r.top+2&&Math.abs(l.left-r.left)<2;
  }),true);
  assert.equal(await panel.evaluate(e=>e.scrollWidth<=e.clientWidth+2),true);
  assert.equal(await aligned(),true);
  const scroll=await tree.evaluate(e=>{e.scrollLeft=80;return e.scrollLeft});
  assert.ok(scroll>0);
  await Promise.all([
    page.waitForResponse(response=>response.url().endsWith("/api/state")&&response.ok()),
    page.getByRole("button",{name:"Обновить данные"}).click()
  ]);
  assert.equal(await tree.evaluate(e=>e.scrollLeft),scroll);
  await local.click();
  assert.equal(await limited.isChecked(),false);
  assert.equal(await rate.isVisible(),false);
  await editor.getByRole("button",{name:"Удалить",exact:true}).click();
  assert.equal(await local.count(),0);
  assert.equal(await tg.getAttribute("aria-selected"),"true");
  await panel.locator(".dh-lib-ui-explorer-tools").getByRole("button",{name:"Добавить получателя",exact:true}).click();
  await page.getByRole("menuitem",{name:"Добавить постоянное уведомление HA",exact:true}).click();
  assert.equal(await local.count(),1);
  assert.equal(await tg.getAttribute("aria-selected"),"true");
  await panel.locator("#notifications-save").click();
  await until(()=>panel.getByRole("button",{name:"Тест всем"}).isEnabled());
  await toggle.click();
  await until(async()=>(await panel.textContent()).includes("не запущен"));
  assert.equal(await panel.locator(".notify-recipient").count(),0);
  assert.equal(await toggle.textContent(),"Включить");
  assert.equal(await panel.getByRole("treegrid").count(),0);
  await page.reload();
  await page.locator("#messages-enable").waitFor();
  assert.equal(await frameElement.count(),0);
  await page.getByRole("button",{name:"Просмотреть историю",exact:true}).click();
  const row=viewer.locator("#rows .entry").first();
  await row.waitFor({state:"visible"});
  assert.equal(await messages.getAttribute("aria-current"),"page");
  assert.match(await row.textContent(),/Notification delivery test/);
  await settings.click();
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
  await page.unroute("**/api/state");
  await messages.click();
  await page.locator("#messages-enable").waitFor();
  await page.getByRole("button",{name:"Просмотреть историю",exact:true}).click();
  await row.waitFor({state:"visible"});
  assert.match(await row.textContent(),/Notification delivery test/);
  assert.equal(await row.evaluate(e=>e.children.length),4);
  assert.match(await row.locator(".viewer-time").textContent(),/^[0-9]{2}\/[0-9]{2}\/[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}$/);
  assert.equal(await row.locator(".viewer-state").textContent(),"✅");
  assert.equal(await viewer.locator("#column-time").isVisible(),true);
  assert.equal(await viewer.locator("#column-state").isVisible(),true);
  assert.equal(await viewer.locator("#rows").getAttribute("data-wrap-messages"),"true");
  assert.equal(await row.locator("details").getAttribute("open"),null);
  assert.equal(await viewer.locator("#column-details").textContent(),"Подробности");
  assert.equal(await viewer.locator("#clear").count(),0);
  await row.locator("summary").click();
  await until(async()=>(await row.locator(".viewer-tone-success").count())===2);
  assert.match(await row.locator("pre").textContent(),/notify.telegram: Отправлено/);
  assert.match(await row.locator("pre").textContent(),/persistent_notification.create: Отправлено/);
  assert.equal(await row.locator(".viewer-tone-success").count(),2);
  assert.doesNotMatch(await row.locator("pre").textContent(),/Notification delivery test/);
  await viewer.getByRole("searchbox").fill("never-existing-notification");
  await until(async()=>await viewer.locator("#rows .entry").count()===0);
  await theme.selectOption("light");
  assert.equal(await viewer.locator("html").getAttribute("data-dh-lib-ui-theme"),"light");
  assert.equal(await viewer.getByRole("searchbox").inputValue(),"never-existing-notification");
  await language.selectOption("en");
  await viewer.getByRole("searchbox",{name:"Search",exact:true}).waitFor();
  assert.equal(await viewer.locator("html").getAttribute("lang"),"en");
  await viewer.getByRole("searchbox").fill("");
  await row.waitFor({state:"visible"});
  assert.equal(await viewer.locator("#export").isEnabled(),true);
  const delivery=viewer.getByRole("combobox",{name:"Delivery",exact:true});
  await delivery.selectOption("cancelled");
  await viewer.getByText(/No matches on this page/).waitFor();
  await delivery.selectOption("sent");
  await row.waitFor({state:"visible"});
  await language.selectOption("ru");
  await viewer.getByRole("searchbox",{name:"Поиск",exact:true}).waitFor();

  const log=page.getByRole("link",{name:"LOG",exact:true});
  assert.match(await log.getAttribute("href"),/log\?lang=ru&theme=light&ui=1/);
  await log.click();
  await page.waitForURL("**/log?*");
  await page.locator("#dh-lib-journal-close").click();
  await page.locator("#messages-enable").waitFor();
  await page.getByRole("button",{name:"Просмотреть историю",exact:true}).click();
  await row.waitFor({state:"visible"});

  await page.goto(new URL("messages?lang=ru&theme=light",appUrl).href);
  await page.locator("#dh-lib-journal-close").waitFor({state:"visible"});
  assert.equal(await page.locator("#heading").isVisible(),true);
  await page.locator("#dh-lib-journal-close").click();
  await page.locator("#messages-enable").waitFor();
  await page.getByRole("button",{name:"Просмотреть историю",exact:true}).click();
  await row.waitFor({state:"visible"});
  assert.deepEqual(errors,[]);
  console.log("Notifications browser: Messages landing, Settings TreeTable and save, Status, LOG, locale, theme and mobile PASS");
 }finally{if(browser)await browser.close();child.stdin.end()}
})().catch(e=>{console.error(e);process.exitCode=1});
