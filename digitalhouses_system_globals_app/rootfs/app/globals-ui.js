"use strict";
const PRODUCT="DigitalHouses/digitalhouses_system_globals_app", GLOBAL="DigitalHouses/Global/night_mode";
const $=id=>document.getElementById(id);
let latest, baseline={}, pending=false, stateRequest=0, restartWaiter=null;
const dirty=new Set(), edits=new Map();
async function initialize(){
let initial=null;
try{const response=await fetch("./api/state",{cache:"no-store"});if(response.ok)initial=await response.json()}catch{}
const locale=DHLibUI.createLocale({product:"digitalhouses_system_globals_app",haLanguage:initial?.ha_language,languages:["en","ru"].filter(id=>Object.hasOwn(DHGlobalsCatalogs,id))});
const theme=DHLibUI.createTheme({product:"digitalhouses_system_globals_app"});
// Migrate the previous product preference once, without overriding the common key.
try{
  const key="dh-lib-ui-theme:digitalhouses_system_globals_app";
  const old=localStorage.getItem("dh-system-globals-ui-theme");
  if(localStorage.getItem(key)===null&&["auto","light","dark"].includes(old))theme.setMode(old);
  if(localStorage.getItem(key)!==null||old==="auto")localStorage.removeItem("dh-system-globals-ui-theme");
}catch{}

const catalogs=DHGlobalsCatalogs;
const words=catalogs.en;
const tr=key=>catalogs[locale.language]?.[key]??catalogs.en[key]??key;

function markDirty(id){dirty.add(id);edits.set(id,(edits.get(id)||0)+1)}
const numeric={brightness:"Яркость",volume:"Громкость",transition_seconds:"Плавный переход"};
const flags={voice_notifications_enabled:"Голосовые уведомления",noncritical_sound_notifications_enabled:"Некритические звуки"};
const esc=s=>String(s);
function option(v,t){const o=document.createElement("option");o.value=v;o.textContent=t;return o}
function field(form,label,name,type,attrs={}){const row=document.createElement("div");row.className="dh-lib-ui-field";const l=document.createElement("label");l.className="dh-lib-ui-field-label";l.textContent=label;const control=document.createElement("div");control.className="dh-lib-ui-field-control";const i=document.createElement(type==="select"?"select":"input");i.className="dh-lib-ui-"+(type==="select"?"select":type==="color"?"color":"input");i.id=form.id+"-"+name;l.htmlFor=i.id;i.name=name;if(type!=="select")i.type=type;for(const[k,v]of Object.entries(attrs))i.setAttribute(k,v);control.append(i);row.append(l,control);form.append(row);return i}
function bool(form,name,label){const el=field(form,label,name,"select");for(const [v,t] of [["","Не задано"],["true","Вкл."],["false","Выкл."]])el.append(option(v,t))}
function makeProfile(mode){const f=document.createElement("form");f.id=mode+"Form";f.className="dh-lib-ui-form dh-lib-ui-panel profile-panel";const h=document.createElement("h3"),symbol=document.createElement("span"),title=document.createElement("span");
symbol.className="profile-symbol "+mode;symbol.setAttribute("aria-hidden","true");symbol.textContent=mode==="day"?"☀":"☾";title.textContent=mode==="day"?"Дневной профиль":"Ночной профиль";h.append(symbol,title);f.append(h);
const sliders=[];
function unit(input,text){const u=document.createElement("span");u.className="dh-lib-ui-unit";u.textContent=text;input.parentElement.append(u)}
for(const[k,l]of Object.entries(numeric)){
  const i=field(f,l,k,"number",{min:"0",step:k==="transition_seconds"?"any":"1",...(k==="transition_seconds"?{}:{max:"100"})});
  i.parentElement.classList.add("numeric-control");
  unit(i,k==="transition_seconds"?"s":"%");
  if(k==="transition_seconds")continue;
  const range=document.createElement("input");range.type="range";range.min="0";range.max="100";range.step="1";range.className="dh-lib-ui-slider";range.dataset.for=k;
  range.setAttribute("aria-label",tr(l));i.parentElement.prepend(range);
  const sync=()=>{range.value=i.value===""?"0":i.value;range.dataset.unset=String(i.value==="");range.setAttribute("aria-valuetext",i.value===""?tr("Не задано"):i.value+"%")};
  range.addEventListener("input",()=>{i.value=range.value;sync()});
  i.addEventListener("input",sync);i.addEventListener("change",sync);
  sliders.push({range,sync,label:l});sync();
}
f.syncSliders=()=>{for(const item of sliders){item.range.setAttribute("aria-label",tr(item.label));item.sync()}};
const c=field(f,"Температура цвета","color_temp_kelvin","number",{min:"2000",max:"6000",step:"1"});c.parentElement.classList.add("numeric-control","temperature-control");unit(c,"K");
const picker=field(f,"RGB","picker","color");picker.parentElement.classList.add("rgb-control");
const hex=document.createElement("output");hex.className="rgb-hex";hex.setAttribute("for",picker.id);picker.parentElement.append(hex);
const rgb=document.createElement("input");rgb.type="hidden";rgb.name="rgb_color";f.append(rgb);
const clear=document.createElement("button");clear.type="button";clear.className="dh-lib-ui-button dh-lib-ui-icon-button";clear.setAttribute("aria-label","Очистить RGB профиля");clear.append(DHLibUI.createIcon("close",{size:16}));picker.parentElement.append(clear);
function colorStatus(){picker.setAttribute("aria-label",tr(rgb.value?"Выбрать цвет RGB":"RGB не задан"));clear.disabled=!rgb.value;picker.style.opacity=rgb.value?"1":".5";hex.textContent=rgb.value?rgb.value.toUpperCase():"—";clear.title=tr(rgb.value?"Сбросить RGB":"RGB не задан");clear.setAttribute("aria-label",tr("Очистить RGB профиля"))}
function chooseColor(){rgb.value=picker.value;markDirty(f.id);colorStatus()}
picker.addEventListener("input",chooseColor);picker.addEventListener("change",chooseColor);
clear.addEventListener("click",()=>{rgb.value="";picker.value="#000000";markDirty(f.id);colorStatus()});
f.colorStatus=colorStatus;colorStatus();
for(const[k,l]of Object.entries(flags))bool(f,k,l);const b=document.createElement("button");b.className="dh-lib-ui-button dh-lib-ui-primary";b.textContent="Сохранить";const actions=document.createElement("div");actions.className="dh-lib-ui-actions";actions.append(b);f.append(actions);$("profiles").append(f);
f.addEventListener("input",()=>markDirty(f.id));f.addEventListener("change",()=>markDirty(f.id));f.addEventListener("submit",e=>{e.preventDefault();const value={};for(const k of Object.keys(numeric))value[k]=f.elements[k].value===""?null:Number(f.elements[k].value);for(const k of Object.keys(flags))value[k]=f.elements[k].value===""?null:f.elements[k].value==="true";value.color_temp_kelvin=c.value===""?null:Number(c.value);value.rgb_color=rgb.value===""?null:[1,3,5].map(i=>parseInt(rgb.value.slice(i,i+2),16));
const patch={};for(const k of [...Object.keys(numeric),...Object.keys(flags),"color_temp_kelvin","rgb_color"])if(JSON.stringify(value[k])!==JSON.stringify(baseline[f.id]?.[k]))patch[k]=value[k];send(PRODUCT+"/profiles/set",{[mode]:patch},f.id)});
}
makeProfile("day");makeProfile("night");
function populate(f,values){if(dirty.has(f.id))return;baseline[f.id]=structuredClone(values);for(const[k,v]of Object.entries(values)){const e=f.elements[k];if(!e)continue;e.value=k==="rgb_color"&&v?"#"+v.map(n=>n.toString(16).padStart(2,"0")).join(""):v===null?"":String(v)}if(f.elements.picker){f.elements.picker.value=f.elements.rgb_color.value||"#000000";f.colorStatus();f.syncSliders()}}
function render(v){latest=v;renderChrome(v);renderMode(v.state.night_mode);$("card").textContent=v.card.state==="idle"?"":v.card.state+(v.card.operation?" · "+v.card.operation:"")+(v.card.error?" · "+v.card.error:"");populate($("config"),v.state.config);for(const m of ["day","night"])populate($(m+"Form"),v.state.profiles[m]);$("gates").replaceChildren();for(const[k,ready]of Object.entries(v.gates)){const p=document.createElement("p");p.className="dh-lib-ui-indicator";p.dataset.tone=ready?"ok":"error";const d=v.diagnostics[k];p.textContent=k+": "+(ready?"ON":"OFF")+(d?" · "+d.reason+(d.required?"":tr(" (необязательный)")):"");$("gates").append(p)}for(const[base,b]of Object.entries(v.zigbee_bridges||{})){const p=document.createElement("p");p.className="dh-lib-ui-indicator";p.dataset.tone=b.ready?"ok":"error";p.textContent="Z2M · "+base+": "+(b.ready?"ON":"OFF");$("gates").append(p)}}
async function poll(){if(document.hidden)return;const request=++stateRequest;try{const r=await fetch("./api/state",{cache:"no-store"});if(!r.ok)throw Error("HTTP "+r.status);const v=await r.json();if(request===stateRequest&&!pending)render(v)}catch(e){if(request===stateRequest&&!pending){$("card").textContent=tr("Связь с App потеряна");shell.setStatuses(unknownStatuses);settings.setValue("telemetry",tr("Неизвестно"));if(restartWaiter){const w=restartWaiter;restartWaiter=null;w.reject(e)}}}}
async function send(topic,payload,form){if(pending)return;pending=true;const editVersion=edits.get(form);setBusy(true);try{const r=await fetch("./api/command",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({topic,payload})});const v=await r.json();if(!r.ok)throw Error(v.error||"HTTP "+r.status);if(form){if(edits.get(form)===editVersion)dirty.delete(form);else baseline[form]=structuredClone(form==="config"?v.state.config:v.state.profiles[form==="dayForm"?"day":"night"]);}++stateRequest;render(v);$("result").textContent=""}catch(e){$("result").textContent=e.message}finally{pending=false;setBusy(false)}}
$("config").addEventListener("input",()=>markDirty("config"));$("config").addEventListener("change",()=>markDirty("config"));
$("config").addEventListener("submit",e=>{e.preventDefault();const v={};for(const k of ["night_start","night_end","timezone"])v[k]=e.target.elements[k].value||null;const a=e.target.elements.auto_switch.value;v.auto_switch=a===""?null:a==="true";const p={};for(const k in v)if(v[k]!==baseline.config?.[k])p[k]=v[k];send(PRODUCT+"/config/set",p,"config")});
function renderMode(value){
  $("mode").textContent=tr(({on:"Ночь",off:"День"})[value]||"Не задано");
  $("mode-icon").textContent=({on:"☾",off:"☀"})[value]||"—";
  $("mode-icon").dataset.mode=value==="on"?"night":value==="off"?"day":"unknown";
  $("day").setAttribute("aria-pressed",String(value==="off"));
  $("night").setAttribute("aria-pressed",String(value==="on"));
}
let modeDialog=null,modeMessage=null,requestedMode=null;
function renderConfirmation(){
  if(modeMessage)modeMessage.textContent=tr(requestedMode==="on"?"Переключить систему в ночной режим?":"Переключить систему в дневной режим?");
}
function clearConfirmation(){modeDialog=null;modeMessage=null;requestedMode=null}
function requestMode(value){
  if(pending||modeDialog)return;
  requestedMode=value;
  modeMessage=document.createElement("p");
  renderConfirmation();
  modeDialog=DHLibUI.openDialog({locale,title:()=>tr("Подтверждение переключения"),content:modeMessage,
    cancelLabel:()=>tr("Отмена"),confirmLabel:()=>tr("Подтвердить"),
    onCancel:clearConfirmation,onConfirm:async()=>{try{await send(GLOBAL+"/set",value)}finally{clearConfirmation()}}});
}
$("day").onclick=()=>requestMode("off");$("night").onclick=()=>requestMode("on");
function exportConfig(){if(!latest)return;const blob=new Blob([JSON.stringify(latest.state,null,2)],{type:"application/json"});const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download="dh-system-globals.json";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)};

