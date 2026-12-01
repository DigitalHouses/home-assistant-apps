const $ = (id) => document.getElementById(id);

// Browser-provided ISO 3166 region names, always in English.
const countryNames = typeof Intl.DisplayNames === "function"
  ? new Intl.DisplayNames(["en"], { type: "region" }) : null;

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[char]);
}

async function getJson(path) {
  const response = await fetch(path, { cache: "no-store" });
  if (!response.ok) throw new Error(path + " returned HTTP " + response.status);
  return response.json();
}

function setStatus(ok, message) {
  $("status-dot").className = "dot " + (ok ? "ok" : "error");
  $("status-text").textContent = message;
}

function tableRows(target, rows, render, colspan) {
  const body = $(target);
  body.innerHTML = "";
  if (!rows.length) {
    body.innerHTML = '<tr><td class="empty" colspan="' + colspan + '">No data</td></tr>';
    return;
  }
  for (const row of rows) body.insertAdjacentHTML("beforeend", render(row));
}

function countryName(code) {
  if (!code || ["XX", "ZZ"].includes(String(code).toUpperCase())) return "Unknown";
  try {
    return countryNames?.of(String(code).toUpperCase()) || String(code);
  } catch {
    return String(code);
  }
}

// Version tree is independent of the country tree.
const versionStatuses=[
  {key:"current",name:"Up to date",color:"#50bba7"},
  {key:"outdated",name:"Outdated",color:"#e0ae72"},
  {key:"ahead",name:"Newer",color:"#699bd4"},
  {key:"unknown",name:"Unknown",color:"#8998ab"}
];
let versionRows=[],versionCatalog=null,versionExpandDefault=false;
const versionOverrides=new Set();
function versionExpanded(key) {
  return versionExpandDefault !== versionOverrides.has(key);
}
function setAllVersionsExpanded(open) {
  versionExpandDefault=open;
  versionOverrides.clear();
  renderVersionTree(versionRows,versionCatalog);
}
function renderVersionTree(rows,catalog) {
  versionRows=rows;versionCatalog=catalog;
  const counts=()=>Object.fromEntries(versionStatuses.map(s=>[s.key,0]));
  const totals=counts(), grouped=new Map();
  let total=0,active=0;
  for(const r of rows) {
    const key=r.product, known=n(r.observed_installations), status=r.status||"unknown";
    if(!grouped.has(key)) grouped.set(key,{key,name:r.name||key,latest:r.latest,published:r.published_at,known:0,active:0,counts:counts(),rows:[]});
    const g=grouped.get(key);
    g.known+=known;g.active+=n(r.active_7d);g.counts[status]+=known;g.rows.push(r);
    total+=known;active+=n(r.active_7d);totals[status]+=known;
  }
  const groups=[...grouped.values()].sort((a,b)=>b.known-a.known||a.name.localeCompare(b.name));
  $("version-product-count").textContent=groups.length;
  $("version-known").textContent=total;
  $("version-current").textContent=totals.current;
  $("version-outdated").textContent=totals.outdated;
  $("version-current-share").textContent=share(totals.current,total)+" of installations";
  $("version-outdated-share").textContent=share(totals.outdated,total)+" of installations";
  $("version-total").textContent=total;
  $("version-active").textContent=active;
  $("version-catalog").textContent=catalog?"GitHub stable releases · "+catalog.status+" · "+formatSiteTime(catalog.checked_at):"Release catalog unavailable · status unknown";
  const body=$("versions"),scroll=$("version-scroll"),previousScroll=scroll.scrollTop||0;
  body.innerHTML="";
  if(!groups.length) body.innerHTML='<tr><td colspan="4" class="empty">No data</td></tr>';
  for(const g of groups) {
    const tr=document.createElement("tr");tr.className="country-summary-row";
    const name=tr.insertCell(),btn=document.createElement("button");btn.type="button";btn.className="country-toggle";
    btn.textContent=g.name;name.append(btn);
    const release=tr.insertCell();release.textContent=g.latest||"—";
    if(g.latest)release.title=formatSiteTime(g.published);
    tr.insertCell().textContent=g.known;tr.insertCell().textContent=g.active;body.append(tr);
    const children=g.rows.map(r=>{
      const child=document.createElement("tr");child.className="country-product-row";
      const label=child.insertCell();label.className="version-child";
      const status=versionStatuses.find(s=>s.key===(r.status||"unknown"));
      const dot=document.createElement("span");dot.className="version-dot";dot.style.background=status.color;dot.title=status.name;
      const version=document.createElement("span");version.textContent=r.version;version.title=status.name;
      label.append(dot,version);
      child.insertCell().textContent="";child.insertCell().textContent=n(r.observed_installations);child.insertCell().textContent=n(r.active_7d);body.append(child);return child;
    });
    const update=()=>{const open=versionExpanded(g.key);btn.setAttribute("aria-expanded",String(open));for(const child of children) child.hidden=!open;};
    btn.addEventListener("click",()=>{if(versionOverrides.has(g.key))versionOverrides.delete(g.key);else versionOverrides.add(g.key);update();});
    update();
  }
  scroll.scrollTop=previousScroll;
  const legend=$("version-legend");legend.replaceChildren();
  const stops=[];let offset=0;
  for(const s of versionStatuses) {
    const count=totals[s.key],p=total?count/total*100:0;
    if(count)stops.push(s.color+" "+offset+"% "+(offset+p)+"%");
    offset+=p;
    const line=document.createElement("div");line.className="legend-row";
    const swatch=document.createElement("i");swatch.style.background=s.color;
    const name=document.createElement("span");name.textContent=s.name;
    const value=document.createElement("strong");value.textContent=count;
    const pct=document.createElement("small");pct.textContent=share(count,total);
    line.append(swatch,name,value,pct);legend.append(line);
  }
  const donut=$("version-donut");donut.style.background=stops.length?"conic-gradient("+stops.join(",")+")":"#304154";
  donut.setAttribute("aria-label",versionStatuses.map(s=>s.name+": "+totals[s.key]).join("; "));
  $("version-donut-total").textContent=share(totals.current,total);
  const bars=$("version-bars");bars.replaceChildren();
  for(const g of groups) {
    const line=document.createElement("button");line.type="button";line.className="version-bar-row version-bar-trigger";
    line.title="Release adoption history · "+g.name;line.setAttribute("aria-label","Release adoption history for "+g.name);
    line.addEventListener("click",()=>openReleaseDetail(g.key,g.name));
    const label=document.createElement("span");label.textContent=g.name;label.title=g.name;
    const bar=document.createElement("div");bar.className="version-bar";
    for(const s of versionStatuses) {
      const count=g.counts[s.key];if(!count)continue;
      const segment=document.createElement("i");segment.style.background=s.color;segment.style.width=(count/g.known*100)+"%";
      segment.title=s.name+": "+count+" / "+g.known;bar.append(segment);
    }
    const pct=document.createElement("strong");pct.textContent=share(g.counts.current,g.known);
    line.append(label,bar,pct);bars.append(line);
  }
  if(!groups.length)bars.textContent="No data";
}
let releaseSelection=null,releaseEpoch=0,releaseFetchedAt=0;
function durationLabel(ms) {
  const minutes=Math.max(0,Math.floor(ms/60000)), days=Math.floor(minutes/1440),
        hours=Math.floor(minutes%1440/60), mins=minutes%60;
  return (days?days+"d ":"")+(hours||days?hours+"h ":"")+mins+"m";
}
function clearReleaseDetail(message) {
  for(const id of ["release-updated","release-percent","release-duration","release-start","release-completed","release-now"]) $(id).textContent="—";
  $("release-duration-label").textContent="Elapsed time";
  $("release-completed-marker").hidden=true;
  $("release-chart").innerHTML="";
  $("release-note").textContent=message;
}
function openReleaseDetail(product,name) {
  releaseSelection={product,name};releaseEpoch++;releaseFetchedAt=0;
  $("release-title").textContent=name;
  $("release-subtitle").textContent="Release adoption · "+({all:"All",client:"Clients",my:"Ours"}[statsScope]);
  clearReleaseDetail("Loading release history…");
  const dialog=$("release-dialog");
  if(!dialog.open) dialog.showModal();
  return refreshReleaseDetail(statsScope);
}
function closeReleaseDetail() {
  releaseSelection=null;releaseEpoch++;releaseFetchedAt=0;
  const dialog=$("release-dialog");
  if(dialog.open) dialog.close();
}
function renderReleaseDetail(data) {
  $("release-title").textContent=data.name+(data.release?" · v"+data.release:"");
  $("release-subtitle").textContent="Release adoption · "+({all:"All",client:"Clients",my:"Ours"}[data.scope]);
  $("release-zone").textContent=timezoneLabel();
  $("release-note").textContent="First heartbeat at or above release · new installations excluded · "+(data.catalog?.status||"catalog unavailable");
  $("release-start").textContent=formatSiteTime(data.published_at);
  $("release-now").textContent=formatSiteTime(data.now);
  $("release-completed-marker").hidden=!data.completed_at;
  $("release-completed").textContent=formatSiteTime(data.completed_at);
  $("release-duration-label").textContent=data.completed_at?"Time to complete":"Elapsed time";
  $("release-updated").textContent=data.eligible==null?"—":n(data.adopted)+" / "+n(data.eligible);
  $("release-percent").textContent=share(n(data.adopted),n(data.eligible));
  const start=Date.parse(data.published_at),end=Date.parse(data.now);
  const completed=Date.parse(data.completed_at);
  $("release-duration").textContent=Number.isFinite(start)&&Number.isFinite(end)?durationLabel((Number.isFinite(completed)?completed:end)-start):"—";
  const chart=$("release-chart");
  if(!data.release || !data.eligible || !Number.isFinite(start) || !Number.isFinite(end)) {
    chart.innerHTML="";
    chart.textContent=!data.release?"No verified stable release":"No eligible installations before release";
    return;
  }
  // Actual timestamps on a linear time axis; keep the complete release-to-now span.
  const width=820,height=335,left=52,right=794,top=28,bottom=275;
  const x=t=>left+(right-left)*Math.max(0,Math.min(1,(t-start)/Math.max(1,end-start)));
  const y=count=>bottom-(bottom-top)*count/data.eligible;
  const grid=[0,25,50,75,100].map(p=>{
    const yy=bottom-(bottom-top)*p/100;
    return '<line x1="'+left+'" x2="'+right+'" y1="'+yy+'" y2="'+yy+'" stroke="#304154" stroke-dasharray="3 4"/><text x="44" y="'+(yy+4)+'" text-anchor="end">'+p+'%</text>';
  }).join("");
  const points=(data.points||[]).map(p=>({time:Date.parse(p.at),count:n(p.updated)})).filter(p=>Number.isFinite(p.time)&&p.time>=start&&p.time<=end);
  let line="M"+left+" "+bottom;
  for(const p of points)line+=" H"+x(p.time)+" V"+y(p.count);
  line+=" H"+right;
  const area=line+" L"+right+" "+bottom+" Z";
  const ticks=Array.from({length:5},(_,i)=>{
    const date=new Date(start+(end-start)*i/4),xx=left+(right-left)*i/4;
    const day=new Intl.DateTimeFormat("en-GB",{timeZone:siteTimezone,day:"2-digit",month:"short"}).format(date);
    const clock=new Intl.DateTimeFormat("en-GB",{timeZone:siteTimezone,hour:"2-digit",minute:"2-digit",hourCycle:"h23"}).format(date);
    return '<text x="'+xx+'" y="296" text-anchor="middle">'+escapeHtml(day)+'</text><text x="'+xx+'" y="311" text-anchor="middle">'+escapeHtml(clock)+'</text>';
  }).join("");
  const marker=(xx,color,label,anchor)=>'<line x1="'+xx+'" x2="'+xx+'" y1="'+top+'" y2="'+bottom+'" stroke="'+color+'" stroke-width="1.5" stroke-dasharray="5 4"/><text x="'+xx+'" y="17" text-anchor="'+anchor+'" fill="'+color+'">'+label+'</text>';
  const completion=Number.isFinite(completed)?'<line class="release-completion-line" x1="'+x(completed)+'" x2="'+x(completed)+'" y1="'+top+'" y2="'+bottom+'" stroke="#82efc7" stroke-width="2" stroke-dasharray="5 4"><title>'+escapeHtml("Completed · "+formatSiteTime(data.completed_at))+'</title></line><circle cx="'+x(completed)+'" cy="'+top+'" r="4" fill="#82efc7"><title>'+escapeHtml("Completed · "+formatSiteTime(data.completed_at))+'</title></circle>':"";
  const completedX=x(completed), completeAnchor=completedX>right-175?"end":"start";
  const completeLabel=Number.isFinite(completed)?'<text x="'+(completedX+(completeAnchor==="end"?-8:8))+'" y="'+(top+20)+'" text-anchor="'+completeAnchor+'" fill="#82efc7" font-weight="600">Completed</text><text x="'+(completedX+(completeAnchor==="end"?-8:8))+'" y="'+(top+35)+'" text-anchor="'+completeAnchor+'" fill="#82efc7" font-size="11">'+escapeHtml(formatSiteTime(data.completed_at))+'</text>':"";

  // Every jump has the exact observation time and count; keyboard and pointer access.
  const dots=points.map(p=>{
    const label=formatSiteTime(p.time)+" · "+p.count+" / "+data.eligible+" · "+share(p.count,data.eligible);
    return '<circle class="release-point" tabindex="0" cx="'+x(p.time)+'" cy="'+y(p.count)+'" r="4" fill="#82efc7" aria-label="'+escapeHtml(label)+'"><title>'+escapeHtml(label)+'</title></circle>';
  }).join("");
  chart.innerHTML='<svg viewBox="0 0 '+width+' '+height+'" role="img" aria-label="Cumulative release adoption from publication to now" font-size="12" fill="#aebed1">'+grid+ticks+'<path d="'+area+'" fill="#50bba7" opacity=".12"/><path class="release-step-line" d="'+line+'" fill="none" stroke="#50bba7" stroke-width="2.5" stroke-linejoin="round"/>'+marker(left,"#699bd4","Release","start")+marker(right,"#aebed1","Now","end")+completion+completeLabel+dots+'<circle cx="'+right+'" cy="'+y(n(data.adopted))+'" r="4" fill="#82efc7"><title>'+escapeHtml("Now · "+share(n(data.adopted),data.eligible))+'</title></circle></svg>';
}
async function refreshReleaseDetail(scope) {
  if(!releaseSelection || !$("release-dialog").open)return;
  const product=releaseSelection.product,epoch=releaseEpoch;
  try {
    const data=await getJson(scopedPath("/api/release-detail?product="+encodeURIComponent(product),scope));
    if(epoch===releaseEpoch&&scope===statsScope&&releaseSelection?.product===product&&$("release-dialog").open){
      renderReleaseDetail(data);releaseFetchedAt=Date.now();
    }
  } catch(error) {
    if(epoch===releaseEpoch&&scope===statsScope&&releaseSelection?.product===product){
      $("release-note").textContent="Release history unavailable · "+error.message;
      releaseFetchedAt=Date.now();
    }
  }
}
const expandedCountries = new Set();
let countryTreeExpandedByDefault = false;
const collapsedCountries = new Set();
function isCountryExpanded(key) {
  return countryTreeExpandedByDefault ? !collapsedCountries.has(key) : expandedCountries.has(key);
}
function setAllCountriesExpanded(open) {
  countryTreeExpandedByDefault = open;
  expandedCountries.clear();
  collapsedCountries.clear();
  renderCountries(geoRows);
}
let siteTimezone = "UTC", timezoneFallback = true;

