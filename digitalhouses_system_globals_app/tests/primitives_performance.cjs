async function until(page,predicate,timeout=30000){
 const end=Date.now()+timeout;
 while(Date.now()<end){if(await page.evaluate(predicate))return;await new Promise(r=>setTimeout(r,50))}
 throw Error("Timed out: "+predicate.toString());
}
const {chromium}=require("playwright"),{spawn}=require("node:child_process"),{createInterface}=require("node:readline"),{once}=require("node:events"),path=require("node:path");
(async()=>{const dir=process.cwd(), child=spawn("python3",[path.join(dir,"tests/journal_browser_fixture.py")],{env:{...process.env,PYTHONPATH:path.join(dir,"rootfs/app")},stdio:["pipe","pipe","inherit"]}); let browser;try{
const port=(await createInterface({input:child.stdout})[Symbol.asyncIterator]().next()).value;
browser=await chromium.launch({headless:true,...(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH,args:["--no-sandbox"]}:{})});const page=await browser.newPage({viewport:{width:1280,height:720}});const cdp=await page.context().newCDPSession(page);await cdp.send("Performance.enable");await page.goto("http://127.0.0.1:"+port+"/");await until(page,()=>document.querySelector("#mode").textContent==="День");
async function sample(){await page.evaluate(()=>document.querySelectorAll("*").length);await cdp.send("HeapProfiler.collectGarbage");await page.waitForTimeout(50);await cdp.send("HeapProfiler.collectGarbage");const m=Object.fromEntries((await cdp.send("Performance.getMetrics")).metrics.map(x=>[x.name,x.value]));return {heap:m.JSHeapUsedSize,nodes:m.Nodes,listeners:m.JSEventListeners,task:m.TaskDuration,script:m.ScriptDuration,connected:await page.locator("*").count()}}
async function switches(n){for(let i=0;i<n;i++){for(const name of ["Настройки","Статус","Главная"])await page.getByRole("button",{name:name==="Статус"?/Статус/:name,exact:name!=="Статус"}).click()}}
await switches(3);const warm=await sample();await page.waitForTimeout(3200);const idle=await sample();await switches(10);const first=await sample();await switches(10);const second=await sample();console.log(JSON.stringify({warm,idle,first,second,idleTaskMs:(idle.task-warm.task)*1000,idleScriptMs:(idle.script-warm.script)*1000})); 
}finally{if(browser)await browser.close();child.stdin.end("exit\n");await once(child,"exit")}})().catch(e=>{console.error(e);process.exitCode=1});
