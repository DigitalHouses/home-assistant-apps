"use strict";
(() => {
const $=id=>document.getElementById(id), rows=$("rows");
const params=new URLSearchParams(location.search);
const lang=params.get("lang")==="ru"?"ru":"en";
const theme=params.get("theme");
document.documentElement.lang=lang;
document.documentElement.dataset.dhLibUiTheme=["light","dark","auto"].includes(theme)?theme:"dark";
const t=lang==="ru"?{
 dateTime:"Дата / время",state:"Статус",states:{sent:"Подтверждено",queued:"В очереди",problem:"Проблема",sending:"Отправляется",cancelled:"Отменено",unknown:"Результат неизвестен"},
 truncated:"Текст сокращён. Полный текст — в подробностях.",heading:"СООБЩЕНИЯ",back:"← Приложение",close:"Закрыть сообщения",export:"Выгрузить отфильтрованную историю",
 search:"Поиск",follow:"Автопрокрутка",latest:"Последние",newer:"Новее",older:"Старее",all:"Все",details:"Подробности",message:"Сообщение",
 copy:"Копировать",copied:"Скопировано",empty:"Нет записей",noMatch:"Нет совпадений на этой странице",
 unavailable:"История недоступна",lost:"Нет связи с приложением",tooLarge:"Результат слишком велик. Уточните фильтры.",
 failed:"Не удалось выполнить операцию",pruned:"Запись больше недоступна",fallback:"UTC (временно: часовой пояс HA неизвестен)",
 newActivity:"Последние записи изменились",rebase:"История изменилась. Показаны последние записи.",invalid:"Фильтр или страница больше недоступны."
}:{
 dateTime:"Date / Time",state:"Status",states:{sent:"Confirmed",queued:"Queued",problem:"Problem",sending:"Sending",cancelled:"Cancelled",unknown:"Outcome unknown"},
 truncated:"Text shortened. Full text in Details.",heading:"MESSAGES",back:"← App",close:"Close messages",export:"Export filtered history",
 search:"Search",follow:"Auto-scroll",latest:"Latest",newer:"Newer",older:"Older",all:"All",details:"Details",message:"Message",
 copy:"Copy",copied:"Copied",empty:"No entries",noMatch:"No matches on this page",
 unavailable:"History unavailable",lost:"App connection lost",tooLarge:"Result too large. Narrow the filters.",
 failed:"Operation failed",pruned:"Record no longer available",fallback:"UTC (temporary: HA timezone unavailable)",
 newActivity:"Latest records changed",rebase:"History changed. Showing latest records.",invalid:"Filter or page no longer available."
};
for(const key of ["heading","back","export","latest","newer","older"])$(key).textContent=t[key];
$("search").placeholder=t.search;$("search").setAttribute("aria-label",t.search);
$("follow-label").textContent=t.follow;
$("dh-lib-journal-close").title=t.close;$("dh-lib-journal-close").setAttribute("aria-label",t.close);
let cursor=null,next=null,prior=[],candidates=[],epoch=0,timer=null,busy=false,closed=false,controller=null,config=null,configKey="",opened=null;
let entries=new Map(),zone="",notice="",available=false,latestRevision=null,newActivity=false;
const selections=new Map();
function status(message=""){ $("status").textContent=[zone,message].filter(Boolean).join(" · "); }
function controls(){
 $("latest").disabled=!cursor;
 $("newer").disabled=!cursor||!prior.length||!available;
 $("older").disabled=!next||!available;
 $("export").disabled=!available;
}
function query(){
 const p=new URLSearchParams({lang});
 if($("search").value)p.set("q",$("search").value);
 for(const [k,v] of selections)if(v)p.set("f."+k,v);
 return p;
}
function schedule(delay=2000){
 clearTimeout(timer);timer=null;
 if(!closed&&!document.hidden)timer=setTimeout(poll,delay);
}
function clearPage(){
 entries.clear();rows.replaceChildren();opened=null;candidates=[];next=null;available=false;controls();
 $("footer").textContent="";
}
function navigate(to,history){
 epoch++;controller?.abort();cursor=to;prior=history;notice="";
 clearPage();if(cursor)$("follow").checked=false;else{latestRevision=null;newActivity=false}
 schedule(0);
}
function reset(){navigate(null,[])}
function applyConfig(c){
 const key=JSON.stringify(c);
 if(key===configKey)return;
 if(config && (config.layout!==c.layout || config.status_columns!==c.status_columns || config.structured_details!==c.structured_details || config.wrap_messages!==c.wrap_messages)){entries.clear();rows.replaceChildren();opened=null}
 config=c;configKey=key;
 rows.dataset.layout=c.layout||"standard";
 rows.dataset.wrapMessages=String(c.wrap_messages===true);
 rows.dataset.statusColumns=String(c.status_columns===true);
 const columns=$("viewer-columns");
 if(columns){columns.hidden=c.layout!=="compact";$("column-message").textContent=t.message;$("column-details").textContent=t.details;columns.dataset.statusColumns=String(c.status_columns===true);for(const [id,label] of [["column-time",t.dateTime],["column-state",t.state]]){const el=$(id);if(el){el.hidden=!c.status_columns;el.textContent=label}}}
 for(const e of entries.values())e.key=null;
 $("heading").textContent=c.title;document.title=c.title;
 rows.setAttribute("aria-label",c.title);
 $("filters").replaceChildren();
 for(const f of c.filters||[]){
  const label=document.createElement("label"),select=document.createElement("select");
  label.textContent=f.label+" ";select.setAttribute("aria-label",f.label);
  const all=document.createElement("option");all.value="";all.textContent=t.all;select.append(all);
  for(const o of f.options){const opt=document.createElement("option");opt.value=o.value;opt.textContent=o.label;select.append(opt)}
  select.value=selections.get(f.key)||"";
  if(!select.value)selections.delete(f.key);
  select.onchange=()=>{selections.set(f.key,select.value);reset()};
  label.append(select);$("filters").append(label);
 }
}
function element(tag,value,className){
 const n=document.createElement(tag);if(value!==undefined)n.textContent=value;if(className)n.className=className;return n;
}
function button(label,display=label){
 const b=element("button",display);b.type="button";b.title=label;b.setAttribute("aria-label",label);return b;
}
function fieldText(fields){
 return (config.fields||[]).filter(f=>Object.hasOwn(fields||{},f.key)).map(f=>f.label+": "+fields[f.key]).join("\n");
}
function detailText(d){
 return [d.title,d.text,fieldText(d.fields),...(d.detail_rows||[]).map(r=>r.label+": "+r.value)].filter(Boolean).join("\n");
}
const statusIcons={sent:"✅",queued:"🟠",problem:"🔴",sending:"🔵",cancelled:"⚪",unknown:"🟡"};
function renderDetail(e,d){
 if(!d){e.full.textContent=t.pruned;return}
 const omit=config.structured_details&&config.wrap_messages&&e.row.preview_truncated===false;
 if(!config.structured_details){
  e.full.textContent=config.layout==="compact"?[e.row.timestamp,detailText(d)].join("\n"):detailText(d);return;
 }
 e.full.textContent=[e.row.timestamp,...(omit?[]:[d.title,d.text]),fieldText(d.fields)].filter(Boolean).join("\n");
 for(const r of d.detail_rows||[]){
  const line=element("span",undefined,"viewer-detail-row");
  line.append(element("span",r.label+": "),element("span",r.value,"viewer-tone-"+r.tone));
  e.full.append(line);
 }
}
async function requestDetail(id,signal){
 const p=new URLSearchParams({lang,id});
 const r=await fetch("./api/messages/detail?"+p,{cache:"no-store",signal,referrerPolicy:"no-referrer"});
 if(r.status===404)return null;
 if(!r.ok)throw Error("detail");
 return r.json();
}
async function copy(e){
 const current=epoch;
 try{
  const d=await requestDetail(e.row.id);
  if(current!==epoch||closed||document.hidden||entries.get(e.row.id)!==e)return;
  if(!d){status(t.pruned);return}
  const text=[e.row.timestamp,detailText(d)].join("\n");
  if(navigator.clipboard){await navigator.clipboard.writeText(text)}
  else{
   const input=element("textarea");input.value=text;document.body.append(input);
   input.select();const ok=document.execCommand("copy");input.remove();if(!ok)throw Error();
  }
  status(t.copied);
 }catch{if(current===epoch)status(t.failed)}
}
function create(row){
 const node=element("div",undefined,"entry"),time=element("span","","time"),content=element("div"),
 title=element("strong"),preview=element("div"),fields=element("div",undefined,"time"),
 details=element("details"),summary=element("summary",t.details),full=element("pre"),
 c=button(t.copy,"⧉"),truncated=element("div",t.truncated,"viewer-truncated");
 truncated.hidden=true;
 const compact=config.layout==="compact", hint=element("span",undefined,"viewer-summary"),state=element("span",undefined,"viewer-state");
 if(compact){
  content.className="viewer-message";preview.className="viewer-preview";
  details.className="viewer-details";summary.append(hint);details.append(summary,full,c);
  content.append(title,preview,truncated);
  if(config.status_columns){time.className="viewer-time";node.append(time,content,details,state)}else node.append(content,details);
 }else{
  details.append(summary,full);content.append(title,preview,fields,details);node.append(time,content,c);
 }
 const e={node,time,title,preview,fields,details,full,hint,truncated,state,row,key:null,detailRevision:null};
 c.onclick=()=>copy(e);
 details.addEventListener("toggle",()=>{
  if(details.open){
   if(opened&&opened!==e)opened.details.open=false;
   opened=e;schedule(0);
  }else if(opened===e){opened=null;e.full.textContent="";e.detailRevision=null}
 });
 return e;
}
function update(e,row){
 const key=JSON.stringify(row);
 if(e.key===key)return false;
 e.row=row;e.key=key;e.time.textContent=row.timestamp;e.title.textContent=row.title;
 e.truncated.hidden=!(config.wrap_messages===true&&row.preview_truncated===true);
 e.preview.textContent=row.preview;e.fields.textContent=fieldText(row.fields);
 e.hint.textContent=config.summary_field?(row.fields?.[config.summary_field]||""):"";
 e.hint.title=e.hint.textContent;
 if(config.status_columns){e.state.textContent=statusIcons[row.status];e.state.title=t.states[row.status];e.state.setAttribute("role","img");e.state.setAttribute("aria-label",t.states[row.status])}
 return true;
}
function render(data){
 const scroll=rows.scrollTop, follow=!cursor&&$("follow").checked;
 const wanted=new Set(data.rows.map(r=>r.id));
 let changed=false;
 for(const [id,e] of entries)if(!wanted.has(id)){
  if(opened===e)opened=null;e.node.remove();entries.delete(id);changed=true;
 }
 // Adapter returns oldest -> newest; preserve existing nodes, including expanded detail.
 let previous=null;
 for(const row of data.rows){
  let e=entries.get(row.id);
  if(!e){e=create(row);entries.set(row.id,e);changed=true}
  changed=update(e,row)||changed;
  const expected=previous?previous.nextSibling:rows.firstChild;
  if(expected!==e.node){rows.insertBefore(e.node,expected);changed=true}
  previous=e.node;
 }
 if(changed)rows.scrollTop=follow?rows.scrollHeight:scroll;
 $("footer").textContent=String(data.rows.length)+(data.rows.length?"":" · "+(cursor||data.has_more||$("search").value||[...selections.values()].some(Boolean)?t.noMatch:t.empty));
}
async function poll(){
 if(busy||closed||document.hidden)return;
 busy=true;const current=epoch;const c=new AbortController();controller=c;
 try{
  const p=query();
  if(cursor){
   p.set("cursor",cursor);
   for(const id of candidates)p.append("refresh_id",id);
  }
  const r=await fetch("./api/messages?"+p,{cache:"no-store",signal:c.signal,referrerPolicy:"no-referrer"});
  if(current!==epoch||closed||document.hidden)return;
  if(!r.ok){
   if(r.status===400&&(cursor||selections.size)){
    selections.clear();configKey="";navigate(null,[]);notice=t.invalid;return;
   }
   available=false;controls();
   status(r.status===503?t.unavailable:r.status===413?t.tooLarge:t.lost);
   $("footer").textContent=r.status===503?t.unavailable:t.failed;
   return;
  }
  const d=await r.json();
  if(current!==epoch||closed||document.hidden)return;
  if(d.rebase){
   if(cursor){navigate(null,[]);notice=t.rebase;return}
   available=false;controls();status(t.unavailable);return;
  }
  applyConfig(d.config);
  zone=d.timezone_fallback?t.fallback:d.timezone;
  candidates=d.candidate_ids;next=d.next_cursor;available=true;
  if(cursor&&latestRevision!==null&&latestRevision!==d.latest_revision)newActivity=true;
  latestRevision=d.latest_revision;
  render(d);controls();status(notice||(newActivity?t.newActivity:""));notice="";
  const e=opened;
  if(e&&e.details.open&&e.detailRevision!==e.row.revision){
   const rev=e.row.revision;
   const detail=await requestDetail(e.row.id,c.signal);
   if(current===epoch&&!closed&&!document.hidden&&opened===e&&e.row.revision===rev){
    renderDetail(e,detail);e.detailRevision=rev;
   }
  }
 }catch{
  if(current===epoch&&!closed&&!document.hidden&&!c.signal.aborted){available=false;controls();status(t.lost)}
 }finally{
  if(controller===c)controller=null;
  busy=false;
  if(!closed&&!document.hidden)schedule(current!==epoch?0:2000);
 }
}
$("latest").onclick=reset;
$("newer").onclick=()=>{if(prior.length)navigate(prior.at(-1),prior.slice(0,-1))};
$("older").onclick=()=>{if(next)navigate(next,[...prior,cursor].slice(-100))};
$("search").oninput=reset;
$("follow").onchange=()=>{if($("follow").checked){if(cursor)reset();else rows.scrollTop=rows.scrollHeight}};
rows.addEventListener("scroll",()=>{if(rows.scrollHeight-rows.scrollTop-rows.clientHeight>40)$("follow").checked=false});
$("export").onclick=async()=>{
 const current=epoch;
 try{
  const r=await fetch("./api/messages/export?"+query(),{cache:"no-store",referrerPolicy:"no-referrer"});
  if(current!==epoch||closed||document.hidden)return;
  if(!r.ok){status(r.status===413?t.tooLarge:r.status===503?t.unavailable:t.failed);return}
  const blob=await r.blob();
  if(current!==epoch||closed||document.hidden)return;
  const url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download="messages.txt";
  a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
 }catch{if(current===epoch)status(t.failed)}
};
document.addEventListener("visibilitychange",()=>{
 if(document.hidden){clearTimeout(timer);timer=null;controller?.abort()}
 else schedule(0);
});
window.addEventListener("pagehide",()=>{closed=true;clearTimeout(timer);controller?.abort()});
window.addEventListener("pageshow",()=>{if(closed){closed=false;schedule(0)}});
controls();schedule(0);
})();