function formatSiteTime(value) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("en-GB", {
    timeZone:siteTimezone, day:"2-digit", month:"short", year:"numeric",
    hour:"2-digit", minute:"2-digit", second:"2-digit", hourCycle:"h23"
  }).format(new Date(value));
}
function timezoneLabel() {
  return siteTimezone + (timezoneFallback ? " (fallback: LXC timezone unavailable)" : "");
}
function updateTimezone(data) {
  const changed = siteTimezone !== data.timezone || timezoneFallback !== Boolean(data.timezone_fallback);
  if (typeof data.timezone !== "string") return false;
  siteTimezone = data.timezone;
  timezoneFallback = Boolean(data.timezone_fallback);
  $("timezone").textContent = timezoneLabel();
  return changed;
}
const countryPalette = ["#699bd4", "#50bba7", "#e0ae72", "#a58bd4", "#d67f91", "#80c6e1", "#9ebc76", "#a0a8bd", "#7889a0"];

const productPalette = [...countryPalette, "#c58d64", "#83a5e6", "#ca90c7"];

function renderDonut(entries, {donutId, legendId, totalId, palette, limit, emptyLabel}) {
  entries = entries.filter(r => r.count > 0).sort((a,b) => b.count-a.count || a.name.localeCompare(b.name));
  const total = entries.reduce((sum,r) => sum+r.count, 0);
  const visible = entries.slice(0,limit);
  if (entries.length > limit) visible.push({name:"Other", count:entries.slice(limit).reduce((sum,r)=>sum+r.count,0)});
  const donut = $(donutId), legend = $(legendId);
  $(totalId).textContent = total;
  legend.replaceChildren();
  let start = 0;
  const stops = visible.map((r,i) => {
    const end = start + r.count / total * 100;
    const color = palette[i] || "hsl(" + ((i * 137.508) % 360) + " 55% 65%)";
    const stop = color + " " + start + "% " + end + "%";
    start = end;
    const line = document.createElement("div");
    line.className = "legend-row";
    const swatch = document.createElement("i");
    swatch.style.background = color;
    const name = document.createElement("span");
    name.textContent = r.name;
    name.title = r.name;
    const count = document.createElement("strong");
    count.textContent = r.count;
    const pct = document.createElement("small");
    pct.textContent = (r.count / total * 100).toFixed(1) + "%";
    line.append(swatch,name,count,pct);
    legend.append(line);
    return stop;
  });
  donut.style.background = stops.length ? "conic-gradient(" + stops.join(",") + ")" : "var(--border)";
  donut.setAttribute("aria-label", total ? visible.map(r=>r.name+": "+r.count+" installations").join("; ") : emptyLabel);
  if (!total) legend.textContent = "No data";
}

function renderProductChart(versions) {
  const products = new Map();
  // Each installation belongs to exactly one latest version within its product.
  for (const r of versions) {
    const key = r.product || r.name;
    const count = Math.max(0,Number(r.observed_installations)||0);
    if (!count) continue;
    if (!products.has(key)) products.set(key,{name:r.name || r.product,count:0});
    products.get(key).count += count;
  }
  $("product-count").textContent = products.size;
  renderDonut(Array.from(products.values()), {
    donutId:"product-donut", legendId:"product-legend", totalId:"product-donut-total",
    palette:productPalette, limit:Infinity, emptyLabel:"No product data"
  });
}

