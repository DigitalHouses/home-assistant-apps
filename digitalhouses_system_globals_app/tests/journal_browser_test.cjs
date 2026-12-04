// Optional real Chromium acceptance test. Run with Node + Playwright installed.
// NODE_PATH may point to an isolated temporary Playwright installation.
const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const {spawn}=require("node:child_process");
const {createInterface}=require("node:readline");
const path=require("node:path");
const fs=require("node:fs/promises");
const dir=__dirname;
async function until(page,predicate,timeout=30000){
 const end=Date.now()+timeout;
 while(Date.now()<end){if(await page.evaluate(predicate))return;await new Promise(r=>setTimeout(r,50))}
 throw Error("Timed out: "+predicate.toString());
}
async function main(){
 const child=spawn("python3",[path.join(dir,"journal_browser_fixture.py")],{
  env:{...process.env,PYTHONPATH:path.join(dir,"../rootfs/app")},stdio:["pipe","pipe","inherit"]
 });
 const lines=createInterface({input:child.stdout})[Symbol.asyncIterator]();
 const command=async cmd=>{child.stdin.write(cmd+"\n");assert.equal((await lines.next()).value,"ok")};
 let browser;
 try{
  const port=(await lines.next()).value;assert.match(port,/^\d+$/);
  browser=await chromium.launch({headless:true,...(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH,args:["--no-sandbox"]}:{})});
  const page=await browser.newPage({viewport:{width:1440,height:900}});
  const errors=[];page.on("pageerror",e=>errors.push(e.message));
  const closePage=await browser.newPage({viewport:{width:390,height:844}});
  await closePage.goto("http://127.0.0.1:"+port+"/log");
  const close=closePage.locator("#dh-lib-journal-close");
  await close.waitFor({state:"visible"});
  assert.equal(await close.getAttribute("aria-label"),"Закрыть журнал");
  await closePage.locator("#language").selectOption("en");
  await until(closePage,()=>document.querySelector("#dh-lib-journal-close").getAttribute("aria-label")==="Close journal");
  await close.click();
  await closePage.waitForURL("http://127.0.0.1:"+port+"/");
  await closePage.close();
  console.log("PASS: LOG close link RU/EN and return to app on narrow viewport");
  const start=Date.now();
  await page.goto("http://127.0.0.1:"+port+"/log");
  await until(page,()=>document.querySelectorAll(".entry").length===3000);
  console.log("Initial 3000 rows, large detail payloads:",Date.now()-start,"ms");
  assert.match(await page.locator(".entry").first().innerText(),/v0\.1\.9/);
  assert.match(await page.locator(".entry").last().innerText(),/TEST-2999/);
  assert.equal(await page.locator("#count").innerText(),"3000 / 3000");
  await page.locator("#follow").uncheck();
  await page.locator("#rows").evaluate(e=>e.scrollTop=0);
  await page.locator("#search").fill("TEST-0001");
  assert.equal(await page.locator(".entry:visible").count(),1);
  await page.locator(".entry:visible summary").click();
  await until(page,()=>document.querySelector(".entry:not([hidden]) pre").textContent.includes("detail_0"));
  await page.locator("#search").fill("");
  await page.locator("#level").selectOption("warning");
  assert.equal(await page.locator(".entry:visible").count(),299);
  await page.locator("#level").selectOption("");
  await page.locator("#language").selectOption("en");
  await until(page,()=>document.querySelectorAll(".entry").length===3000&&document.querySelector(".entry").textContent.includes("APPLICATION START"));
  assert.match(await page.locator(".entry").last().innerText(),/awaiting probe/);
  const dl=page.waitForEvent("download");
  await page.locator("#export").click();
  const download=await dl;
  assert.match(download.suggestedFilename(),/^digitalhouses_system_globals_app_.*\.log$/);
  const text=await fs.readFile(await download.path(),"utf8");
  assert.equal(text.trimEnd().split("\n").length,3000);
  assert.match(text,/TEST-2999/);
  await command("append");
  await until(page,()=>document.querySelector(".entry:last-child").textContent.includes("NEW-ROW"));
  assert.equal(await page.locator(".entry").count(),3000);
  assert.match(await page.locator(".entry").first().innerText(),/TEST-0001/);
  await page.locator("#language").selectOption("ru");
  await until(page,()=>document.querySelectorAll(".entry").length===3000&&document.querySelector(".entry").textContent.includes("ожидание проверки"));
  const migration=await browser.newPage();
  await migration.addInitScript(()=>{if(!localStorage.getItem("dh-lib-ui-theme:digitalhouses_system_globals_app"))localStorage.setItem("dh-system-globals-ui-theme","light")});
  await migration.goto("http://127.0.0.1:"+port+"/");
  await until(migration,()=>document.querySelector(".dh-lib-ui-theme-select")?.value==="light");
  assert.equal(await migration.evaluate(()=>localStorage.getItem("dh-lib-ui-theme:digitalhouses_system_globals_app")),"light");
  assert.equal(await migration.evaluate(()=>localStorage.getItem("dh-system-globals-ui-theme")),null);
  await migration.close();
  const homeContext=await browser.newContext();
  const home=await homeContext.newPage();
  const homeErrors=[];home.on("pageerror",e=>homeErrors.push(e.message));
  await home.goto("http://127.0.0.1:"+port+"/");
  await until(home,()=>document.querySelector("#mode").textContent==="День");
  assert.equal(await home.locator("#day").getAttribute("aria-pressed"),"true");
  assert.equal(await home.locator("#gates").isVisible(),false);
  assert.equal(await home.locator("#lifecycle").count(),0);
  assert.equal(await home.locator("#feedback").isVisible(),false);
  assert.equal(await home.locator("#notification-settings").count(),0);
  assert.equal(await home.locator('a[href^="./messages"]').count(),0);
  const sent=[];
  home.on("request",r=>{if(r.method()==="POST"&&r.url().endsWith("/api/command"))sent.push(r.postDataJSON())});
  await home.locator("#night").click();
  const dialog=home.locator("dialog.dh-lib-ui-dialog");
  await dialog.waitFor({state:"visible"});
  assert.match(await dialog.innerText(),/Переключить систему в ночной режим/);
  assert.equal(sent.length,0);
  await dialog.getByRole("button",{name:"Отмена",exact:true}).click();
  await dialog.waitFor({state:"hidden"});
  assert.equal(sent.length,0);
  await home.locator("#night").click();
  await home.keyboard.press("Escape");
  await dialog.waitFor({state:"hidden"});
  assert.equal(sent.length,0);
  await home.locator("#night").click();
  await dialog.getByRole("button",{name:"Подтвердить",exact:true}).click();
  await until(home,()=>document.querySelector("#night").getAttribute("aria-pressed")==="true");
  assert.deepEqual(sent,[{topic:"DigitalHouses/Global/night_mode/set",payload:"on"}]);
  await home.getByLabel("Язык",{exact:true}).selectOption("en");
  await home.locator("#day").click();
  assert.match(await dialog.innerText(),/Switch the system to Day mode/);
  await dialog.getByRole("button",{name:"Confirm",exact:true}).click();
  await until(home,()=>document.querySelector("#day").getAttribute("aria-pressed")==="true");
  assert.deepEqual(sent,[{topic:"DigitalHouses/Global/night_mode/set",payload:"on"},{topic:"DigitalHouses/Global/night_mode/set",payload:"off"}]);
  await home.getByLabel("Language",{exact:true}).selectOption("ru");
  await home.locator('input[name="night_start"]').fill("21:30");
  await home.evaluate(()=>{window.originalShell=document.querySelector("#chrome header");window.originalForm=document.querySelector("#config");window.originalToast=document.querySelector("#toast-settings")});
  await home.getByRole("button",{name:/Статус/}).click();
  assert.equal(await home.locator("#gates").isVisible(),true);
  assert.equal(await home.locator("#lifecycle").count(),0);
  assert.match(await home.locator("#status-page").innerText(),/Home Assistant\s*OK/);
  assert.match(await home.locator("#status-page").innerText(),/MQTT\s*OK/);
  assert.match(await home.locator("#status-page").innerText(),/DH Sync\s*Неизвестно/);
  await home.getByLabel("Язык",{exact:true}).selectOption("en");
  assert.match(await home.locator("#status-page").innerText(),/No receipt acknowledgement/);
  await home.getByRole("button",{name:"Home",exact:true}).click();
  assert.match(await home.locator("#overview").innerText(),/Night starts/);
  assert.equal(await home.locator('input[name="night_start"]').inputValue(),"21:30");
  await home.getByLabel("Language",{exact:true}).selectOption("ru");
  await home.getByRole("button",{name:"Настройки",exact:true}).click();
  await home.locator(".dh-lib-ui-theme-select").selectOption("dark");
  assert.equal(await home.locator("html").getAttribute("data-dh-lib-ui-theme"),"dark");
  const dark=await home.locator("body").evaluate(e=>getComputedStyle(e).backgroundColor);
  await home.locator(".dh-lib-ui-theme-select").selectOption("light");
  const light=await home.locator("body").evaluate(e=>getComputedStyle(e).backgroundColor);
  assert.notEqual(dark,light);
  assert.equal(await home.locator("#app-settings").locator("select").count(),0);
  assert.equal(await home.locator(".dh-lib-ui-theme-picker + .dh-lib-ui-language-picker").count(),1);
  const logLink=home.locator(".dh-lib-ui-nav-log");
  const logPage=await home.context().newPage();
  logPage.on("pageerror",e=>homeErrors.push(e.message));
  for(const mode of ["light","dark","auto"]){
    await home.locator(".dh-lib-ui-theme-select").selectOption(mode);
    const href=await logLink.getAttribute("href");
    const url=new URL(href,home.url());
    assert.equal(url.searchParams.get("ui"),"1");
    assert.equal(url.searchParams.get("lang"),"ru");
    assert.equal(url.searchParams.get("theme"),mode);
    for(const colorScheme of (mode==="auto"?["light","dark"]:["light"])){
      await home.emulateMedia({colorScheme});
      await logPage.emulateMedia({colorScheme});
      await logPage.goto(url.href);
      await until(logPage,()=>document.querySelectorAll(".entry").length>0);
      assert.equal(await logPage.locator("#language").isVisible(),false);
      assert.equal(await logPage.locator("html").getAttribute("lang"),"ru");
      assert.equal(await logPage.locator("html").getAttribute("data-dh-lib-ui-theme"),mode);
      assert.equal(await logPage.locator("body").evaluate(e=>getComputedStyle(e).backgroundColor),await home.locator("body").evaluate(e=>getComputedStyle(e).backgroundColor));
    }
  }
  await home.locator(".dh-lib-ui-theme-select").selectOption("dark");
  await home.getByLabel("Язык",{exact:true}).selectOption("en");
  await logPage.goto(new URL(await logLink.getAttribute("href"),home.url()).href);
  await until(logPage,()=>document.querySelector("html").lang==="en");
  assert.equal(await logPage.locator("#language").isVisible(),false);
  await logPage.locator("#dh-lib-journal-close").click();
  await until(logPage,()=>document.querySelector(".dh-lib-ui-theme-select")?.value==="dark");
  assert.equal(await logPage.locator("html").getAttribute("lang"),"en");
  await logPage.reload();
  await until(logPage,()=>document.querySelector(".dh-lib-ui-theme-select")?.value==="dark");
  assert.equal(await logPage.locator("html").getAttribute("lang"),"en");
  await logPage.close();
  await home.getByLabel("Language",{exact:true}).selectOption("ru");
  await home.locator(".dh-lib-ui-theme-select").selectOption("light");

  assert.match(await home.locator("#app-settings").innerText(),/Asia\/Almaty/);
  await home.getByRole("button",{name:"Главная",exact:true}).click();
  assert.equal(await home.locator('input[name="night_start"]').inputValue(),"21:30");
  assert.equal(await home.locator(".mode-grid").evaluate(e=>getComputedStyle(e).gridTemplateColumns.split(" ").length),2);
  await home.setViewportSize({width:390,height:844});
  assert.equal(await home.locator(".mode-grid").evaluate(e=>getComputedStyle(e).gridTemplateColumns.split(" ").length),1);
  if(!await home.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))console.log("Overflow:",await home.evaluate(()=>[...document.querySelectorAll("body *")].filter(e=>e.getBoundingClientRect().right>innerWidth+1&&e.getBoundingClientRect().width>0).slice(0,8).map(e=>({tag:e.tagName,cls:e.className,right:e.getBoundingClientRect().right}))));
  assert.equal(await home.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  await home.setViewportSize({width:1440,height:900});

  // Wait until the initial notification baseline has been established.
  await home.waitForTimeout(500);
  await command("mode");
  await until(home,()=>document.querySelector(".dh-toast-stack").textContent.includes("Ночной режим включён"));
  await until(home,()=>document.querySelector("#mode").textContent==="Ночь");
  await home.waitForTimeout(3500);
  assert.equal(await home.locator('input[name="night_start"]').inputValue(),"21:30");
  assert.match(await home.locator(".dh-toast-stack").innerText(),/Ночной режим включён/);
  const toastNode=await home.locator(".dh-toast-stack").evaluate(e=>{window.originalNotification=e.firstElementChild;return !!window.originalNotification});
  assert.equal(toastNode,true);
  const notification=home.locator(".dh-lib-journal-toast").first();
  for(const mode of ["light","dark","auto"]){
    await home.locator(".dh-lib-ui-theme-select").selectOption(mode);
    for(const colorScheme of ["light","dark"]){
      await home.emulateMedia({colorScheme});
      const colors=await notification.evaluate(e=>({bg:getComputedStyle(e).backgroundColor,fg:getComputedStyle(e).color}));
      assert.deepEqual(colors,{bg:"rgb(191, 219, 254)",fg:"rgb(15, 23, 42)"});
      assert.equal(await notification.evaluate(e=>e===window.originalNotification),true);
    }
  }

  await home.getByLabel("Язык",{exact:true}).selectOption("en");
  assert.equal(await home.locator(".dh-toast-stack").evaluate(e=>e.firstElementChild===window.originalNotification),true);
  assert.match(await home.locator(".dh-toast-stack").innerText(),/Ночной режим включён/);
  await home.getByLabel("Language",{exact:true}).selectOption("ru");

  await command("offline");
  await until(home,()=>[...document.querySelectorAll(".dh-lib-ui-status-card")].some(n=>n.textContent.includes("MQTT")&&n.dataset.dhLibUiState==="error"));
  assert.equal(await home.evaluate(()=>window.originalShell===document.querySelector("#chrome header")&&window.originalForm===document.querySelector("#config")&&window.originalToast===document.querySelector("#toast-settings")),true);
  assert.equal(await home.locator('input[name="night_start"]').inputValue(),"21:30");
  await home.getByRole("button",{name:"Настройки",exact:true}).click();
  assert.match(await home.locator("#app-settings").innerText(),/Ошибка последней отправки/);
  assert.equal(await home.getByRole("button",{name:"Проверить версию"}).count(),0);
  assert.equal(await home.getByRole("button",{name:"Перезапустить"}).isDisabled(),false);
  assert.match(await home.locator(".dh-toast-stack").innerText(),/Ночной режим включён/);

  assert.deepEqual(homeErrors,[]);
  await home.close();
  console.log("PASS: toast survives live refresh; dirty form retained");
  await command("fail");
  await until(page,()=>document.querySelector("#clear").disabled&&document.querySelector("#export").disabled&&document.querySelectorAll(".entry").length===0);
  assert.equal(await page.locator(".entry").count(),0);
  assert.match(await page.locator("#status").innerText(),/SQLite недоступна/);
  assert.deepEqual(errors,[]);
  console.log("PASS: full 3000 rows, search, severity, lazy details, RU/EN, full .log, eviction, SQLite failure");
 }finally{
  if(browser)await browser.close();
  child.stdin.end("exit\n");
 }
}
main().catch(e=>{console.error(e);process.exitCode=1});
