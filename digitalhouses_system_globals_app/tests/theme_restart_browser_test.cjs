async function until(page,predicate,timeout=30000){
 const end=Date.now()+timeout;
 while(Date.now()<end){if(await page.evaluate(predicate))return;await new Promise(r=>setTimeout(r,50))}
 throw Error("Timed out: "+predicate.toString());
}
// Run with the same isolated Playwright environment as journal_browser_test.cjs.
const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const {spawn}=require("node:child_process");
const {createInterface}=require("node:readline");
const {once}=require("node:events");
const path=require("node:path");
async function start(port=0){
  const child=spawn("python3",[path.join(__dirname,"journal_browser_fixture.py"),String(port)],{
    env:{...process.env,PYTHONPATH:path.join(__dirname,"../rootfs/app")},stdio:["pipe","pipe","inherit"]
  });
  const lines=createInterface({input:child.stdout})[Symbol.asyncIterator]();
  const number=(await lines.next()).value;assert.match(number,/^\d+$/);
  return {child,port:Number(number)};
}
async function stop(server){
  if(!server||server.child.exitCode!==null)return;
  const closed=once(server.child,"exit");server.child.stdin.end("exit\n");await closed;
}
async function main(){
  let server,browser;
  try{
    server=await start();browser=await chromium.launch({headless:true,...(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH,args:["--no-sandbox"]}:{})});
    const context=await browser.newContext(),page=await context.newPage();
    const url="http://127.0.0.1:"+server.port+"/";
    await page.goto(url);
    await page.locator(".dh-lib-ui-theme-select").selectOption("dark");
    await page.locator(".dh-lib-ui-language").selectOption("en");
    assert.equal(await page.locator("html").getAttribute("lang"),"en");
    const port=server.port;
    await stop(server);server=await start(port);
    await page.reload();
    await until(page,()=>document.querySelector(".dh-lib-ui-theme-select")?.value==="dark");
    assert.equal(await page.locator("html").getAttribute("lang"),"en");
    assert.equal(await page.locator("html").getAttribute("data-dh-lib-ui-theme"),"dark");
    await page.locator(".dh-lib-ui-theme-select").selectOption("auto");
    await page.locator(".dh-lib-ui-language").selectOption("ru");
    await stop(server);server=await start(port);
    await page.reload();
    await until(page,()=>document.querySelector(".dh-lib-ui-theme-select")?.value==="auto");
    assert.equal(await page.locator("html").getAttribute("lang"),"ru");
    assert.equal(await page.locator("html").getAttribute("data-dh-lib-ui-theme"),"auto");
    console.log("PASS: language and theme persist across two actual isolated backend process restarts");
  }finally{if(browser)await browser.close();await stop(server)}
}
main().catch(e=>{console.error(e);process.exitCode=1});