let geoMode = "observed_installations", geoArea = "world", geoRows = [];
const geoLabels = {observed_installations:"Installations", active_7d:"Active 7d", new_24h:"New 24h",new_7d:"New 7d",new_30d:"New 30d"};
const geoModeIds = {observed_installations:"geo-known-mode", active_7d:"geo-active-mode", new_24h:"geo-new24-mode",new_7d:"geo-new-mode",new_30d:"geo-new30-mode"};
const n = value => Math.max(0, Number(value) || 0);
const growthValue = value => n(value)>0?"+"+n(value):"—";
const share = (value,total) => total ? (value / total * 100).toFixed(1) + "%" : "—";
// Local 4:3 SVG flags (flag-icons 7.3.2, MIT). No OS emoji or network dependency.
const flagCodes = new Set(["AD","AE","AF","AG","AI","AL","AM","AO","AQ","AR","AS","AT","AU","AW","AX","AZ","BA","BB","BD","BE","BF","BG","BH","BI","BJ","BL","BM","BN","BO","BQ","BR","BS","BT","BV","BW","BY","BZ","CA","CC","CD","CF","CG","CH","CI","CK","CL","CM","CN","CO","CP","CR","CU","CV","CW","CX","CY","CZ","DE","DG","DJ","DK","DM","DO","DZ","EC","EE","EG","EH","ER","ES","ET","EU","FI","FJ","FK","FM","FO","FR","GA","GB","GD","GE","GF","GG","GH","GI","GL","GM","GN","GP","GQ","GR","GS","GT","GU","GW","GY","HK","HM","HN","HR","HT","HU","IC","ID","IE","IL","IM","IN","IO","IQ","IR","IS","IT","JE","JM","JO","JP","KE","KG","KH","KI","KM","KN","KP","KR","KW","KY","KZ","LA","LB","LC","LI","LK","LR","LS","LT","LU","LV","LY","MA","MC","MD","ME","MF","MG","MH","MK","ML","MM","MN","MO","MP","MQ","MR","MS","MT","MU","MV","MW","MX","MY","MZ","NA","NC","NE","NF","NG","NI","NL","NO","NP","NR","NU","NZ","OM","PA","PC","PE","PF","PG","PH","PK","PL","PM","PN","PR","PS","PT","PW","PY","QA","RE","RO","RS","RU","RW","SA","SB","SC","SD","SE","SG","SH","SI","SJ","SK","SL","SM","SN","SO","SR","SS","ST","SV","SX","SY","SZ","TC","TD","TF","TG","TH","TJ","TK","TL","TM","TN","TO","TR","TT","TV","TW","TZ","UA","UG","UM","UN","US","UY","UZ","VA","VC","VE","VG","VI","VN","VU","WF","WS","XK","YE","YT","ZA","ZM","ZW"]);
function countryFlag(code) {
  const normalized=String(code||"").toUpperCase();
  const flag=document.createElement("span");
  flag.className="country-flag";
  flag.setAttribute("aria-hidden","true");
  if (flagCodes.has(normalized)) {
    const image=document.createElement("img");
    image.src="/assets/flags/"+normalized.toLowerCase()+".svg";
    image.alt="";
    image.width=20; image.height=15;
    flag.append(image);
  } else {
    flag.className+=" unknown-flag";
    flag.textContent="—";
  }
  return flag;
}
let productFilter="all", productRows=[];
function renderProductTable(rows) {
  const scroll=$("product-overview-scroll"),previous=scroll.scrollTop||0;
  productRows=rows;
  const visible=rows.filter(r=>n(r.observed_installations)>0 && (productFilter==="all" || (productFilter==="agents" ? r.product.endsWith("_agent") : r.product.endsWith("_app"))))
    .sort((a,b)=>n(b.observed_installations)-n(a.observed_installations)||a.name.localeCompare(b.name));
  const total=visible.reduce((sum,r)=>sum+n(r.observed_installations),0);
  const max=Math.max(1,...visible.map(r=>n(r.observed_installations)));
  tableRows("product-rows",visible,r=>{
    const count=n(r.observed_installations);
    return '<tr><td class="product"><button type="button" class="product-detail-link" data-product="'+escapeHtml(r.product)+'">'+escapeHtml(r.name||r.product)+' <span aria-hidden="true">›</span></button></td><td><span class="geo-count"><strong>'+count+'</strong><span class="geo-bar"><i style="width:'+(count/max*100)+'%"></i></span></span></td><td>'+share(count,total)+'</td>'+
      ["active_24h","active_7d","active_30d","new_24h","new_7d","new_30d"].map(k=>'<td class="'+(k.startsWith("new_")?"growth-cell":"")+'">'+(k.startsWith("new_")?growthValue(r[k]):n(r[k]))+'</td>').join("")+'</tr>';
  },9);
  $("product-total").textContent=total;
  $("product-total-share").textContent=share(total,total);
  scroll.scrollTop=previous;
  for (const [id,key] of [["product-total-24","active_24h"],["product-total-7","active_7d"],["product-total-30","active_30d"],["product-total-new24","new_24h"],["product-total-new","new_7d"],["product-total-new30","new_30d"]]) $(id).textContent=visible.reduce((sum,r)=>sum+n(r[key]),0);
}
// Product drill-down is a subview of Products, with a product-scoped cache.
let detailProduct=null, detailName="", overviewScroll=0, overviewWindowScroll=0;
const detailExpansion=new Map();
function openProductDetail(product,name) {
  overviewScroll=$("product-overview-scroll").scrollTop||0;
  overviewWindowScroll=window.scrollY||0;
  detailProduct=product;detailName=name;
  $("product-detail-name").textContent=name;
  return setView("product-detail");
}
function closeProductDetail(){
  const job=setView("products");
  $("product-overview-scroll").scrollTop=overviewScroll;
  if(window.scrollY!==overviewWindowScroll)window.scrollTo({left:window.scrollX,top:overviewWindowScroll,behavior:"instant"});
  return job;
}
function detailExpanded(){
  if(!detailExpansion.has(detailProduct))detailExpansion.set(detailProduct,new Set());
  return detailExpansion.get(detailProduct);
}
function setAllDetailExpanded(open){
  const snapshot=viewCache.get(viewKey());
  if(!snapshot||activeView!=="product-detail")return;
  const expanded=detailExpanded();expanded.clear();
  if(open)for(const g of snapshot.data.countries)if(n(g.observed_installations)>0)expanded.add(g.country);
  renderProductDetail(snapshot.data);
}
function renderProductDetail(data){
  $("product-detail-name").textContent=data.name||detailName;
  $("product-detail-latest").textContent=data.latest?"Latest: "+data.latest:"Latest: —";
  $("product-detail-known").textContent=n(data.observed_installations);
  $("product-detail-active").textContent=n(data.active_7d);
  $("product-detail-active24").textContent=n(data.active_24h);
  $("product-detail-active30").textContent=n(data.active_30d);
  $("product-detail-country-count").textContent=n(data.country_count);
  $("product-detail-new").textContent="+"+n(data.new_7d);
  $("product-detail-new24").textContent="+"+n(data.new_24h);
  $("product-detail-new30").textContent="+"+n(data.new_30d);
  $("product-detail-current").textContent=data.current==null?"—":share(n(data.current),n(data.observed_installations));
  $("product-detail-current-count").textContent=data.current==null?"Release unknown":n(data.current)+" / "+n(data.observed_installations);
  const body=$("product-detail-countries"),scroll=$("product-detail-scroll"),previous=scroll.scrollTop||0;
  body.replaceChildren();
  const expanded=detailExpanded(),countries=(data.countries||[]).filter(g=>n(g.observed_installations)>0);
  if(!countries.length)body.innerHTML='<tr><td colspan="6" class="empty">No installations</td></tr>';
  for(const g of countries){
    const tr=document.createElement("tr");tr.className="country-summary-row";
    const cell=tr.insertCell(),btn=document.createElement("button");btn.type="button";btn.className="country-toggle";
    const label=document.createElement("span");label.textContent=countryName(g.country);
    btn.append(countryFlag(g.country),label);cell.append(btn);
    tr.insertCell().textContent=n(g.observed_installations);tr.insertCell().textContent=n(g.active_7d);
    for(const k of ["new_24h","new_7d","new_30d"]){const c=tr.insertCell();c.className="growth-cell";c.textContent=growthValue(g[k]);}body.append(tr);
    const children=(g.versions||[]).filter(v=>n(v.observed_installations)>0).map(v=>{
      const child=document.createElement("tr");child.className="country-product-row";
      const version=child.insertCell();version.className="version-child";
      const status=versionStatuses.find(s=>s.key===v.status)||versionStatuses[3];
      const dot=document.createElement("span");dot.className="version-dot";dot.style.background=status.color;dot.title=status.name;
      const text=document.createElement("span");text.textContent=v.version||"Unknown";version.append(dot,text);
      child.insertCell().textContent=n(v.observed_installations);child.insertCell().textContent=n(v.active_7d);
      for(const k of ["new_24h","new_7d","new_30d"]){const c=child.insertCell();c.className="growth-cell";c.textContent=growthValue(v[k]);}body.append(child);return child;
    });
    const update=()=>{const open=expanded.has(g.country);btn.setAttribute("aria-expanded",String(open));for(const child of children)child.hidden=!open;};
    btn.disabled=!children.length;
    btn.addEventListener("click",()=>{if(expanded.has(g.country))expanded.delete(g.country);else expanded.add(g.country);update();});
    update();
  }
  scroll.scrollTop=previous;
  $("product-detail-total").textContent=n(data.observed_installations);
  $("product-detail-total-active").textContent=n(data.active_7d);
  for(const [id,key] of [["new24","new_24h"],["new7","new_7d"],["new30","new_30d"]])$("product-detail-total-"+id).textContent=n(data[key]);
  renderProductDetailHistory(data.history||[]);
  tableRows("product-detail-recent",data.recent||[],r=>{
    const code=String(r.country||"").toUpperCase();
    const flag=flagCodes.has(code)?'<img class="recent-flag" src="/assets/flags/'+code.toLowerCase()+'.svg" alt="">':"";
    return '<tr><td>'+escapeHtml(formatSiteTime(r.registered_at))+'</td><td><span class="recent-country">'+flag+escapeHtml(countryName(code))+'</span></td><td>'+escapeHtml(r.version||"Unknown")+'</td></tr>';
  },3);
}
function renderProductDetailHistory(points){
  const chart=$("product-detail-history");
  if(!points.length){chart.textContent="No data";return;}
  const left=35,right=465,top=15,bottom=172;
  const step=Math.max(1,Math.ceil(Math.max(...points.map(p=>n(p.total_installations)))/4)),ceiling=step*4;
  const x=i=>left+(right-left)*i/Math.max(1,points.length-1),y=v=>bottom-(bottom-top)*v/ceiling;
  const axes=Array.from({length:5},(_,i)=>'<line x1="'+left+'" x2="'+right+'" y1="'+y(i*step)+'" y2="'+y(i*step)+'" stroke="#304154" stroke-dasharray="3 3"/><text x="29" y="'+(y(i*step)+4)+'" text-anchor="end">'+i*step+'</text>').join("");
  let line="M"+x(0)+" "+y(n(points[0].total_installations));
  for(let i=1;i<points.length;i++)line+=" H"+x(i)+" V"+y(n(points[i].total_installations));
  const ticks=points.map((p,i)=>i===0||i===points.length-1||i%7===0&&i<points.length-4?'<text x="'+x(i)+'" y="191" text-anchor="'+(i===0?"start":i===points.length-1?"end":"middle")+'">'+escapeHtml(dayLabel(p.day))+'</text>':"").join("");
  const hits=points.map((p,i)=>'<circle cx="'+x(i)+'" cy="'+y(n(p.total_installations))+'" r="3" tabindex="0" fill="#50bba7"><title>'+escapeHtml(p.day)+': '+n(p.total_installations)+' installations · +'+n(p.new_installations)+'</title></circle>').join("");
  chart.innerHTML='<svg viewBox="0 0 480 200" role="img" aria-label="Cumulative product registrations" fill="#aebed1" font-size="11">'+axes+ticks+'<path d="'+line+' L'+x(points.length-1)+' '+bottom+' L'+left+' '+bottom+' Z" fill="#50bba7" opacity=".14"/><path d="'+line+'" fill="none" stroke="#50bba7" stroke-width="2.5"/>'+hits+'</svg>';
}
function setProductFilter(filter) {
  productFilter=filter;
  for (const key of ["all","apps","agents"]) $("product-"+key).setAttribute("aria-pressed",String(key===filter));
  renderProductTable(productRows);
}
function renderTech(summary,history) {
  // Fixed protocol colors independent of ranking or scope.
  const v1=n(summary.protocol_v1),v2=n(summary.protocol_v2);
  renderDonut([{name:"Protocol v1",count:v1},{name:"Protocol v2",count:v2}],{
    donutId:"tech-donut",legendId:"tech-legend",totalId:"tech-donut-total",
    palette:v1>=v2?["#e0ae72","#50bba7"]:["#50bba7","#e0ae72"],limit:Infinity,emptyLabel:"No protocol data"});
  const points=history.slice(-30);
  const max=Math.max(1,...points.map(p=>n(p.heartbeats)));
  const width=720,height=260,left=42,right=708,top=18,bottom=230;
  const step=Math.max(1,Math.ceil(max/4)),ceiling=step*4;
  const band=(right-left)/Math.max(1,points.length);
  const y=v=>bottom-(bottom-top)*v/ceiling;
  const grid=Array.from({length:5},(_,i)=>'<line x1="'+left+'" x2="'+right+'" y1="'+y(i*step)+'" y2="'+y(i*step)+'" stroke="#304154"/><text x="36" y="'+(y(i*step)+4)+'" text-anchor="end">'+i*step+'</text>').join("");
  const bars=points.map((p,i)=>{
    const value=n(p.heartbeats),x=left+band*i;
    return '<g><rect x="'+(x+band*.14)+'" y="'+y(value)+'" width="'+band*.72+'" height="'+(bottom-y(value))+'" rx="2" fill="#699bd4"/><rect x="'+x+'" y="'+top+'" width="'+band+'" height="'+(bottom-top)+'" fill="transparent"><title>'+escapeHtml(p.day)+': '+value+' heartbeats</title></rect>'+
      (i%5===0||i===points.length-1?'<text x="'+(x+band/2)+'" y="250" text-anchor="middle">'+escapeHtml(dayLabel(p.day))+'</text>':"")+'</g>';
  }).join("");
  $("tech-history").innerHTML=points.length?'<svg viewBox="0 0 '+width+' '+height+'" role="img" aria-label="Daily accepted heartbeats" fill="#aebed1" font-size="11">'+grid+bars+'</svg>':"No data";
}
let activeView="products";
function renderUpdates(data) {
  $("updates24").textContent=n(data.updates_24h);
  $("updates7").textContent=n(data.updates_7d);
  $("updates30").textContent=n(data.updates_30d);
  $("updates-latest").textContent=share(n(data.latest_active),n(data.covered_active));
  $("updates-coverage").textContent=n(data.latest_active)+"/"+n(data.covered_active)+" · coverage "+n(data.covered_active)+"/"+n(data.active_7d);
  const catalog=data.catalog||{};
  $("updates-catalog").textContent="GitHub stable releases · "+(catalog.status||"unavailable")+(catalog.checked_at?" · "+formatSiteTime(catalog.checked_at):"")+" · — = no release or eligible cohort";
  tableRows("updates-products",data.products||[],r=>{
    const pct=r.eligible?100*n(r.adopted)/r.eligible:0;
    const adoption=r.eligible?'<span class="geo-count"><strong>'+pct.toFixed(1)+'%</strong><span class="geo-bar"><i style="width:'+pct+'%"></i></span></span>':"—";
    const delay=r.median_hours==null?"—":r.median_hours<24?r.median_hours+"h":(r.median_hours/24).toFixed(1)+"d";
    const release=r.release?'<strong title="'+escapeHtml(formatSiteTime(r.published_at))+'">'+escapeHtml(r.release)+'</strong>':"—";
    return '<tr><td class="product">'+escapeHtml(r.name)+'</td><td>'+release+'</td><td>'+adoption+'</td><td>'+(r.eligible?n(r.adopted)+"/"+r.eligible:"—")+'</td><td>'+delay+'</td><td>'+n(r.updates_7d)+'</td></tr>';
  },6);
  tableRows("updates-recent",data.recent||[],r=>{
    const code=String(r.country||"").toUpperCase();
    const flag=flagCodes.has(code)?'<img class="recent-flag" src="/assets/flags/'+code.toLowerCase()+'.svg" alt="">':'';
    return '<tr><td><span class="recent-country">'+flag+escapeHtml(countryName(code))+'</span></td><td>'+escapeHtml(r.name)+'</td><td>'+escapeHtml(r.from)+' → <strong class="update-to">'+escapeHtml(r.to)+'</strong></td><td>'+escapeHtml(formatSiteTime(r.received_at))+'</td></tr>';
  },4);
  const points=data.history||[], width=480,height=190,left=34,right=468,top=12,bottom=165;
  const step=Math.max(1,Math.ceil(Math.max(0,...points.map(p=>n(p.updates)))/4)), ceiling=step*4;
  const y=v=>bottom-(bottom-top)*v/ceiling, band=(right-left)/Math.max(1,points.length);
  const grid=Array.from({length:5},(_,i)=>'<line x1="'+left+'" x2="'+right+'" y1="'+y(i*step)+'" y2="'+y(i*step)+'" stroke="#304154"/><text x="28" y="'+(y(i*step)+3)+'" text-anchor="end">'+i*step+'</text>').join("");
  const bars=points.map((p,i)=>{
    const x=left+i*band,v=n(p.updates);
    return '<g><rect x="'+(x+band*.12)+'" y="'+y(v)+'" width="'+band*.76+'" height="'+(bottom-y(v))+'" rx="2" fill="#699bd4"/><rect x="'+x+'" y="'+top+'" width="'+band+'" height="'+(bottom-top)+'" fill="transparent"><title>'+escapeHtml(p.day)+': '+v+' updates</title></rect>'+
      (i%5===0||i===points.length-1?'<text x="'+(x+band/2)+'" y="181" text-anchor="middle">'+escapeHtml(dayLabel(p.day))+'</text>':"")+'</g>';
  }).join("");
  $("updates-history").innerHTML=points.length?'<svg viewBox="0 0 '+width+' '+height+'" role="img" aria-label="Daily upgrades" fill="#aebed1" font-size="10">'+grid+bars+'</svg>':"No data";
  const series=(data.products||[]).filter(r=>r.curve?.length);
  const sx=h=>left+(right-left)*h/168, sy=p=>bottom-(bottom-top)*p/100;
  const axes=[0,25,50,75,100].map(v=>'<line x1="'+left+'" x2="'+right+'" y1="'+sy(v)+'" y2="'+sy(v)+'" stroke="#304154"/><text x="28" y="'+(sy(v)+3)+'" text-anchor="end">'+v+'%</text>').join("")+
    Array.from({length:8},(_,i)=>'<text x="'+sx(i*24)+'" y="181" text-anchor="middle">'+i+'d</text>').join("");
  const legend=$("updates-legend");
  legend.replaceChildren();
  const lines=series.map((r,i)=>{
    const color=productPalette[i]||"hsl("+((i*137.508)%360)+" 55% 65%)";
    const name=document.createElement("span");name.className="update-legend-item";name.textContent=r.name;name.style.color=color;legend.append(name);
    const line=r.curve.map(p=>sx(p.hours)+","+sy(p.percent)).join(" ");
    return '<polyline points="'+line+'" fill="none" stroke="'+color+'" stroke-width="2"/>'+
      r.curve.map(p=>'<circle cx="'+sx(p.hours)+'" cy="'+sy(p.percent)+'" r="3.5" fill="'+color+'"><title>'+escapeHtml(r.name)+': '+p.percent+'% · '+(p.hours/24).toFixed(2)+'d</title></circle>').join("");
  }).join("");
  $("updates-speed").innerHTML=series.length?'<svg viewBox="0 0 '+width+' '+height+'" role="img" aria-label="Release adoption by elapsed time" font-size="10" fill="#aebed1">'+axes+lines+'</svg>':"No eligible release cohorts";
}
function clearUpdates() {
  for(const id of ["updates24","updates7","updates30","updates-latest"]) $(id).textContent="—";
  $("updates-coverage").textContent="Release coverage —";
  $("updates-catalog").textContent="Loading updates…";
  for(const id of ["updates-products","updates-recent","updates-history","updates-speed","updates-legend"]) $(id).innerHTML="";
}
function setView(view) {
  if(kpiSelection)closeKpi();
  if(view!=="versions"&&releaseSelection)closeReleaseDetail();
  activeView=view;
  for (const name of ["products","product-detail","countries","versions","updates","tech"]) {
    $("view-"+name).hidden = name !== view;
    if(name!=="product-detail")$("tab-"+name).setAttribute("aria-pressed",String(name===view||(name==="products"&&view==="product-detail")));
  }
  showCachedView();
  return load();
}
function setGeoMode(mode) {
  geoMode = mode;
  for (const key of Object.keys(geoModeIds)) $(geoModeIds[key]).setAttribute("aria-pressed",String(key===mode));
  renderCountries(geoRows);
}
function setGeoArea(area) {
  geoArea = area;
  $("geo-world").setAttribute("aria-pressed",String(area==="world"));
  $("geo-europe").setAttribute("aria-pressed",String(area==="europe"));
  renderGeoMap(geoRows);
}
function renderGeoMap(rows) {
  const geometry = typeof countryGeometry === "undefined" ? [] : countryGeometry;
  const counts = new Map(rows.map(r => [String(r.country),n(r[geoMode])]));
  const max = Math.max(0,...counts.values());
  const codes = new Set(geometry.map(r=>r[0]));
  const unmap = rows.filter(r=>!codes.has(r.country)).reduce((sum,r)=>sum+n(r[geoMode]),0);
  $("geo-map-title").textContent = geoLabels[geoMode]+" by country";
  $("geo-ranking-title").textContent = "Countries — by "+geoLabels[geoMode].toLowerCase();
  $("geo-map-max").textContent = max;
  $("geo-map-unmapped").textContent = unmap ? unmap+" outside map coverage" : "";
  const box = geoArea === "europe" ? "382 25 195 118" : "0 0 900 365";
  const paths = geometry.map(([code,region,name,path])=>{
    const value = counts.get(code)||0;
    const light = max && value ? .28 + .72*Math.sqrt(value/max) : 0;
    const rgb = [48,65,84].map((base,i)=>Math.round(base+([105,155,212][i]-base)*light)).join(",");
    return '<path d="'+path+'" fill="rgb('+rgb+')" stroke="#202b39" stroke-width=".5" fill-rule="evenodd"><title>'+escapeHtml(countryName(code)==="Unknown"||code==="-99"?name:countryName(code))+': '+value+'</title></path>';
  });
  $("geo-map").innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="'+box+'" role="img" aria-label="'+escapeHtml(geoLabels[geoMode]+' by country, '+geoArea)+'">'+paths.join("")+'</svg>';
  const byRegion = new Map(geometry.filter(r=>r[0]!=="-99").map(r=>[r[0],r[1]]));
  const regions = new Map();
  for (const row of rows) {
    const region = byRegion.get(row.country) || "Other / unmapped";
    regions.set(region,(regions.get(region)||0)+n(row[geoMode]));
  }
  $("geo-region-caption").textContent = geoLabels[geoMode];
  renderDonut(Array.from(regions,([name,count])=>({name,count})),{
    donutId:"geo-region-donut",legendId:"geo-region-legend",totalId:"geo-region-total",
    palette:countryPalette,limit:Infinity,emptyLabel:"No data"});
}
function renderGeoTrend(history) {
  const points = history.slice(-7);
  const first = n(points[0]?.total_installations), last = n(points[points.length-1]?.total_installations);
  $("geo-trend-total").textContent = last;
  const delta = last-first;
  $("geo-trend-growth").textContent = (delta>=0?"+":"")+delta+" · "+(first?(delta>=0?"+":"")+(delta/first*100).toFixed(1)+"%":"—");
  if (!points.length) { $("geo-trend").textContent="No data"; return; }
  const max = Math.max(1,...points.map(p=>n(p.total_installations)));
  const min = Math.min(...points.map(p=>n(p.total_installations)));
  const floor = Math.max(0,min-Math.max(1,Math.ceil((max-min)*.15))), ceiling = Math.max(floor+1,max+1);
  const x = i=>28+258*i/Math.max(1,points.length-1), y = value=>99-82*(value-floor)/(ceiling-floor);
  const line = points.map((p,i)=>x(i).toFixed(1)+","+y(n(p.total_installations)).toFixed(1)).join(" ");
  const ticks = [floor,Math.round((floor+ceiling)/2),ceiling].filter((v,i,a)=>a.indexOf(v)===i);
  const grid = ticks.map(v=>'<line x1="28" x2="286" y1="'+y(v)+'" y2="'+y(v)+'" stroke="#304154"/><text x="24" y="'+(y(v)+3)+'" text-anchor="end">'+v+'</text>').join("");
  const dots = points.map((p,i)=>'<circle cx="'+x(i)+'" cy="'+y(n(p.total_installations))+'" r="2.8" fill="#699bd4"><title>'+escapeHtml(p.day)+': '+n(p.total_installations)+'</title></circle>').join("");
  const labels = points.map((p,i)=>i===0||i===points.length-1||i===Math.floor(points.length/2)?'<text x="'+x(i)+'" y="114" text-anchor="'+(i===0?"start":i===points.length-1?"end":"middle")+'">'+escapeHtml(dayLabel(p.day))+'</text>':"").join("");
  // Full-height day bands select the nearest sample, not just its tiny dot.
  const hits = points.map((p,i)=>{
    const cx=x(i), cy=y(n(p.total_installations));
    const left=i===0?28:(x(i-1)+cx)/2;
    const right=i===points.length-1?286:(cx+x(i+1))/2;
    const tx=Math.max(29,Math.min(180,cx-53));
    const ty=Math.max(1,Math.min(72,cy<45?cy+8:cy-37));
    const value=n(p.total_installations), date=escapeHtml(p.day);
    return '<g class="geo-trend-hit" tabindex="0" role="img" aria-label="'+date+': '+value+' installations">'+
      '<rect class="geo-trend-target" x="'+left+'" y="0" width="'+(right-left)+'" height="105" fill="transparent"/>'+
      '<g class="geo-trend-tooltip" pointer-events="none">'+
      '<line x1="'+cx+'" x2="'+cx+'" y1="17" y2="99" stroke="#aebed1" stroke-dasharray="3 3"/>'+
      '<circle cx="'+cx+'" cy="'+cy+'" r="4.5" fill="#699bd4" stroke="#e9f0f7" stroke-width="1.5"/>'+
      '<rect x="'+tx+'" y="'+ty+'" width="106" height="31" rx="4" fill="#111b29" stroke="#516277"/>'+
      '<text x="'+(tx+6)+'" y="'+(ty+12)+'" fill="#aebed1">'+date+'</text>'+
      '<text x="'+(tx+6)+'" y="'+(ty+25)+'" fill="#e9f0f7" font-weight="700">'+value+' installations</text></g></g>';
  }).join("");
  $("geo-trend").innerHTML = '<svg viewBox="0 0 300 120" role="img" aria-label="Total installations over last 7 days" font-size="10" fill="#aebed1">'+grid+'<polygon points="28,99 '+line+' '+x(points.length-1)+',99" fill="#699bd4" opacity=".12"/><polyline points="'+line+'" fill="none" stroke="#699bd4" stroke-width="2"/>'+dots+labels+hits+'</svg>';
}
function renderCountries(rows) {
  geoRows = rows;
  const body = $("countries");
  body.innerHTML = "";
  const total = rows.reduce((sum,row)=>sum+n(row.observed_installations),0);
  const active = rows.reduce((sum,row)=>sum+n(row.active_7d),0);
  const fresh = rows.reduce((sum,row)=>sum+n(row.new_7d),0);
  const countries = rows.filter(r=>countryName(r.country)!=="Unknown");
  const freshCountries = countries.filter(r=>r.first_seen && Date.parse(r.first_seen)>=Date.now()-7*86400000).length;
  $("geo-country-count").textContent = countries.length;
  $("geo-new-countries").textContent = "+"+freshCountries+" in last 7 days";
  $("geo-known").textContent = total;
  $("geo-active").textContent = active;
  $("geo-active-share").textContent = share(active,total)+" of installations";
  $("geo-new").textContent = fresh;
  for(const [id,key] of [["geo-new24","new_24h"],["geo-new30","new_30d"],["geo-active24","active_24h"],["geo-active30","active_30d"],["geo-total-new24","new_24h"],["geo-total-new30","new_30d"]])$(id).textContent=rows.reduce((sum,r)=>sum+n(r[key]),0);
  $("geo-new-share").textContent = "Across "+rows.filter(r=>n(r.new_7d)>0).length+" reported countries";
  const newest = countries.filter(row=>row.first_seen).reduce((latest,row)=>!latest||new Date(row.first_seen)>new Date(latest.first_seen)?row:latest,null);
  $("country-newest-name").replaceChildren();
  if (newest) {
    const label=document.createElement("span");
    label.textContent=countryName(newest.country);
    $("country-newest-name").append(countryFlag(newest.country),label);
  } else $("country-newest-name").textContent="—";
  $("country-newest-first-seen").textContent = newest ? formatSiteTime(newest.first_seen) : "—";
  const max = Math.max(1,...rows.map(r=>n(r[geoMode])));
  const sorted = [...rows].sort((a,b)=>n(b[geoMode])-n(a[geoMode])||n(b.observed_installations)-n(a.observed_installations)||countryName(a.country).localeCompare(countryName(b.country)));
  if (!rows.length) body.innerHTML = '<tr><td class="empty" colspan="7">No data</td></tr>';
  for (const [rank,country] of sorted.entries()) {
    const count=n(country.observed_installations), key=String(country.country||"XX");
    const group=document.createElement("tr"); group.className="country-summary-row";
    const nameCell=group.insertCell(), toggle=document.createElement("button");
    toggle.type="button"; toggle.className="country-toggle";
    const rankLabel=document.createElement("span");
    rankLabel.className="country-rank"; rankLabel.textContent=(rank+1)+".";
    const countryLabel=document.createElement("span");
    countryLabel.textContent=countryName(key);
    toggle.append(rankLabel,countryFlag(key),countryLabel);
    const products=country.products||[];
    toggle.disabled=!products.length; nameCell.append(toggle);
    for (const [metric,value] of [["observed_installations",count],["share",share(count,total)],["active_7d",n(country.active_7d)],["new_24h",n(country.new_24h)],["new_7d",n(country.new_7d)],["new_30d",n(country.new_30d)]]) {
      const cell=group.insertCell();
      if(metric===geoMode) cell.innerHTML='<span class="geo-count"><strong>'+value+'</strong><span class="geo-bar"><i style="width:'+(value/max*100)+'%"></i></span></span>';
      else cell.textContent=metric.startsWith("new_")?growthValue(value):value;
      if(metric.startsWith("new_"))cell.className="growth-cell";
    }
    body.append(group);
    const details=products.map(product=>{
      const tr=document.createElement("tr"); tr.className="country-product-row";
      const name=tr.insertCell(); name.className="country-product-name"; name.textContent=product.name||product.product;
      tr.insertCell().textContent=n(product.observed_installations);
      tr.insertCell().textContent=share(n(product.observed_installations),total);
      tr.insertCell().textContent=n(product.active_7d);
      for(const k of ["new_24h","new_7d","new_30d"]){const c=tr.insertCell();c.className="growth-cell";c.textContent=growthValue(product[k]);}
      body.append(tr); return tr;
    });
    function update() {
      const open=isCountryExpanded(key); toggle.setAttribute("aria-expanded",String(open));
      for(const tr of details) tr.hidden=!open;
    }
    toggle.addEventListener("click",()=>{
      if (countryTreeExpandedByDefault) {
        if (collapsedCountries.has(key)) collapsedCountries.delete(key);
        else collapsedCountries.add(key);
      } else {
        if (expandedCountries.has(key)) expandedCountries.delete(key);
        else expandedCountries.add(key);
      }
      update();
    });
    update();
  }
  $("country-total").textContent=total;
  $("geo-total-share").textContent=share(total,total);
  $("geo-total-active").textContent=active;
  $("geo-total-new").textContent=fresh;
  renderGeoMap(rows);
}