$("file").onchange=async()=>{try{const f=$("file").files[0];if(!f)return;if(f.size>65536)throw Error(tr("Файл слишком большой"));const v=JSON.parse(await f.text());if(!v.profiles||!v.config)throw Error(tr("Некорректный файл"));await send("internal/import",{night_mode:v.night_mode,config:v.config,profiles:v.profiles})}catch(e){$("result").textContent=e.message}finally{$("file").value=""}};

// The shell and common settings mount once. Navigation hides, never rebuilds, the forms.
const unknownStatuses={ha:"unknown",mqtt:"unknown",sync:"unknown",telemetry:"unknown"};
const shell=DHLibUI.mount({target:$("chrome"),title:"DigitalHouses System Globals",layout:"workbench",locale,theme,statusTarget:$("service-status"),
  items:[{id:"home"},{id:"settings"},{id:"log",href:"./log"}],
  active:"home",statuses:unknownStatuses,onRefresh:()=>send(PRODUCT+"/control/refresh","PRESS"),
  onNavigate:id=>{$("overview").hidden=id!=="home";$("settings-page").hidden=id!=="settings";$("status-page").hidden=id!=="status";shell.setActive(id)}
});
const toastTarget=$("toast-settings");toastTarget.hidden=false;
const managementSlot=document.createElement("div");
const settings=DHLibUI.mountSettings({target:$("app-settings"),locale,sections:[
  {id:"app",rows:[{id:"timezone"}],content:managementSlot},
  {id:"interface",rows:[{id:"toast",control:toastTarget}]},
  {id:"config",actions:[{id:"import",onClick:()=>$("file").click()},{id:"export",onClick:exportConfig}]},
  {id:"diagnostics",rows:[{id:"telemetry"},{id:"debug"}]}
]});
function gateStatus(v,key){const state=v.gates?.[key];const reason=v.diagnostics?.[key]?.reason;
  if(state===true)return "ok";if(state!==false)return "unknown";
  return reason==="awaiting_probe"?"unknown":"error";
}
async function managementCommand(topic){
  if(pending||latest?.card?.state==="running")throw Error("Operation already in progress");
  pending=true;setBusy(true);
  try{
    const response=await fetch("./api/command",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({topic,payload:{confirm:true}})});
    if(!response.ok)throw Error("Management request rejected");
    const value=await response.json();
    ++stateRequest;render(value);
    return value.app_management;
  }finally{pending=false;setBusy(false)}
}
const management=DHLibUI.mountAppManagement({target:managementSlot,product:"digitalhouses_system_globals_app",locale,embedded:true,
  state:initial?.app_management||{installed_version:initial?.version},timeZone:initial?.ha_timezone,
  onCheck:()=>managementCommand("internal/check_version"),
  onRestart:async()=>{
    if(pending||latest?.card?.state==="running")return false;
    if(dirty.size&&!confirm(tr("Есть несохранённые изменения. Перезапустить без сохранения?")))return false;
    const state=await managementCommand("internal/restart");
    if(state?.operation==="restart_requested"||state?.operation==="restart_unconfirmed")return state;
    if(state?.operation!=="restarting")return false;
    // Reuse the existing state poll; never create a second polling loop.
    return new Promise((resolve,reject)=>{restartWaiter={resolve,reject}});
  }
});
managementSlot.addEventListener("click",e=>{
  const link=e.target.closest("a[href]");
  if(link&&dirty.size&&!confirm(tr("Есть несохранённые изменения. Открыть приложение в HA?")))e.preventDefault();
});
function telemetryLabel(state){return tr(({ok:"OK · отправлено",warning:"Ошибка последней отправки",disabled:"Отключено",unknown:"Неизвестно"})[state]||"Неизвестно")}
function renderChrome(v){
  const telemetry=v.telemetry_status||"unknown";
  const detail=(label,value)=>({label:tr(label),value:String(value)});
  const reason=k=>{const code=v.diagnostics?.[k]?.reason;return tr(({awaiting_probe:"Ожидание проверки",ready:"Проверка пройдена",probe_expired:"Проверка устарела",ha_probe_not_confirmed:"HA не подтвердил MQTT",ha_probe_timeout:"Тайм-аут проверки HA",roundtrip_timeout:"Тайм-аут MQTT"})[code]||code||"Неизвестно")};
  const states={ha:{state:gateStatus(v,"ha_ready"),details:[detail("Причина",reason("ha_ready"))]},mqtt:{state:v.mqtt_connected===false?"error":gateStatus(v,"mqtt_ready"),details:[detail("Подключение",tr(v.mqtt_connected===true?"Подключено":v.mqtt_connected===false?"Нет соединения":"Неизвестно")),detail("Причина",reason("mqtt_ready"))]},sync:{state:"unknown",details:[detail("Подтверждение",tr("Нет подтверждения приёма"))]},telemetry:{state:telemetry,details:[detail("Последняя отправка",telemetryLabel(telemetry))]}};
  shell.setStatuses(states);shell.setVersion(v.version,v.app_management?.update_available===true?v.app_management.latest_version:undefined);
  const m=v.app_management||{installed_version:v.version};
  management.setTimeZone(v.ha_timezone);
  management.update(m);
  if(restartWaiter&&m.operation!=="restarting"){
    const w=restartWaiter;restartWaiter=null;
    if(m.operation==="restart_requested"||m.operation==="restart_unconfirmed")w.resolve(m);
    else w.reject(Error("Restart completion not confirmed"));
  }
  settings.setValue("timezone",v.ha_timezone||tr("UTC (временно)"));
  settings.setValue("telemetry",telemetryLabel(telemetry));
  settings.setValue("debug",v.journal_debug===true?tr("Вкл."):v.journal_debug===false?tr("Выкл."):"—");
  setBusy(pending);
}
function setBusy(value){
  const operation=latest?.card?.state==="running"||["checking","restarting","restart_requested","restart_unconfirmed"].includes(latest?.app_management?.operation);
  const disconnected=latest?.mqtt_connected===false;
  $("day").disabled=Boolean(value||disconnected||!latest);
  $("night").disabled=Boolean(value||disconnected||!latest);
  shell.setRefreshDisabled(value||operation||disconnected);
  settings.setDisabled("import",value);
  settings.setDisabled("export",!latest);
}
setBusy(false);
document.querySelector(".dh-lib-ui-nav-log").addEventListener("click",e=>{
  if(dirty.size&&!confirm(tr("Есть несохранённые изменения. Открыть журнал без сохранения?")))e.preventDefault();
});
const textNodes=[];
for(const target of [$("overview"),$("system-diagnostics")]){
  const walk=document.createTreeWalker(target,NodeFilter.SHOW_TEXT);
  while(walk.nextNode()){const node=walk.currentNode;if(Object.hasOwn(words,node.nodeValue))textNodes.push([node,node.nodeValue])}
}
let toast;
function relabel(){
  for(const [node,ru] of textNodes)node.nodeValue=tr(ru);
  if(modeDialog)renderConfirmation();
  for(const mode of ["day","night"]){$(mode+"Form").colorStatus();$(mode+"Form").syncSliders()}
  $("config-timezone").setAttribute("aria-label",tr("Часовой пояс расписания"));
  if(!toast)toastTarget.textContent=tr("Журнал недоступен");
  if(latest){renderChrome(latest);renderMode(latest.state.night_mode)}
  const reverse=Object.fromEntries(Object.values(catalogs).flatMap(c=>Object.entries(c).map(([key,value])=>[value,key])));
  for(const id of ["result","card"]){const node=$(id);const ru=reverse[node.textContent]||node.textContent;if(Object.hasOwn(words,ru))node.textContent=tr(ru)}
}
if(globalThis.DHLibJournalToast)toast=DHLibJournalToast.mount({product:"digitalhouses_system_globals_app",language:()=>locale.language,settingsTarget:$("toast-settings"),onEvents:()=>poll()});
locale.subscribe(lang=>{relabel();toast?.setLanguage(lang)});
relabel();
if(initial)render(initial);
poll();setInterval(poll,3000);
}
initialize().catch(error=>{console.error(error);$("result").textContent=error.message});
