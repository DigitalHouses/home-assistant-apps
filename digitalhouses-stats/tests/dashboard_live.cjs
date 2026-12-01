const {test}=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const vm=require("node:vm");

class Element {
  constructor(){this.children=[];this.style={};this.attrs={};this.events={};this.textContent="";this.parent=null;}
  append(...nodes){for(const node of nodes){node.parent=this;this.children.push(node)}}
  prepend(node){node.parent=this;this.children.unshift(node)}
  appendChild(node){this.append(node);return node}
  replaceChildren(){this.children=[]}
  showModal(){this.open=true}
  close(){this.open=false}
  insertCell(){const e=new Element();this.append(e);return e}
  setAttribute(k,v){this.attrs[k]=v}
  addEventListener(k,cb){this.events[k]=cb}
  insertAdjacentHTML(position,html){this.rows.push(html)}
  set innerHTML(v){this.children=[];this.rows=v?[v]:[];if(this.onRender)this.onRender()}
  remove(){if(this.parent){this.parent.children=this.parent.children.filter(x=>x!==this);this.parent=null}}
}

test("notification batch refreshes data, not toast nodes or timers; disabled mode and manual refresh",async()=>{
  const elements=new Map(), body=new Element(), responses=[], calls=[], scopedCalls=[], intervals=[], timers=new Map(), storage=new Map();
  const get=id=>{if(!elements.has(id))elements.set(id,new Element());return elements.get(id)};
  const document={body,hidden:false,documentElement:{lang:"en"},baseURI:"http://test.local/",getElementById:get,createElement:()=>new Element(),addEventListener(){},removeEventListener(){}};
  const window={scrollX:0,scrollY:240,scrollTo({left,top}){this.scrollX=left;this.scrollY=top}};
  let count=50, extraBeats=0, today=12, lastBeat="2026-07-01T12:00:00Z", seq=0, hold=null, zone="Europe/Berlin";
  const context={document,window,Intl,console,URL,URLSearchParams,Date,localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},setInterval:fn=>{intervals.push(fn);return ++seq},clearInterval(){},setTimeout:(fn,ms)=>{timers.set(++seq,{fn,ms});return seq},clearTimeout:id=>timers.delete(id),fetch:async url=>{
    const parsed=new URL(String(url),"http://test.local/"), p=parsed.pathname;calls.push(p);
    if(p!=="/api/log/toasts")scopedCalls.push([p,parsed.searchParams.get("scope")]);
    if(p==="/api/installation-history")assert.equal(parsed.searchParams.get("days"),"30");
    let data;
    if(p==="/api/log/toasts")data=responses.shift();
    else {
      if(hold)await hold;
      if(p==="/api/summary")data={protocol_v1:count-(parsed.searchParams.get("scope")==="all"?20:10),protocol_v2:parsed.searchParams.get("scope")==="all"?20:10,observed_installations:count,active_24h:count,active_7d:count,active_30d:count,heartbeats:count+300+extraBeats,heartbeats_today:today+(parsed.searchParams.get("scope")==="all"?3:0),timezone:zone,timezone_fallback:false,last_heartbeat:lastBeat};
      else if(p==="/api/countries")data=[{country:"DE",observed_installations:1,active_7d:0,new_7d:1,products:[{product:"pve",name:"PVE",observed_installations:1,active_7d:0}]},{country:"KZ",observed_installations:count-3,active_7d:count-3,new_7d:2,products:[{product:"pve",name:"PVE",observed_installations:count-3,active_7d:count-3}]},{country:"XX",observed_installations:1,products:[{product:"pve",name:"PVE",observed_installations:1,active_7d:1}]},{country:"ZZ",observed_installations:1,products:[{product:"pve",name:"PVE",observed_installations:1,active_7d:0}]}];
      else if(p==="/api/products")data=[{product:"digitalhouses_pve_agent",name:"PVE",observed_installations:count,active_24h:count-2,active_7d:count,active_30d:count,new_7d:3}];
      else if(p==="/api/kpi-history"){
        const metric=parsed.searchParams.get("metric"),days=Number(parsed.searchParams.get("days")),product=parsed.searchParams.get("product");
        data={metric,scope:parsed.searchParams.get("scope"),product,unit:"count",value:3,note:"Rolling window",points:Array.from({length:days},(_,i)=>({at:new Date(Date.UTC(2026,10,1+i)).toISOString(),value:i===days-1?3:1})),recent:metric.startsWith("new_")?[{at:"2026-11-28T12:00:00Z",product:"PVE",country:"KZ",version:"1.0.0"}]:[]};
      }
      else if(p==="/api/product-detail"){
        const product=parsed.searchParams.get("product"),own=parsed.searchParams.get("scope")==="my";
        data={product,name:product==="digitalhouses_pve_agent"?"PVE":"Network",observed_installations:own?0:3,active_7d:own?0:2,new_7d:own?0:1,country_count:own?0:2,current:own?0:2,latest:"1.0.0",catalog:{status:"fresh"},countries:own?[]:[
          {country:"KZ",observed_installations:2,active_7d:1,versions:[{version:"1.0.0",status:"current",observed_installations:1,active_7d:1},{version:"0.9.0",status:"outdated",observed_installations:1,active_7d:0},{version:"0.8.0",status:"outdated",observed_installations:0,active_7d:0}]},
          {country:"DE",observed_installations:1,active_7d:1,versions:[{version:"1.0.0",status:"current",observed_installations:1,active_7d:1}]},
          {country:"FR",observed_installations:0,active_7d:0,versions:[]}],history:[{day:"2026-11-27",total_installations:own?0:2,new_installations:0},{day:"2026-11-28",total_installations:own?0:3,new_installations:own?0:1}],recent:own?[]:[{registered_at:"2026-11-28T12:00:00Z",country:"DE",version:"0.9.0"}]};
      }
      else if(p==="/api/updates")data={updates_24h:1,updates_7d:3,updates_30d:4,latest_active:3,covered_active:4,active_7d:5,catalog:{status:"fresh",checked_at:"2026-11-28T00:00:00Z"},products:[{name:"PVE",release:"1.0.0",published_at:"2026-11-27T00:00:00Z",eligible:4,adopted:3,median_hours:12,updates_7d:3,curve:[{hours:0,percent:0},{hours:24,percent:75}]}],history:[{day:"2026-11-28",updates:1}],recent:[{name:"PVE",country:"KZ",from:"0.9.0",to:"1.0.0",received_at:"2026-11-28T12:00:00Z"}]};
      else if(p==="/api/history")data=[{day:"2026-11-28",active_installations:count,heartbeats:17}];
      else if(p==="/api/release-detail")data={name:"PVE",scope:parsed.searchParams.get("scope"),release:"1.0.0",published_at:"2026-11-20T00:00:00Z",now:"2026-11-30T12:00:00Z",eligible:2,adopted:2,completed_at:"2026-11-22T03:00:00Z",points:[{at:"2026-11-20T01:00:00Z",updated:1},{at:"2026-11-22T03:00:00Z",updated:2}],catalog:{status:"fresh"}};
      else if(p==="/api/version-status")data={rows:[{product:"pve",name:"PVE",version:"1.1.0",latest:"1.0.0",status:"ahead",published_at:"2026-11-27T00:00:00Z",observed_installations:1,active_7d:1},{product:"pve",name:"PVE",version:"1.0.0",latest:"1.0.0",status:"current",published_at:"2026-11-27T00:00:00Z",observed_installations:count-4,active_7d:count-4},{product:"pve",name:"PVE",version:"0.9.0",latest:"1.0.0",status:"outdated",published_at:"2026-11-27T00:00:00Z",observed_installations:2,active_7d:1},{product:"other",name:"Other",version:"1.0.0",status:"unknown",observed_installations:1,active_7d:1}],catalog:{status:"fresh",checked_at:"2026-11-28T00:00:00Z"}};
      else if(p==="/api/versions")data=[{product:"pve",name:"PVE",version:"1.0.0",observed_installations:count,active_7d:count}];
      else data=[{day:"2026-11-28",total_installations:count,active_installations:count}];
    }
    if(parsed.searchParams.get("scope")==="my"){
      if(p==="/api/summary")data={...data,observed_installations:1,active_24h:1,active_7d:1,active_30d:1,protocol_v1:0,protocol_v2:1,heartbeats:7,heartbeats_today:2};
      if(p==="/api/products")data=[{product:"digitalhouses_system_globals_app",name:"System Globals",observed_installations:1,active_24h:1,active_7d:1,active_30d:1,new_7d:0}];
      if(p==="/api/version-status")data={rows:[{product:"own",name:"System Globals",version:"0.1.24",status:"unknown",observed_installations:1,active_7d:1}],catalog:{status:"cached",checked_at:"2026-11-28T00:00:00Z"}};
      if(p==="/api/versions")data=[{product:"own",name:"System Globals",version:"0.1.24",observed_installations:1,active_7d:1}];
      if(p==="/api/countries")data=[{country:"KZ",observed_installations:1,products:[{product:"own",name:"System Globals",observed_installations:1,active_7d:1}]}];
      if(p==="/api/installation-history")data=[{day:"2026-11-28",total_installations:1,active_installations:1}];
    }
    return {ok:true,json:async()=>data};
  }};
  vm.createContext(context);
  const dashboard=path.join(__dirname,"../dashboard");
  const run=file=>vm.runInContext(fs.readFileSync(path.join(dashboard,file),"utf8"),context);
  const flush=()=>new Promise(resolve=>setImmediate(resolve));
  const row=id=>({id,level:"success",icon:"✅",message:"new "+id,ts:"2026-11-28T00:00:00Z",local_time:"00:00"});
  responses.push({cursor:10,rows:[]});
  run("assets/world-map.js");run("assets/app.js");run("toast.js");run("assets/toast-init.js");
  await flush();assert.equal(get("known").textContent,50);assert.equal(get("timezone").textContent,"Europe/Berlin");assert.match(get("last-heartbeat-exact").textContent,/14:00:00/);assert.equal(intervals.length,2);
  assert.deepEqual(calls.filter(p=>p!=="/api/log/toasts"),["/api/summary","/api/products","/api/installation-history"]);
  assert.equal(get("product-count").textContent,1);
  assert.equal(get("product-donut-total").textContent,50);
  assert.equal(get("product-legend").children[0].children[1].textContent,"PVE");
  assert.equal(get("product-new").textContent,3);
  assert.equal(get("product-total").textContent,50);
  assert.equal(get("product-total-24").textContent,48);
  // KPI dynamics must work at startup, before switching filters or tabs.
  const kpiBefore=calls.length;
  await get("kpi-product-new24").events.click();
  assert.deepEqual(calls.slice(kpiBefore),["/api/kpi-history"]);
  assert.equal(get("kpi-dialog").open,true);
  assert.equal(get("kpi-title").textContent,"New 24h");
  assert.equal(get("kpi-value").textContent,"3");
  assert.match(get("kpi-chart").rows[0],/<rect tabindex="0"/);
  assert.equal(get("kpi-recent-panel").hidden,false);
  assert.match(get("kpi-recent").rows[0],/flags\/kz.svg/);
  await get("kpi-range-7").events.click();
  assert.equal(get("kpi-range-7").attrs["aria-pressed"],"true");
  assert.equal((get("kpi-chart").rows[0].match(/<rect tabindex/g)||[]).length,7);
  get("kpi-close").events.click();
  assert.equal(get("kpi-dialog").open,false);
  const initialProductClick=get("product-rows").events.click;
  assert.equal(typeof initialProductClick,"function","Product click must be registered at startup");
  await initialProductClick({target:{closest:()=>({dataset:{product:"digitalhouses_pve_agent"}})}});
  assert.equal(get("view-product-detail").hidden,false);
  assert.equal(get("product-detail-known").textContent,3);
  const originalKpiFetch=context.fetch;
  let productKpiUrl;
  context.fetch=async url=>{if(String(url).includes("/api/kpi-history"))productKpiUrl=String(url);return originalKpiFetch(url);};
  await get("kpi-product-detail-new24").events.click();
  assert.match(productKpiUrl,/product=digitalhouses_pve_agent/);
  assert.match(productKpiUrl,/scope=client/);
  assert.equal(get("kpi-dialog").open,true);
  assert.match(get("kpi-context").textContent,/PVE/);
  get("kpi-close").events.click();
  context.fetch=originalKpiFetch;

  await get("product-detail-back").events.click();
  assert.equal(get("view-products").hidden,false);
  get("product-apps").events.click();
  assert.equal(get("product-total").textContent,0);
  get("product-agents").events.click();
  assert.equal(get("product-total").textContent,50);
  get("product-all").events.click();
  assert.equal(get("product-rows").events.click,initialProductClick,"Filters must not register duplicate handlers");
  let navStart=calls.length;
  await get("tab-tech").events.click();
  assert.deepEqual(calls.slice(navStart),["/api/summary","/api/history"]);
  assert.equal(get("view-tech").hidden,false);
  assert.equal(get("view-products").hidden,true);
  assert.equal(get("heartbeats-today").textContent,12);
  assert.equal(get("protocol-v1-percent").textContent,"v1 (80%)");
  assert.equal(get("protocol-v2-percent").textContent,"v2 (20%)");
  assert.equal(get("protocol-v1-count").textContent,"40");
  assert.equal(get("protocol-v2-count").textContent,"10");
  assert.equal(get("protocol-v1-bar").style.width,"80%");
  assert.match(get("tech-history").rows[0],/2026-11-28: 17 heartbeats/);
  assert.equal(get("tech-donut-total").textContent,50);
  navStart=calls.length;
  await get("tab-countries").events.click();
  assert.deepEqual(calls.slice(navStart),["/api/summary","/api/countries","/api/installation-history"]);
  assert.equal(get("view-tech").hidden,true);
  assert.equal(get("geo-country-count").textContent,2);
  assert.equal(get("countries").children[0].children[3].textContent,47);
  assert.equal(get("countries").children[0].children[2].textContent,"94.0%");
  assert.equal(get("geo-total-active").textContent,47);
  assert.equal(get("geo-total-share").textContent,"100.0%");
  assert.equal(get("geo-active-share").textContent,"94.0% of installations");
  const countryButton=get("countries").children[0].children[0].children[0];
  assert.equal(countryButton.children[1].children[0].src,"/assets/flags/kz.svg");
  assert.equal(countryButton.children[2].textContent,"Kazakhstan");
  assert.equal(countryButton.children[1].children[0].alt,"");
  assert.ok(fs.existsSync(path.join(dashboard,"assets/flags/kz.svg")));
  assert.match(get("geo-trend").rows[0],/class="geo-trend-hit" tabindex="0"/);
  assert.match(get("geo-trend").rows[0],/2026-11-28: 50 installations/);
  assert.match(get("geo-trend").rows[0],/class="geo-trend-tooltip"/);
  vm.runInContext('renderGeoTrend([{day:"2026-11-27",total_installations:45},{day:"2026-11-28",total_installations:50}])',context);
  assert.equal((get("geo-trend").rows[0].match(/class="geo-trend-hit"/g)||[]).length,2);
  assert.match(get("geo-trend").rows[0],/2026-11-27: 45 installations/);

  assert.equal(get("geo-new").textContent,3);
  assert.equal(get("geo-region-total").textContent,50);
  assert.equal(get("view-countries").hidden,false);
  get("geo-expand-all").events.click();
  assert.equal(get("countries").children.filter(r=>r.className==="country-product-row"&&!r.hidden).length,4);
  get("countries").children[0].children[0].children[0].events.click();
  assert.equal(get("countries").children[1].hidden,true);
  get("geo-active-mode").events.click();
  assert.equal(get("countries").children[1].hidden,true);
  get("geo-expand-all").events.click();
  assert.equal(get("countries").children.filter(r=>r.className==="country-product-row"&&!r.hidden).length,4);
  get("geo-collapse-all").events.click();
  assert.equal(get("countries").children.filter(r=>r.className==="country-product-row"&&!r.hidden).length,0);
  get("geo-known-mode").events.click();

  assert.equal(get("view-products").hidden,true);
  get("geo-new-mode").events.click();
  assert.equal(get("geo-map-max").textContent,2);
  assert.equal(get("geo-region-total").textContent,3);
  assert.match(get("geo-map").rows[0],/Germany: 1/);
  get("geo-europe").events.click();
  assert.match(get("geo-map").rows[0],/viewBox="382 25 195 118"/);
  get("geo-world").events.click();
  get("geo-known-mode").events.click();
  assert.equal(get("geo-region-total").textContent,50);
  await get("tab-products").events.click();
  assert.equal(get("view-products").hidden,false);
  const stack=body.children[0];assert.equal(stack.children.length,0);
  get("countries").children[0].children[0].children[0].events.click();
  assert.equal(get("countries").children[1].hidden,false);
  get("countries").onRender=()=>{window.scrollY=0};
  const baselineSummary=calls.filter(p=>p==="/api/summary").length;
  const hiddenMap=get("countries").children[0];
  count=52;responses.push({cursor:12,rows:[row(11),row(12)]});
  await intervals[1]();await flush();
  assert.equal(get("known").textContent,52);
  assert.equal(get("product-donut-total").textContent,52);
  assert.equal(get("geo-region-total").textContent,50);
  assert.equal(get("country-total").textContent,50);
  assert.equal(get("countries").children[0],hiddenMap);
  assert.equal(get("countries").children[1].hidden,false);assert.equal(window.scrollY,240);
  assert.equal(stack.children.length,2);assert.equal(calls.filter(p=>p==="/api/summary").length,baselineSummary+1);
  const nodes=[...stack.children], expiry=[...timers.keys()];
  count=53;await get("refresh").events.click();await flush();
  assert.equal(get("known").textContent,53);assert.deepEqual(stack.children,nodes);assert.deepEqual([...timers.keys()],expiry);
  // An event during an outstanding refresh queues one follow-up.
  let release;hold=new Promise(resolve=>{release=resolve});
  const running=get("refresh").events.click();
  assert.equal(get("status-text").textContent,"Online");
  count=54;responses.push({cursor:14,rows:[row(13),row(14)]});
  await intervals[1]();await flush();
  assert.equal(calls.filter(p=>p==="/api/summary").length,baselineSummary+3);
  hold=null;release();await running;await flush();
  assert.equal(calls.filter(p=>p==="/api/summary").length,baselineSummary+4);
  assert.equal(get("known").textContent,54);assert.equal(stack.children.length,4);
  assert.equal(stack.children[3],nodes[1]);assert.ok(expiry.every(id=>timers.has(id)));
  // Disable presentation through the actual shared settings control.
  const enabled=get("toast-settings").children[0].children[0].children[0];
  responses.push({cursor:14,rows:[]});enabled.checked=false;enabled.onchange();await flush();
  assert.equal(stack.children.length,0);
  count=55;responses.push({cursor:15,rows:[row(15)]});await intervals[1]();await flush();
  assert.equal(get("known").textContent,55);assert.equal(stack.children.length,0);
  assert.equal(intervals.length,2);
  zone="Asia/Almaty";
  responses.push({cursor:15,rows:[],timezone:zone,timezone_fallback:false});
  await intervals[1]();await flush();
  assert.equal(get("timezone").textContent,zone);
  assert.match(get("last-heartbeat-exact").textContent,/17:00:00/);
  assert.ok(scopedCalls.every(([,scope])=>scope==="client"));
  assert.equal(get("scope-clients").attrs["aria-pressed"],"true");
  await get("tab-tech").events.click();
  let releaseScope;
  hold=new Promise(resolve=>{releaseScope=resolve});
  const scopeRequest=get("scope-all").events.click();
  await flush();
  assert.equal(get("status-text").textContent,"Online");
  assert.equal(get("status-dot").className,"dot ok");
  hold=null;releaseScope();await scopeRequest;await flush();
  assert.deepEqual(scopedCalls.slice(-2).map(([,scope])=>scope),Array(2).fill("all"));
  assert.equal(get("scope-all").attrs["aria-pressed"],"true");
  assert.equal(get("protocol-v2-count").textContent,"20");
  assert.equal(get("heartbeats-today").textContent,15);
  await get("scope-clients").events.click();await flush();
  assert.deepEqual(scopedCalls.slice(-2).map(([,scope])=>scope),Array(2).fill("client"));
  assert.equal(get("scope-clients").attrs["aria-pressed"],"true");
  assert.equal(get("protocol-v2-count").textContent,"10");
  assert.equal(get("heartbeats-today").textContent,12);
  await get("scope-my").events.click();await flush();
  assert.deepEqual(scopedCalls.slice(-2).map(([,scope])=>scope),Array(2).fill("my"));
  assert.equal(get("scope-my").attrs["aria-pressed"],"true");
  assert.equal(get("scope-clients").attrs["aria-pressed"],"false");
  assert.equal(get("heartbeats").textContent,7);
  assert.equal(get("heartbeats-today").textContent,2);
  assert.equal(get("protocol-v2-percent").textContent,"v2 (100%)");
  await get("tab-products").events.click();
  assert.equal(get("known").textContent,1);
  assert.equal(get("product-donut-total").textContent,1);
  assert.match(get("chart").children[0].title,/Total: 1/);
  await get("tab-countries").events.click();
  assert.equal(get("geo-region-total").textContent,1);
  await get("tab-tech").events.click();
  await intervals[0]();await flush();
  assert.deepEqual(scopedCalls.slice(-1)[0],["/api/summary","my"]);
  await get("scope-clients").events.click();await flush();
  // An ordinary accepted heartbeat with no toast and no installation change.
  const probeStart=calls.length;
  await intervals[0]();
  assert.deepEqual(calls.slice(probeStart),["/api/summary"]);
  extraBeats++;today++;lastBeat="2026-07-01T12:01:00Z";
  await intervals[0]();await flush();
  assert.equal(get("heartbeats").textContent,356);
  assert.equal(get("heartbeats-today").textContent,13);
  assert.match(get("last-heartbeat-exact").textContent,/17:01:00/);
  assert.equal(stack.children.length,0);
  // Midnight without a heartbeat.
  today=0;
  await intervals[0]();await flush();
  assert.equal(get("heartbeats-today").textContent,0);
  assert.equal(get("heartbeats").textContent,356);
  const normalFetch=context.fetch;
  context.fetch=async()=>({ok:false,status:503});
  const savedConsole=context.console;
  context.console={...console,error(){}};
  await get("refresh").events.click();await flush();
  assert.equal(get("status-text").textContent,"Unavailable");
  assert.equal(get("status-dot").className,"dot error");
  context.fetch=normalFetch;
  context.console=savedConsole;
  await get("refresh").events.click();await flush();
  assert.equal(get("status-text").textContent,"Online");
  assert.equal(get("status-dot").className,"dot ok");
  vm.runInContext('renderProtocol({protocol_v1:0,protocol_v2:0})',context);
  assert.equal(get("protocol-v1-percent").textContent,"v1 —");
  assert.equal(get("protocol-v2-bar").style.width,"0%");
  vm.runInContext('renderProtocol({protocol_v1:0,protocol_v2:3})',context);
  assert.equal(get("protocol-v2-percent").textContent,"v2 (100%)");
  vm.runInContext(`
    renderProductChart([
      {product:"a",name:"App A",version:"1",observed_installations:3},
      {product:"a",name:"App A",version:"2",observed_installations:4},
      {product:"b",name:"Agent B",version:"1",observed_installations:3},
      {product:"c",name:"App C",version:"1",observed_installations:0}
    ]);
  `,context);
  assert.equal(get("product-count").textContent,2);
  assert.equal(get("product-donut-total").textContent,10);
  assert.deepEqual(get("product-legend").children.map(r=>r.children.slice(1).map(c=>c.textContent)),[
    ["App A",7,"70.0%"],["Agent B",3,"30.0%"]
  ]);
  vm.runInContext('renderProductChart(Array.from({length:12},(_,i)=>({product:"p"+i,name:"P"+i,observed_installations:1})))',context);
  assert.equal(get("product-count").textContent,12);
  assert.equal(get("product-legend").children.length,12);
  assert.equal(get("product-donut-total").textContent,12);
  assert.ok(get("product-legend").children.every(r=>r.children[0].style.background));
  vm.runInContext('renderProductChart([])',context);
  assert.equal(get("product-count").textContent,0);
  assert.equal(get("product-donut-total").textContent,0);
  assert.equal(get("product-legend").textContent,"No data");
  vm.runInContext(`renderChart(Array.from({length:30},(_,i)=>({
    day:"2026-11-"+String(i+1).padStart(2,"0"),total_installations:i===0?0:60,active_installations:i===0?0:45
  })))`,context);
  const days=get("chart").children.slice(0,30);
  assert.equal(days.length,30);
  assert.equal(get("chart").children.length,31);
  assert.equal(days[0].children[0].children[0].style.height,"0%");
  const bar=days[29].children[0].children[0];
  assert.equal(bar.style.height,"100%");
  assert.equal(bar.children[0].className,"stacked-segment inactive-segment");
  assert.equal(bar.children[0].style.height,"25%");
  assert.equal(bar.children[1].className,"stacked-segment active-segment");
  assert.equal(bar.children[1].style.height,"75%");
  const values=days[29].children[0].children.slice(1);
  assert.deepEqual(values.map(v=>v.textContent),["15","45"]);
  assert.equal(values[0].className,"stacked-value inactive-value");
  assert.equal(values[0].style.bottom,"calc(25% + 2px)");
  assert.equal(values[1].className,"stacked-value active-value");
  assert.equal(values[1].style.bottom,"max(calc(100% + 2px), calc(25% + 13px))");
  assert.equal(days[0].children[0].children.length,1);
  assert.match(days[29].title,/Total: 60.*Active 7d: 45.*Inactive: 15/);
  assert.deepEqual(days.map(d=>d.children[1].textContent).filter(Boolean),["01.11","08.11","15.11","22.11","30.11"]);
  assert.equal(get("chart").children[30].children[4].children[0].textContent,"60");
  vm.runInContext('renderChart([{day:"2026-11-29",total_installations:1,active_installations:0},{day:"2026-11-30",total_installations:1,active_installations:1}])',context);
  assert.deepEqual(get("chart").children[0].children[0].children.slice(1).map(v=>v.textContent),["1","0"]);
  assert.deepEqual(get("chart").children[1].children[0].children.slice(1).map(v=>v.textContent),["0","1"]);
  vm.runInContext("renderChart([])",context);
  assert.equal(get("chart").textContent,"No data");
  vm.runInContext('renderVersionTree([],null)',context);
  assert.match(get("versions").rows[0], /No data/);
  assert.equal(calls.filter(p=>p==="/api/updates").length,0);
  await get("tab-updates").events.click();await flush();
  assert.equal(get("view-updates").hidden,false);
  assert.equal(get("view-products").hidden,true);
  assert.equal(get("updates7").textContent,3);
  assert.equal(get("updates-latest").textContent,"75.0%");
  assert.match(get("updates-products").rows.join(""),/3\/4/);
  assert.match(get("updates-recent").rows.join(""),/flags\/kz.svg/);
  assert.match(get("updates-history").rows[0],/2026-11-28: 1 updates/);
  assert.match(get("updates-speed").rows[0],/75%/);
  await get("tab-products").events.click();
  assert.equal(get("view-updates").hidden,true);

  assert.equal(calls.filter(p=>p==="/api/version-status").length,0);
  navStart=calls.length;
  await get("tab-versions").events.click();await flush();
  assert.deepEqual(calls.slice(navStart),["/api/summary","/api/version-status"]);
  assert.equal(get("view-versions").hidden,false);
  assert.equal(get("version-known").textContent,55);
  assert.equal(get("version-current").textContent,51);
  assert.equal(get("version-outdated").textContent,2);
  assert.equal(get("version-legend").children.length,4);
  assert.equal(get("version-bars").children.length,2);
  const tree=get("versions");
  assert.equal(tree.children[0].children[0].children[0].textContent,"PVE");
  assert.equal(tree.children[1].hidden,true);
  get("version-expand-all").events.click();
  assert.equal(tree.children.filter(r=>r.className==="country-product-row"&&!r.hidden).length,4);
  assert.equal(tree.children[1].children[0].children[0].title,"Newer");
  tree.children[0].children[0].children[0].events.click();
  assert.equal(tree.children[1].hidden,true);
  get("version-scroll").scrollTop=42;
  await get("refresh").events.click();await flush();
  assert.equal(tree.children[1].hidden,true);
  assert.equal(get("version-scroll").scrollTop,42);
  get("version-collapse-all").events.click();
  assert.equal(tree.children.filter(r=>r.className==="country-product-row"&&!r.hidden).length,0);
  let finishHistory;
  const originalFetch=context.fetch;
  context.fetch=async url=>{
    if(String(url).includes("/api/installation-history"))await new Promise(resolve=>{finishHistory=resolve;});
    return originalFetch(url);
  };
  const slow=get("tab-products").events.click();
  await flush();
  const fast=get("tab-versions").events.click();
  assert.equal(get("view-versions").attrs["data-load-state"],"ready");
  assert.equal(get("version-known").textContent,55);
  await fast;
  finishHistory();await slow;
  context.fetch=originalFetch;
  assert.equal(get("view-versions").hidden,false);
  assert.equal(get("version-known").textContent,55);
  await get("scope-my").events.click();await flush();
  assert.equal(get("version-known").textContent,1);
  assert.equal(get("version-current").textContent,0);
  assert.equal(get("version-legend").children[3].children[2].textContent,1);
  assert.equal(tree.children[0].children[0].children[0].textContent,"System Globals");
  assert.match(get("version-catalog").textContent,/cached/);
  assert.deepEqual(scopedCalls.slice(-1)[0],["/api/version-status","my"]);

  assert.equal(calls.filter(p=>p==="/api/release-detail").length,0);
  await get("scope-clients").events.click();await flush();
  navStart=calls.length;
  await get("version-bars").children[0].events.click();await flush();
  assert.deepEqual(calls.slice(navStart),["/api/release-detail"]);
  assert.equal(get("release-dialog").open,true);
  assert.equal(get("release-title").textContent,"PVE · v1.0.0");
  assert.equal(get("release-updated").textContent,"2 / 2");
  assert.equal(get("release-percent").textContent,"100.0%");
  assert.equal(get("release-duration").textContent,"2d 3h 0m");
  assert.equal(get("release-duration-label").textContent,"Time to complete");
  assert.equal(get("release-completed-marker").hidden,false);
  assert.match(get("release-completed").textContent,/22 Nov 2026.*08:00:00/);
  assert.match(get("release-chart").rows[0],/class="release-completion-line"/);
  assert.match(get("release-chart").rows[0],/class="release-step-line" d="M52 275 H[^ ]+ V[^ ]+ H[^ ]+ V28 H794"/);
  assert.match(get("release-chart").rows[0],/1 \/ 2 · 50.0%/);
  const beforeDetail=calls.filter(p=>p==="/api/release-detail").length;
  await get("refresh").events.click();await flush();
  assert.equal(get("release-dialog").open,true);
  assert.equal(calls.filter(p=>p==="/api/release-detail").length,beforeDetail+1);
  vm.runInContext('renderReleaseDetail({name:"PVE",scope:"client",release:"1.0.0",published_at:"2026-11-20T00:00:00Z",now:"2026-11-30T12:00:00Z",eligible:2,adopted:1,completed_at:null,points:[{at:"2026-11-20T01:00:00Z",updated:1}]})',context);
  assert.equal(get("release-completed-marker").hidden,true);
  assert.equal(get("release-duration-label").textContent,"Elapsed time");
  assert.equal(get("release-duration").textContent,"10d 12h 0m");
  assert.doesNotMatch(get("release-chart").rows[0],/release-completion-line/);
  get("release-close").events.click();
  assert.equal(get("release-dialog").open,false);
  const afterClose=calls.filter(p=>p==="/api/release-detail").length;
  await get("refresh").events.click();await flush();
  assert.equal(calls.filter(p=>p==="/api/release-detail").length,afterClose);
  await get("tab-products").events.click();
  get("product-overview-scroll").scrollTop=35;
  assert.match(get("product-rows").rows.join(""),/product-detail-link/);
  navStart=calls.length;
  const event={target:{closest:()=>({dataset:{product:"digitalhouses_pve_agent"}})}};
  await get("product-rows").events.click(event);
  assert.deepEqual(calls.slice(navStart),["/api/summary","/api/product-detail"]);
  assert.equal(get("tab-products").attrs["aria-pressed"],"true");
  assert.equal(get("view-products").hidden,true);
  assert.equal(get("view-product-detail").hidden,false);
  assert.equal(get("product-detail-known").textContent,3);
  assert.equal(get("product-detail-current").textContent,"66.7%");
  const detail=get("product-detail-countries");
  assert.equal(detail.children.length,5);
  assert.equal(detail.children[1].hidden,true);
  get("product-detail-expand").events.click();
  assert.equal(detail.children.filter(r=>r.className==="country-product-row"&&!r.hidden).length,3);
  assert.match(get("product-detail-history").rows[0],/3 installations · \+1/);
  assert.match(get("product-detail-recent").rows[0],/flags\/de.svg/);
  assert.match(get("product-detail-recent").rows[0],/0.9.0/);
  get("product-detail-scroll").scrollTop=41;
  await get("refresh").events.click();
  assert.equal(detail.children[1].hidden,false);
  assert.equal(get("product-detail-scroll").scrollTop,41);
  await get("scope-my").events.click();
  assert.equal(get("product-detail-known").textContent,0);
  assert.equal(detail.children.length,0);
  assert.match(detail.rows[0],/No installations/);
  await get("scope-clients").events.click();
  assert.equal(get("product-detail-known").textContent,3);
  await get("product-detail-back").events.click();
  assert.equal(get("view-products").hidden,false);
  assert.equal(get("product-overview-scroll").scrollTop,35);
  let finishDetail;
  const normalDetail=context.fetch;
  context.fetch=async url=>{
    if(String(url).includes("product-detail?product=digitalhouses_pve_agent"))await new Promise(resolve=>{finishDetail=resolve;});
    return normalDetail(url);
  };
  const first=get("product-rows").events.click(event);
  assert.equal(get("product-detail-known").textContent,3); // cached immediately
  const second=vm.runInContext('openProductDetail("digitalhouses_network_app","Network")',context);
  assert.equal(get("view-product-detail").attrs["data-load-state"],"loading");
  await second;
  assert.equal(get("product-detail-name").textContent,"Network");
  finishDetail();await first;
  assert.equal(get("product-detail-name").textContent,"Network"); // reject late response
  context.fetch=normalDetail;
  await get("product-detail-back").events.click();


});