function renderProtocol(summary) {
  const v1 = Number(summary.protocol_v1) || 0;
  const v2 = Number(summary.protocol_v2) || 0;
  const total = v1 + v2;
  const share = total ? v1 / total * 100 : 0;
  const pct1 = Math.round(share);
  const pct2 = 100 - pct1;
  $("protocol-v1-percent").textContent = "v1 " + (total ? "(" + pct1 + "%)" : "—");
  $("protocol-v2-percent").textContent = "v2 " + (total ? "(" + pct2 + "%)" : "—");
  $("protocol-v1-count").textContent = total ? String(v1) : "—";
  $("protocol-v2-count").textContent = total ? String(v2) : "—";
  $("protocol-v1-bar").style.width = share + "%";
  $("protocol-v2-bar").style.width = (total ? 100 - share : 0) + "%";
  $("protocol-bar").setAttribute("aria-label", total
    ? "v1: " + v1 + " installations (" + pct1 + "%); v2: " + v2 + " installations (" + pct2 + "%)"
    : "No protocol data");
}

function formatLastHeartbeat(value) {
  if (!value) {
    return { relative: "—", exact: "No data" };
  }

  const date = new Date(value);
  const deltaSeconds = Math.max(0, Math.floor((Date.now() - date.getTime()) / 1000));

  let relative;
  if (deltaSeconds < 60) {
    relative = "just now";
  } else if (deltaSeconds < 3600) {
    relative = Math.floor(deltaSeconds / 60) + " min ago";
  } else if (deltaSeconds < 86400) {
    relative = Math.floor(deltaSeconds / 3600) + " h ago";
  } else {
    relative = Math.floor(deltaSeconds / 86400) + " d ago";
  }

  return {
    relative,
    exact: formatSiteTime(date)
  };
}

