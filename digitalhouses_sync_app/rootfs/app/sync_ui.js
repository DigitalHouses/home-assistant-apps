"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const button = $("sync");
  const productId = "digitalhouses_sync_app";
  let locale, theme, shell, tree, toast, catalogs, snapshot, selected = null;
  let timer, loading = false, starting = false, generation = 0, page = "home";
  let details = new Map(), detailKey = "";
  const t = key => catalogs?.[locale?.language || "en"]?.[key] ?? catalogs?.en?.[key] ?? key;
  const element = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = String(text);
    if (cls) node.className = cls;
    return node;
  };
  const productName = id => "DH " + id.replace(/^digitalhouses_/, "").replace(/_app$/, "").split("_").map(v => v === "pve" || v === "pbs" ? v.toUpperCase() : v.charAt(0).toUpperCase() + v.slice(1)).join(" ");
  const changedResource = r => r.status === "Updated" || r.status === "Removed";
  const tone = r => /^(Skipped|Error)/.test(r.status || "") ? "error" : /^(Current|Updated|Removed)$/.test(r.status || "") ? "ok" : "unknown";
  const formatDate = value => {
    if (value === null || value === undefined || value === "") return "—";
    const date = new Date(typeof value === "number" ? value * 1000 : value);
    if (Number.isNaN(date.getTime())) return "—";
    try { return new Intl.DateTimeFormat(locale.language, {dateStyle:"medium", timeStyle:"medium", timeZone:snapshot.timezone}).format(date) + (snapshot.timezone_fallback ? " UTC (fallback)" : ""); }
    catch (_) { return date.toISOString(); }
  };
  const statusText = value => {
    const map = {Current:"current",Updated:"updated_status",Removed:"removed",Error:"error"};
    return map[value] ? t(map[value]) : String(value || t("unknown")).replace(/^Skipped:/,t("skipped")+":");
  };
  const idFor = (...parts) => JSON.stringify(parts);
  const display = (key,value, rows) => { if(value !== undefined && value !== null && value !== "") rows.push([key, value]); };
  const restartRows = p => p.map(x => x.path + " · " + formatDate(x.changed_at)).join("\n");
  function detail() {
    const d = details.get(selected);
    const key = JSON.stringify([locale.language, selected, d, snapshot?.timezone, snapshot?.timezone_fallback]);
    if (detailKey === key) return;
    detailKey = key;
    const out = $("detail-content");
    out.replaceChildren();
    if (!d) { out.append(element("p",t("select"),"muted")); return; }
    out.append(element("h2",d.title));
    if (d.tone) out.append(element("p",d.status,d.tone === "warning" ? "warn" : d.tone));
    const list = element("dl");
    for (const [label,value] of d.rows) {
      list.append(element("dt",t(label)),element("dd",value));
    }
    out.append(list);
    if (d.metadata) out.append(element("h3",t("data")),element("pre",JSON.stringify(d.metadata,null,2)));
  }
  function buildTree(data) {
    const report=data.report || {}, products=data.products || {}, pending=report.restart_pending || [], resources=report.resources || [], issues=report.issues || [];
    const grouped=new Map();
    function group(id) { if(!grouped.has(id)) grouped.set(id,{records:[],resources:[],pending:[],issues:[]}); return grouped.get(id); }
    for(const [identity,record] of Object.entries(products)) group(record.product_id).records.push([identity,record]);
    const panelResources=[];
    for(const r of resources) {
      const id=r.product || (r.name || "").split(" / ")[0];
      if(r.kind==="Dashboard" || (r.kind==="View" && r.status==="Removed" && !r.product)) panelResources.push(r);
      else if(grouped.has(id)) group(id).resources.push(r);
    }
    for(const item of pending) group(item.product).pending.push(item);
    for(const issue of issues) for(const [id,g] of grouped) if(issue.startsWith(id+"/")||issue.startsWith(id+" ")||issue.startsWith(id+":")) g.issues.push(issue);
    const nodes=[]; details=new Map();
    function node(id,label,icon,status,rows,children=[],metadata=null,ownChanged=0) {
      const count=ownChanged+children.reduce((sum,child)=>sum+Number(child.value||0),0);
      const effective=count>0 && status==="ok"?"success":status;
      const statusLabel=t(effective==="warning"?"pending":effective==="success"?"updated_status":effective);
      const entry={id,label,icon,children,status:{tone:effective,label:statusLabel},...(count>0?{value:String(count)}:{})};
      details.set(id,{title:label,tone:status,status:entry.status.label,rows:count?[...rows,["updated",count]]:rows,metadata});
      return entry;
    }
    const panelsNode=()=>{
      const leaves=panelResources.map(r=>node(idFor("panel",r.kind,r.name),r.name,"▦",tone(r),
        [["status",statusText(r.status)],["storage_dashboard",r.name.split("/")[0]]],[],null,Number(changedResource(r))));
      return node(idFor("panels"),t("dashboards"),"▦",leaves.some(l=>l.status.tone==="error")?"error":"ok",
        [["status",leaves.length]],leaves);
    };
    for(const [pid,g] of [...grouped].sort(([a],[b])=>a.localeCompare(b))) {
      const bad=g.issues.length||g.resources.some(r=>tone(r)==="error");
      const state=bad?"error":g.pending.length?"warning":!g.records.length?"unknown":!report.last_run?"unknown":"ok";
      const rows=[["product",pid],["instances",g.records.length],["version",[...new Set(g.records.map(x=>x[1].version))].join(", ")||"—"]];
      if(g.pending.length) rows.push(["pending_paths",restartRows(g.pending)]);
      if(g.issues.length) rows.push(["errors",g.issues.join("\n")]);
      if(!g.records.length) rows.push(["status",t("not_registered")]);
      if(report.last_run) rows.push(["last_check",formatDate(report.last_run)]);
      const children=[];
      for(const [identity,record] of g.records) {
        const itemRows=[["product",pid],["version",record.version],["type",record.type],["repository",record.repository],["source",record.product_path]];
        children.push(node(idFor(pid,"mqtt",identity),t("mqtt")+(g.records.length>1?" · "+identity.split("/").slice(1).join("/"):""),"◉","ok",itemRows,[],record));
      }
      for(const [kind,label,icon] of [["View","views","▦"],["Package","packages","▤"]]) {
        const subset=g.resources.filter(r=>r.kind===kind);
        if(!subset.length && !(kind==="Package" && g.pending.length)) continue;
        const leaves=[];
        for(const r of subset) {
          const resourceId=idFor(pid,kind,r.source||r.name,r.storage_dashboard||"");
          const resourcePending=kind==="Package" && g.pending.some(p=>p.path===r.local_path);
          const rs=tone(r)==="error"?"error":resourcePending?"warning":tone(r);
          const rr=[["status",statusText(r.status)]];
          for(const k of ["repository","source","commit","local_path","storage_dashboard","view_path","github_sha256","local_sha256","rendered_sha256"]) display(k,r[k],rr);
          if(r.local_sha256 && r.github_sha256) rr.push(["checksums",t(r.local_sha256===r.github_sha256?"matches":"different")]);
          if(r.storage_confirmed) rr.push(["confirmed",t("yes")]);
          if(r.changed_at) rr.push(["changed_at",formatDate(r.changed_at)]);
          if(resourcePending) rr.push(["pending_paths",restartRows(g.pending.filter(p=>p.path===r.local_path))]);
          leaves.push(node(resourceId,kind==="Package"?(r.local_path||r.name).split("/").pop():(r.name||"").split(" / ").pop(),icon,rs,rr,[],null,Number(changedResource(r))));
        }
        if(kind==="Package") for(const p of g.pending) if(!subset.some(r=>r.local_path===p.path) && !leaves.some(l=>l.id===idFor(pid,"pending",p.path))) leaves.push(node(idFor(pid,"pending",p.path),p.path.split("/").pop(),icon,"warning",[["local_path",p.path],["changed_at",formatDate(p.changed_at)]]));
        const status=leaves.some(l=>l.status.tone==="error")?"error":leaves.some(l=>l.status.tone==="warning")?"warning":leaves.some(l=>l.status.tone==="unknown")?"unknown":"ok";
        children.push(node(idFor(pid,kind),t(label),icon,status,[["status",leaves.length],...(kind==="Package"&&g.pending.length?[["pending_paths",restartRows(g.pending)]]:[])],leaves));
      }
      if(pid===productId && panelResources.length) children.push(panelsNode());
      nodes.push(node(idFor(pid),productName(pid),"◈",state,rows,children));
    }
    if(!grouped.has(productId) && panelResources.length) nodes.push(panelsNode());
    if(!details.has(selected)){selected=null;$("explorer").classList.remove("show-detail");}
    if(!tree) {
      tree=DHLibUI.mountTree({target:$("tree"),locale,nodes,selectedId:selected,onSelect(id){
        selected=id;tree.update({nodes:currentNodes,selectedId:selected});$("explorer").classList.add("show-detail");detail();
      }});
    } else tree.update({nodes,selectedId:selected});
    currentNodes=nodes;
    detail();
  }
  let currentNodes=[];
  function update(data) {
    snapshot=data;
    const report=data.report || {}, pending=report.restart_pending||[], health=data.health||{}, issues=report.issues||[];
    $("tree-title").textContent=t("products");$("back").textContent=t("back");$("settings-title").textContent=t("settings");
    $("sync-time").textContent=t("last_check")+": "+formatDate(report.last_run);
    if(button){button.disabled=!!data.running||starting;button.textContent=t(button.disabled?"running":"sync");}
    const warning=$("restart-warning");warning.hidden=!report.restart_required;
    warning.replaceChildren();
    if(!warning.hidden){
      warning.append(element("strong","⚠ "+t("restart_required")));
      const list=element("ul");
      for(const path of [...new Set(pending.map(p=>p.path))]) list.append(element("li",path));
      warning.append(list);
    }
    const metrics=$("metrics");metrics.replaceChildren();
    for(const [key,n] of [["products",new Set(Object.values(data.products||{}).map(p=>p.product_id)).size],["updated",report.updated||0],["unchanged",report.unchanged||0],["errors",issues.length]]){
      const metric=element("div",undefined,"metric");metric.append(element("strong",n,key==="updated"&&n>0?"changed-count":undefined),element("small",t(key)));metrics.append(metric);
    }
    const status=$("status");status.replaceChildren(element("strong",t(data.running?"running":issues.length?"partial":report.last_run?"current":"waiting"),issues.length?"warn":""));
    if(issues.length){const ul=element("ul");for(const e of issues)ul.append(element("li",e));status.append(ul);}
    if(data.failure)status.append(element("p",data.failure,"error"));
    shell.setStatuses({ha:health.ha||"unknown",mqtt:health.mqtt||"unknown",sync:{state:issues.length?"error":report.restart_required?"warning":report.last_run?"ok":"unknown",details:[{label:t("last_check"),value:formatDate(report.last_run)},{label:t("status"),value:t(report.restart_required?"restart_required":"restart_no")}]},telemetry:health.telemetry||"unknown"});
    const versions=health.versions||{};
    shell.setVersion(document.body.dataset.version,versions.update_available?versions.latest_version:undefined);
    buildTree(data);
  }
  function navigate(id) {
    page=id;for(const name of ["home","app-status","settings"]) $(name).hidden=name!==(id==="status"?"app-status":id);
    shell.setActive(id);
  }
  function schedule(){clearTimeout(timer);if(!document.hidden)timer=setTimeout(refresh,snapshot?.running?1500:10000);}
  async function getStatus(){const response=await fetch("./api/sync/status",{cache:"no-store"});if(!response.ok)throw Error("status");return response.json();}
  async function refresh(){
    if(loading||starting||document.hidden){schedule();return;}
    loading=true;const gen=generation;
    try{const data=await getStatus();if(gen===generation&&!starting){update(data);$("request_error").textContent="";}}
    catch(_){if(gen===generation)$("request_error").textContent=t("unavailable");}
    finally{loading=false;schedule();}
  }
  async function initialize(){
    try{
      const [en,ru,data]=await Promise.all(["en","ru"].map(async lang=>{const res=await fetch("./sync-locales/"+lang+".json");if(!res.ok)throw Error("locale");return res.json();}).concat(getStatus()));
      catalogs={en,ru};
      locale=DHLibUI.createLocale({product:productId,haLanguage:data.health?.language,languages:["en","ru"]});
      theme=DHLibUI.createTheme({product:productId});
      shell=DHLibUI.mount({target:$("chrome"),title:"DH Sync",version:document.body.dataset.version,locale,theme,
        items:[{id:"home",label:()=>t("home")},{id:"settings"},...(document.body.dataset.log==="1"?[{id:"log",href:"./log"}]:[])],
        active:"home",statusTarget:$("app-status"),onNavigate:navigate,onRefresh:refresh});
      if(globalThis.DHLibJournalToast){toast=DHLibJournalToast.mount({product:productId,endpoint:"./api/log/toasts",language:()=>locale.language,settingsTarget:$("toast-settings")});}
      locale.subscribe(lang=>{toast?.setLanguage(lang);if(snapshot)update(snapshot);});
      $("back").onclick=()=>$("explorer").classList.remove("show-detail");
      if(button)button.addEventListener("click",async()=>{
        if(starting||snapshot?.running)return;
        starting=true;generation++;clearTimeout(timer);button.disabled=true;button.textContent=t("running");
        try{const response=await fetch("./api/sync",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({token:button.dataset.token})});if(!response.ok&&response.status!==409)throw Error("sync");}
        catch(_){$("request_error").textContent=t("request_error");}
        finally{starting=false;await refresh();}
      });
      document.addEventListener("visibilitychange",()=>{clearTimeout(timer);if(!document.hidden)refresh();});
      update(data);schedule();
    }catch(_){$("request_error").textContent="DH Sync status unavailable";clearTimeout(timer);timer=setTimeout(shell?refresh:initialize,10000);}
  }
  initialize();
})();