function dayLabel(day) {
  return day.slice(8, 10) + "." + day.slice(5, 7);
}

function renderChart(points) {
  const chart = $("chart");
  chart.innerHTML = "";

  if (!points.length) {
    chart.textContent = "No data";
    return;
  }

  const maxTotal = Math.max(1, ...points.map((p) => Number(p.total_installations) || 0));
  const step = Math.max(1, Math.ceil(maxTotal / 4));
  const ceiling = step * 4;
  points.forEach((point, index) => {
    const total = Math.max(0, Number(point.total_installations) || 0);
    const active = Math.max(0, Math.min(total, Number(point.active_installations) || 0));
    const inactive = total - active;

    const day = document.createElement("div");
    day.className = "day-wrap";
    day.title = point.day + " · Total: " + total + " · Active 7d: " + active + " · Inactive: " + inactive;
    day.setAttribute("aria-label", day.title);
    day.setAttribute("tabindex", "0");

    const bars = document.createElement("div");
    bars.className = "bars";
    const column = document.createElement("div");
    column.className = "stacked-column";
    column.style.height = (total / ceiling * 100) + "%";
    // Flex column-reverse places inactive at the baseline and active above it.
    for (const [kind, count] of [["inactive", inactive], ["active", active]]) {
      const segment = document.createElement("div");
      segment.className = "stacked-segment " + kind + "-segment";
      segment.style.height = (total ? count / total * 100 : 0) + "%";
      column.appendChild(segment);
    }
    bars.appendChild(column);
    // Anchor labels to the upper edge of each segment, outside the clipped
    // column. Separate labels when the active segment is very short.
    if (total > 0) {
      const inactiveTop = inactive / ceiling * 100;
      const totalTop = total / ceiling * 100;
      for (const [kind, count, bottom] of [
        ["inactive", inactive, "calc(" + inactiveTop + "% + 2px)"],
        ["active", active, "max(calc(" + totalTop + "% + 2px), calc(" + inactiveTop + "% + 13px))"]
      ]) {
        const value = document.createElement("span");
        value.className = "stacked-value " + kind + "-value";
        value.textContent = String(count);
        value.style.bottom = bottom;
        value.setAttribute("aria-hidden", "true");
        bars.appendChild(value);
      }
    }
    day.appendChild(bars);

    const label = document.createElement("span");
    label.className = "day-label";
    if (index === 0 || index === points.length - 1 ||
        (index % 7 === 0 && points.length - 1 - index >= 4)) {
      label.textContent = dayLabel(point.day);
    }
    day.appendChild(label);
    chart.appendChild(day);
  });

  const axis = document.createElement("div");
  axis.className = "history-axis";
  axis.setAttribute("aria-hidden", "true");
  for (let i = 0; i <= 4; i++) {
    const line = document.createElement("div");
    line.className = "history-gridline";
    line.style.bottom = (i * 25) + "%";
    const tick = document.createElement("span");
    tick.textContent = String(i * step);
    line.appendChild(tick);
    axis.appendChild(line);
  }
  chart.appendChild(axis);
}

// Every dashboard KPI has one on-demand dynamics dialog.
const kpiDefinitions={
  known:["total","Total"],"product-count":["products","Products"],
  "product-new24":["new_24h","New 24h"],"product-new":["new_7d","New 7d"],"product-new30":["new_30d","New 30d"],
  active24:["active_24h","Active 24h"],active7:["active_7d","Active 7d"],active30:["active_30d","Active 30d"],
  "product-detail-known":["total","Total"],"product-detail-country-count":["countries","Countries"],
  "product-detail-new24":["new_24h","New 24h"],"product-detail-new":["new_7d","New 7d"],"product-detail-new30":["new_30d","New 30d"],
  "product-detail-active24":["active_24h","Active 24h"],"product-detail-active":["active_7d","Active 7d"],"product-detail-active30":["active_30d","Active 30d"],"product-detail-current":["current_share","Up to date"],
  "geo-known":["reported_total","Total"],"geo-country-count":["countries","Countries"],
  "geo-new24":["new_24h","New 24h"],"geo-new":["new_7d","New 7d"],"geo-new30":["new_30d","New 30d"],
  "geo-active24":["active_24h","Active 24h"],"geo-active":["active_7d","Active 7d"],"geo-active30":["active_30d","Active 30d"],
  "version-known":["reported_total","Total"],"version-product-count":["reporting_products","Products"],"version-current":["current","Up to date"],"version-outdated":["outdated","Outdated"],
  updates24:["updates_24h","Updates 24h"],updates7:["updates_7d","Updates 7d"],updates30:["updates_30d","Updates 30d"],"updates-latest":["latest_active_share","Latest version · active 7d"],
  heartbeats:["heartbeats","Heartbeats"],"heartbeats-today":["heartbeats_today","Heartbeats today"],"last-heartbeat":["last_heartbeat","Last heartbeat"],"protocol-v1-percent":["protocol","Telemetry Protocol"]
};
let kpiSelection=null,kpiEpoch=0,kpiDays=30,kpiFetchedAt=0;
const kpiCache=new Map(),kpiJobs=new Map();
const kpiKey=()=>[statsScope,kpiSelection?.product||"",kpiSelection?.metric||"",kpiDays].join(":");
function closeKpi(){
  kpiSelection=null;kpiEpoch++;kpiFetchedAt=0;
  if($("kpi-dialog").open)$("kpi-dialog").close();
}
function openKpi(id){
  const [metric,title]=kpiDefinitions[id];
  if(!viewCache.has(viewKey()))return;
  kpiSelection={metric,title,product:activeView==="product-detail"?detailProduct:null};
  kpiEpoch++;kpiFetchedAt=0;
  $("kpi-title").textContent=title;
  $("kpi-context").textContent=(kpiSelection.product?detailName+" · ":"")+({all:"All",client:"Clients",my:"Ours"}[statsScope])+" · "+timezoneLabel();
  if(!$("kpi-dialog").open)$("kpi-dialog").showModal();
  return refreshKpi(true);
}
function setKpiDays(days){
  kpiDays=days;kpiEpoch++;kpiFetchedAt=0;
  for(const d of [7,14,30])$("kpi-range-"+d).setAttribute("aria-pressed",String(d===days));
  return refreshKpi(true);
}
function kpiFormat(value,unit){
  if(value==null)return "—";
  if(unit==="percent")return Number(value).toFixed(1)+"%";
  if(unit==="seconds")return Math.round(value).toLocaleString("en-US")+" s";
  return Number(value).toLocaleString("en-US");
}
function renderKpi(data){
  const unit=data.unit||"count", points=data.points||[];
  $("kpi-value").textContent=kpiFormat(data.value,unit);
  $("kpi-note").textContent=data.note||"";
  const chart=$("kpi-chart"),valid=points.filter(p=>p.value!=null);
  if(!valid.length){chart.innerHTML="";chart.textContent="No historical data";}
  else{
    const left=58,right=780,top=20,bottom=250;
    const max=Math.max(1,...valid.map(p=>n(p.value))),step=Math.max(1,Math.ceil(max/4));
    const ceiling=unit==="percent"?100:step*4;
    const x=i=>left+(right-left)*i/Math.max(1,points.length-1),y=v=>bottom-(bottom-top)*v/ceiling;
    const grid=Array.from({length:5},(_,i)=>{const v=ceiling*i/4,yy=y(v);return '<line x1="'+left+'" x2="'+right+'" y1="'+yy+'" y2="'+yy+'" stroke="#304154" stroke-dasharray="3 4"/><text x="51" y="'+(yy+4)+'" text-anchor="end">'+escapeHtml(kpiFormat(v,unit))+'</text>';}).join("");
    const bars=data.metric==="new_24h"||data.metric==="heartbeats_today"||data.metric==="updates_24h";
    const band=(right-left)/Math.max(1,points.length);
    const px=i=>bars?left+band*(i+.5):x(i);
    let path="",connected=false;
    for(const [i,p] of points.entries()){if(p.value==null){connected=false;continue;}path+=(connected?" L":" M")+x(i)+" "+y(n(p.value));connected=true;}
    const marks=points.map((p,i)=>{
      if(p.value==null)return "";
      const label=formatSiteTime(p.at)+" · "+kpiFormat(p.value,unit);
      return bars?'<rect tabindex="0" x="'+(px(i)-band*.36)+'" y="'+y(n(p.value))+'" width="'+band*.72+'" height="'+Math.max(0,bottom-y(n(p.value)))+'" fill="#50bba7"><title>'+escapeHtml(label)+'</title></rect>':
        '<circle tabindex="0" cx="'+x(i)+'" cy="'+y(n(p.value))+'" r="3.5" fill="#82efc7"><title>'+escapeHtml(label)+'</title></circle>';
    }).join("");
    const ticks=points.map((p,i)=>i===0||i===points.length-1||i%7===0&&i<points.length-4?'<text x="'+px(i)+'" y="272" text-anchor="'+(i===0?"start":i===points.length-1?"end":"middle")+'">'+escapeHtml(new Intl.DateTimeFormat("en-GB",{timeZone:siteTimezone,day:"2-digit",month:"short"}).format(new Date(p.at)))+'</text>':"").join("");
    chart.innerHTML='<svg viewBox="0 0 800 288" role="img" aria-label="Historical KPI dynamics" font-size="11" fill="#aebed1">'+grid+ticks+(bars?"":'<path d="'+path+'" fill="none" stroke="#50bba7" stroke-width="2.5"/>')+marks+'</svg>';
  }
  const showRecent=data.metric.startsWith("new_");
  $("kpi-recent-panel").hidden=!showRecent;
  if(showRecent)tableRows("kpi-recent",data.recent||[],r=>{
    const code=String(r.country||"").toUpperCase();
    const flag=flagCodes.has(code)?'<img class="recent-flag" src="/assets/flags/'+code.toLowerCase()+'.svg" alt="">':"";
    return '<tr><td>'+escapeHtml(formatSiteTime(r.at))+'</td><td>'+escapeHtml(r.product)+'</td><td><span class="recent-country">'+flag+escapeHtml(countryName(code))+'</span></td><td>'+escapeHtml(r.version||"Unknown")+'</td></tr>';
  },4);
}
async function refreshKpi(showCache=false){
  if(!kpiSelection||!$("kpi-dialog").open)return;
  const key=kpiKey(),epoch=kpiEpoch,selection=kpiSelection,days=kpiDays,scope=statsScope;
  const selected=()=>kpiSelection&&$("kpi-dialog").open&&epoch===kpiEpoch&&key===kpiKey();
  const cached=kpiCache.get(key);
  if(showCache){
    if(cached)renderKpi(cached);
    else{$("kpi-value").textContent="—";$("kpi-chart").innerHTML="";$("kpi-chart").textContent="Loading history…";$("kpi-note").textContent="";$("kpi-recent-panel").hidden=true;}
  }
  try{
    let job=kpiJobs.get(key);
    if(!job){
      const url=scopedPath("/api/kpi-history?metric="+encodeURIComponent(selection.metric)+"&days="+days+(selection.product?"&product="+encodeURIComponent(selection.product):""),scope);
      job=getJson(url).then(data=>{kpiCache.set(key,data);return data;}).finally(()=>kpiJobs.delete(key));
      kpiJobs.set(key,job);
    }
    const data=await job;
    if(selected()){renderKpi(data);kpiFetchedAt=Date.now();}
  }catch(error){
    if(selected()){$("kpi-note").textContent="History unavailable · "+error.message;kpiFetchedAt=Date.now();if(!cached)$("kpi-chart").textContent="History unavailable";}
  }
}

// At most one refresh per scope/view; switching never waits for an unrelated tab.
let statsScope = "client";
const viewCache = new Map(), jobs = new Map(), rendered = new Map();
let lastSummary = null, probeRunning = false;
const viewKey = (scope=statsScope,view=activeView,product=detailProduct) => scope+":"+view+(view==="product-detail"?":"+product:"");
const isSelected = (scope,view,product=detailProduct) => viewKey(scope,view,product)===viewKey();
function setStatsScope(scope) {
  if(scope!==statsScope&&kpiSelection)closeKpi();
  if(scope!==statsScope && releaseSelection){
    releaseEpoch++;clearReleaseDetail("Loading release history…");
  }
  statsScope=scope;
  for(const [key,id] of [["all","scope-all"],["client","scope-clients"],["my","scope-my"]])
    $(id).setAttribute("aria-pressed",String(scope===key));
  showCachedView();
  return load();
}
function scopedPath(path, scope) {
  return path + (path.includes("?") ? "&" : "?") + "scope=" + scope;
}
function renderSnapshot(scope,view,snapshot) {
  const {summary,data}=snapshot;
  const scrollX=window.scrollX,scrollY=window.scrollY;
  updateTimezone(summary);
  const lastHeartbeat=formatLastHeartbeat(summary.last_heartbeat);
  $("last-heartbeat").textContent=lastHeartbeat.relative;
  $("last-heartbeat-exact").textContent=lastHeartbeat.exact;
  if(view==="products"){
    $("known").textContent=summary.observed_installations;
    $("active24").textContent=summary.active_24h;
    $("active7").textContent=summary.active_7d;
    $("active30").textContent=summary.active_30d;
    renderProductChart(data.products);renderProductTable(data.products);
    $("product-new").textContent=data.products.reduce((sum,r)=>sum+n(r.new_7d),0);
    $("product-new24").textContent=n(summary.new_24h);
    $("product-new30").textContent=n(summary.new_30d);
    renderChart(data.history);
  }else if(view==="product-detail"){
    renderProductDetail(data);
  }else if(view==="countries"){
    renderCountries(data.countries);renderGeoTrend(data.history);
  }else if(view==="versions"){
    renderVersionTree(data.rows,data.catalog);
  }else if(view==="updates"){
    renderUpdates(data);
  }else if(view==="tech"){
    $("heartbeats").textContent=summary.heartbeats;
    $("heartbeats-today").textContent=summary.heartbeats_today;
    renderProtocol(summary);renderTech(summary,data.history);
  }
  if(window.scrollX!==scrollX||window.scrollY!==scrollY)
    window.scrollTo({left:scrollX,top:scrollY,behavior:"instant"});
  rendered.set(view,snapshot);
  $("view-"+view).setAttribute("data-load-state","ready");
  $("updated").textContent="Updated "+formatSiteTime(snapshot.at);
  lastSummary=JSON.stringify(summary);
}
function showCachedView(){
  const snapshot=viewCache.get(viewKey());
  if(snapshot){
    if(rendered.get(activeView)!==snapshot)renderSnapshot(statsScope,activeView,snapshot);
    else{
      $("view-"+activeView).setAttribute("data-load-state","ready");
      $("updated").textContent="Updated "+formatSiteTime(snapshot.at);
      lastSummary=JSON.stringify(snapshot.summary);
    }
  }else{
    $("view-"+activeView).setAttribute("data-load-state","loading");
    $("updated").textContent="Loading…";
    lastSummary=null;
  }
  $("refresh").disabled=jobs.has(viewKey());
}
async function fetchView(scope,view,product){
  const get=path=>getJson(scopedPath(path,scope));
  const summaryRequest=get("/api/summary");
  let dataRequest;
  if(view==="products")dataRequest=Promise.all([get("/api/products"),get("/api/installation-history?days=30")]).then(([products,history])=>({products,history}));
  else if(view==="product-detail")dataRequest=get("/api/product-detail?product="+encodeURIComponent(product));
  else if(view==="countries")dataRequest=Promise.all([get("/api/countries"),get("/api/installation-history?days=30")]).then(([countries,history])=>({countries,history}));
  else if(view==="versions")dataRequest=get("/api/version-status").catch(async()=>({rows:await get("/api/versions"),catalog:null}));
  else if(view==="updates")dataRequest=get("/api/updates");
  else dataRequest=get("/api/history?days=30").then(history=>({history}));
  const [summary,data]=await Promise.all([summaryRequest,dataRequest]);
  return {summary,data,at:new Date()};
}
async function pollSummary(){
  const scope=statsScope,view=activeView,product=detailProduct,key=viewKey(),previous=lastSummary;
  if(document.hidden||jobs.has(key)||probeRunning)return;
  probeRunning=true;
  try{
    const summary=await getJson(scopedPath("/api/summary",scope));
    if(!isSelected(scope,view,product)||jobs.has(key)||previous!==lastSummary)return;
    const snapshot=viewCache.get(key);
    const catalog=snapshot?.data?.catalog;
    const catalogDue=(view==="versions"||view==="updates"||view==="product-detail")&&
      (catalog?.status==="refreshing"||!snapshot||Date.now()-snapshot.at.getTime()>=60000);
    if(JSON.stringify(summary)!==previous||catalogDue)await load();
    else{
      $("last-heartbeat").textContent=formatLastHeartbeat(summary.last_heartbeat).relative;
      if(releaseSelection&&Date.now()-releaseFetchedAt>=30000)await refreshReleaseDetail(scope);
      if(kpiSelection&&Date.now()-kpiFetchedAt>=60000)await refreshKpi();
    }
  }catch(error){
    if(isSelected(scope,view,product)&&!jobs.has(key)&&previous===lastSummary){lastSummary=null;setStatus(false,"Unavailable");}
  }finally{probeRunning=false;}
}
async function load(){
  const scope=statsScope,view=activeView,product=detailProduct,key=viewKey(scope,view,product);
  const existing=jobs.get(key);
  if(existing){existing.queued=true;return existing.promise;}
  const job={queued:false,promise:null};
  jobs.set(key,job);
  $("refresh").disabled=true;
  job.promise=(async()=>{
    try{
      do{
        job.queued=false;
        try{
          const snapshot=await fetchView(scope,view,product);
          viewCache.set(key,snapshot);
          if(!isSelected(scope,view,product))break;
          renderSnapshot(scope,view,snapshot);setStatus(true,"Online");
          if(view==="versions"&&releaseSelection)await refreshReleaseDetail(scope);
          if(kpiSelection&&Date.now()-kpiFetchedAt>=60000)await refreshKpi();
        }catch(error){
          if(isSelected(scope,view,product)){
            lastSummary=null;console.error(error);setStatus(false,"Unavailable");
            $("updated").textContent=error.message;
            if(!viewCache.has(key))$("view-"+view).setAttribute("data-load-state","error");
          }
        }
      }while(job.queued&&isSelected(scope,view,product));
    }finally{
      jobs.delete(key);
      if(isSelected(scope,view,product))$("refresh").disabled=false;
    }
  })();
  return job.promise;
}

for (const name of ["products","countries","versions","updates","tech"]) $("tab-"+name).addEventListener("click",()=>setView(name));
$("product-rows").addEventListener("click",event=>{
  const button=event.target.closest?.(".product-detail-link");
  if(!button)return;
  const row=productRows.find(r=>r.product===button.dataset.product);
  if(row)return openProductDetail(row.product,row.name||row.product);
});
$("product-detail-back").addEventListener("click",closeProductDetail);
$("product-detail-expand").addEventListener("click",()=>setAllDetailExpanded(true));
$("product-detail-collapse").addEventListener("click",()=>setAllDetailExpanded(false));
for (const key of ["all","apps","agents"]) $("product-"+key).addEventListener("click",()=>setProductFilter(key));
for (const [mode,id] of Object.entries(geoModeIds)) $(id).addEventListener("click",()=>setGeoMode(mode));
$("geo-expand-all").addEventListener("click",()=>setAllCountriesExpanded(true));
$("geo-collapse-all").addEventListener("click",()=>setAllCountriesExpanded(false));
$("geo-world").addEventListener("click",()=>setGeoArea("world"));
$("geo-europe").addEventListener("click",()=>setGeoArea("europe"));
$("release-close").addEventListener("click",closeReleaseDetail);
$("release-dialog").addEventListener("cancel",event=>{event.preventDefault();closeReleaseDetail();});
$("release-dialog").addEventListener("click",event=>{
  const dialog=$("release-dialog");
  if(event.target!==dialog)return;
  const rect=dialog.getBoundingClientRect();
  if(event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom)closeReleaseDetail();
});
$("version-expand-all").addEventListener("click",()=>setAllVersionsExpanded(true));
$("version-collapse-all").addEventListener("click",()=>setAllVersionsExpanded(false));
$("scope-all").addEventListener("click", () => setStatsScope("all"));
$("scope-clients").addEventListener("click", () => setStatsScope("client"));
$("scope-my").addEventListener("click", () => setStatsScope("my"));
$("refresh").addEventListener("click", load);
for(const id of Object.keys(kpiDefinitions)){
  const card=$("kpi-"+id);
  card.addEventListener("click",()=>openKpi(id));
  card.addEventListener("keydown",event=>{if(event.key==="Enter"||event.key===" "){event.preventDefault();return openKpi(id);}});
}
$("kpi-close").addEventListener("click",closeKpi);
$("kpi-dialog").addEventListener("cancel",event=>{event.preventDefault();closeKpi();});
$("kpi-dialog").addEventListener("click",event=>{
  const dialog=$("kpi-dialog");if(event.target!==dialog)return;
  const rect=dialog.getBoundingClientRect();
  if(event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom)closeKpi();
});
for(const d of [7,14,30])$("kpi-range-"+d).addEventListener("click",()=>setKpiDays(d));
setStatsScope(statsScope);
setInterval(pollSummary, 5000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) pollSummary(); });
