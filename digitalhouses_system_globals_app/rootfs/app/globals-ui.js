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
function render(v){latest=v;renderChrome(v);renderNotifications(v.notifications);renderMode(v.state.night_mode);$("card").textContent=v.card.state==="idle"?"":v.card.state+(v.card.operation?" · "+v.card.operation:"")+(v.card.error?" · "+v.card.error:"");populate($("config"),v.state.config);for(const m of ["day","night"])populate($(m+"Form"),v.state.profiles[m]);$("gates").replaceChildren();for(const[k,ready]of Object.entries(v.gates)){const p=document.createElement("p");p.className="dh-lib-ui-indicator";p.dataset.tone=ready?"ok":"error";const d=v.diagnostics[k];p.textContent=k+": "+(ready?"ON":"OFF")+(d?" · "+d.reason+(d.required?"":tr(" (необязательный)")):"");$("gates").append(p)}for(const[base,b]of Object.entries(v.zigbee_bridges||{})){const p=document.createElement("p");p.className="dh-lib-ui-indicator";p.dataset.tone=b.ready?"ok":"error";p.textContent="Z2M · "+base+": "+(b.ready?"ON":"OFF");$("gates").append(p)}}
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
  items:[{id:"home"},{id:"settings"},{id:"messages",label:()=>locale.language==="ru"?"СООБЩЕНИЯ":"MESSAGES",href:"./messages"},{id:"log",href:"./log"}],
  active:"home",statuses:unknownStatuses,onRefresh:()=>send(PRODUCT+"/control/refresh","PRESS"),
  onNavigate:id=>{$("overview").hidden=id!=="home";$("settings-page").hidden=id!=="settings";$("status-page").hidden=id!=="status";shell.setActive(id)}
});
const toastTarget=$("toast-settings");toastTarget.hidden=false;
const managementSlot=document.createElement("div");
const settings=DHLibUI.mountSettings({target:$("app-settings"),locale,sections:[
  {id:"app",content:managementSlot},
  {id:"interface",rows:[{id:"toast",control:toastTarget}]},
  {id:"config",actions:[{id:"import",onClick:()=>$("file").click()},{id:"export",onClick:exportConfig}]},
  {id:"diagnostics",rows:[{id:"telemetry"},{id:"debug"}]}
]});
// Keep the static notification card independent of shared settings layout.
const notifyPanel=$("notification-settings");
const notifyText={
  en:{title:"Notifications",enabled:"Enabled",disabled:"Disabled",enable:"Enable",disable:"Disable",loading:"Waiting for application state…",missing:"Notification settings are unavailable. Reopen the app or check its log.",inactive:"Enable Notification Manager to configure recipients and send a test.",
    recipients:"Recipients",note:"Note (optional)",integrationUnknown:"Integration unknown",integrationSuffix:"integration",add:"Add recipient",persistent:"Add HA notification",home:"House name (optional)",time:"Add date and time",layout:"Message format",single:"Single line",multi:"Multiline",
    system:"System notifications",app:"App start / stop",sync:"DH Sync",telemetry:"Telemetry",aggregate:"Aggregate system status",yes:"Yes",no:"No",group:"Recipient group",entity:"Recipient",general:"Notification settings",selectRecipient:"Select a recipient",ha:"Home Assistant",mqtt:"MQTT",zigbee2mqtt:"Zigbee2MQTT (all bridges)",system_ready:"System readiness",
    eventHelp:"Send from HA automations or scripts",eventManual:"Developer tools → Events: event type dh_notify; paste the event data below.",copy:"Copy YAML",copied:"Copied",copyFailed:"Select the YAML and copy it manually.",
    internet:"Internet status sensor",choose:"Select",clear:"Clear",required:"Requires internet",consolidate:"Consolidate backlog",
    limit:"Maximum length",test:"Test",testAll:"Test all",save:"Save",remove:"Remove",pending:"Pending",sent:"Sent (HA action confirmed)",
    orphaned:"Pending for removed recipients (restore recipient to resume)",dirty:"Save settings before testing",fresh:"HA catalog unavailable",error:"Runtime error",subscription:"Event subscription",
    rejected:"Rejected events",dropped:"Dropped events",none:"No recipients selected",ready:"Ready",offline:"Internet offline",
    unknown:"Internet unknown",blocked:"Blocked",retry:"Retry pending",changed:"Recipient unavailable or changed",
    unavailable:"HA unavailable",disabledRecipient:"Recipient disabled",rate:"Rate limit",sending:"Sending",
    queueFull:"Rejected: queue full",clearQueue:"Cancel pending",confirmQueue:"Cancel all pending deliveries?",cancelled:"Cancelled",
    limitBlocked:"Frozen batch exceeds limit",waiting:"Waiting",testResult:"Test result",discard:"Discard unsaved notification settings?"},
  ru:{title:"Уведомления",enabled:"Включено",disabled:"Выключено",enable:"Включить",disable:"Выключить",loading:"Ожидание состояния приложения…",missing:"Настройки уведомлений недоступны. Откройте приложение заново или проверьте журнал.",inactive:"Notification Manager не запущен. Включите его, чтобы настроить получателей и отправить тест.",
    recipients:"Получатели",note:"Заметка (необязательно)",integrationUnknown:"Интеграция неизвестна",integrationSuffix:"интеграция",add:"Добавить получателя",persistent:"Добавить уведомление HA",home:"Название дома (необязательно)",time:"Добавлять дату и время",layout:"Формат сообщения",single:"В одну строку",multi:"Многострочный",
    system:"Системные уведомления",app:"Запуск / остановка приложения",sync:"DH Sync",telemetry:"Телеметрия",aggregate:"Объединять системные уведомления",yes:"Да",no:"Нет",group:"Группа получателей",entity:"Получатель",general:"Параметры уведомлений",selectRecipient:"Выберите получателя",ha:"Home Assistant",mqtt:"MQTT",zigbee2mqtt:"Zigbee2MQTT (все bridges)",system_ready:"Готовность системы",
    eventHelp:"Отправка из автоматизаций и скриптов HA",eventManual:"Инструменты разработчика → События: тип dh_notify; вставьте данные события ниже.",copy:"Скопировать YAML",copied:"Скопировано",copyFailed:"Выделите YAML и скопируйте вручную.",
    internet:"Датчик интернета",choose:"Выбрать",clear:"Очистить",required:"Требуется интернет",consolidate:"Консолидировать очередь",
    limit:"Максимальная длина",test:"Тест",testAll:"Тест всем",save:"Сохранить",remove:"Удалить",pending:"В очереди",sent:"Отправлено (HA подтвердил действие)",
    orphaned:"В очереди для удалённых получателей (восстановите получателя)",dirty:"Сохраните настройки перед тестом",fresh:"Каталог HA недоступен",error:"Ошибка runtime",subscription:"Подписка на события",
    rejected:"Отклонено событий",dropped:"Пропущено событий",none:"Получатели не выбраны",ready:"Готово",offline:"Интернет недоступен",
    unknown:"Состояние интернета неизвестно",blocked:"Заблокировано",retry:"Ожидание повтора",changed:"Получатель недоступен или изменён",
    unavailable:"HA недоступен",disabledRecipient:"Получатель отключён",rate:"Ограничение скорости",sending:"Отправляется",
    queueFull:"Отклонено: очередь заполнена",clearQueue:"Отменить очередь",confirmQueue:"Отменить все неотправленные уведомления?",cancelled:"Отменено",
    limitBlocked:"Сохранённый batch превышает лимит",waiting:"Ожидание",testResult:"Результат теста",discard:"Отменить несохранённые настройки уведомлений?"}
};
let notificationDraft=null, notificationBase=null, notificationLanguage=null, notificationBusy=false;
const nt=k=>notifyText[locale.language]?.[k]||notifyText.en[k]||k;
const np="persistent_notification.create";
let notificationSection="recipients",recipientSelection=null,recipientTable=null,recipientTableKey=null;
function recipientName(r,catalog){
  return r.note?.trim()||catalog?.find(x=>x.key===r.key&&x.entity_id===r.target)?.name||(r.target===np?"Home Assistant":r.target);
}
function recipientNodes(value){
  const d=notificationDraft, catalog=value?.runtime?.catalog;
  return [{id:"default",label:"Default",cells:{internet:null,active:null},children:d.recipients.map(r=>({
    id:r.key,label:recipientName(r,catalog),description:r.target,
    cells:{internet:nt(r.requires_internet?"yes":"no"),active:nt(r.enabled?"yes":"no")}
  }))}];
}
function refreshRecipientTree(value){
  if(!recipientTable)return;
  const nodes=recipientNodes(value),key=JSON.stringify(nodes);
  if(key!==recipientTableKey){recipientTable.update({nodes,selectedId:recipientSelection||"default"});recipientTableKey=key}
}

function notifyNode(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e}
function notifyButton(text,fn,primary=false){const b=notifyNode("button",text,"dh-lib-ui-button"+(primary?" dh-lib-ui-primary":""));b.type="button";b.onclick=()=>{if(!notificationBusy)fn()};return b}
function notifyDirty(){dirty.add("notifications");notifyStatus(latest?.notifications);refreshRecipientTree(latest?.notifications)}
function notifyChange(rebuild=false){notifyDirty();if(rebuild)buildNotifications(latest.notifications)}
function notifyCheck(name,checked,change){const label=notifyNode("label",undefined,"notify-check");const e=notifyNode("input");e.type="checkbox";e.checked=checked;e.onchange=()=>{change(e.checked);notifyChange()};label.append(e,notifyNode("span",name));return label}
function notifyReason(reason){return nt(({ready:"ready",internet_offline:"offline",internet_unknown:"unknown",blocked:"blocked",
  retry:"retry",unknown:"retry",recipient_unavailable:"changed",recipient_changed:"changed",ha_unavailable:"unavailable",
  recipient_disabled:"disabledRecipient",rate_limit:"rate",sending:"sending",frozen_batch_exceeds_limit:"limitBlocked"})[reason]||"waiting")}
async function notifyCommand(topic,payload){
  if(notificationBusy||pending)return false;
  notificationBusy=true;pending=true;setBusy(true);notifyStatus(latest?.notifications);
  try{
    const response=await fetch("./api/command",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({topic,payload})});
    const v=await response.json();if(!response.ok)throw Error(v.error||"HTTP "+response.status);
    if(topic.endsWith("/config")){dirty.delete("notifications");notificationBase=null;}
    ++stateRequest;render(v);$("result").textContent="";return true;
  }catch(e){$("result").textContent=e.message;return false}
  finally{notificationBusy=false;pending=false;setBusy(false);notifyStatus(latest?.notifications)}
}
function picker(domain,onConfirm){
  const state=latest?.notifications?.runtime;
  if(!state?.catalog_fresh)return;
  const items=state.catalog.filter(x=>x.entity_id.startsWith(domain+"."));
  DHLibUI.openEntityPicker({items,domains:[domain],maxSelections:domain==="binary_sensor"?1:Infinity,
    locale,onConfirm:ids=>onConfirm(ids.map(id=>items.find(x=>x.entity_id===id)).filter(Boolean))});
}
function newRecipient(key,target,requiresInternet){return {key,target,requires_internet:requiresInternet,consolidate:requiresInternet,max_length:4000,enabled:true,layout:"multiline",include_time:true,home:"",note:""}}
function integrationLabel(recipient,catalog){
  if(recipient.target===np)return "Home Assistant";
  const platform=catalog?.find(x=>x.key===recipient.key&&x.entity_id===recipient.target)?.integration;
  if(!platform)return nt("integrationUnknown");
  const names={telegram_bot:"Telegram",file:"File",mobile_app:"Mobile App",smtp:"SMTP",notify:"Notify",rest:"REST",mqtt:"MQTT"};
  const name=Object.hasOwn(names,platform)?names[platform]:platform;
  return name+" ("+nt("integrationSuffix")+")";
}
function eventHelp(){
  const box=notifyNode("div",undefined,"notify-format");
  const body='group_id: default\ntitle: "DH"\nmessage: "Test notification"';
  const snippets=[[nt("eventHelp"),'- event: dh_notify\n  event_data:\n'+body.split("\n").map(x=>"    "+x).join("\n")],
                  [nt("eventManual"),body]];
  for(const [label,yaml] of snippets){
    const h=notifyNode("div",undefined,"notify-header");h.append(notifyNode("span",label));
    const pre=notifyNode("pre",yaml,"notify-yaml");pre.tabIndex=0;
    const copy=notifyButton(nt("copy"),async()=>{
      try{await navigator.clipboard.writeText(yaml);copy.textContent=nt("copied")}
      catch{
        const range=document.createRange();range.selectNodeContents(pre);
        const sel=window.getSelection();sel.removeAllRanges();sel.addRange(range);
        try{copy.textContent=document.execCommand("copy")?nt("copied"):nt("copyFailed")}
        catch{copy.textContent=nt("copyFailed")}
      }
    });
    h.append(copy);box.append(h,pre);
  }
  return box;
}
function buildNotifications(value){
  if(!value||!notificationDraft)return;
  notificationLanguage=locale.language;
  const d=notificationDraft;
  const priorTable=recipientTable?.getState();
  recipientTable?.destroy();recipientTable=null;recipientTableKey=null;
  notifyPanel.replaceChildren();
  const header=notifyNode("div",undefined,"notify-header");
  const heading=notifyNode("h2",nt("title"),"dh-lib-ui-settings-title");heading.id="notification-title";
  const badge=notifyNode("span",nt(d.enabled?"enabled":"disabled"),"notify-state");
  badge.dataset.tone=d.enabled?"ok":"off";
  const toggle=notifyButton(nt(d.enabled?"disable":"enable"),async()=>{
    if(dirty.has("notifications")&&!confirm(nt("discard")))return;
    await notifyCommand("internal/notifications/config",{...structuredClone(latest.notifications.config),enabled:!d.enabled});
  },!d.enabled);toggle.id="notifications-enabled";
  header.append(heading,badge,toggle);notifyPanel.append(header);
  const status=notifyNode("div",undefined,"notify-status");status.id="notification-runtime-status";notifyPanel.append(status);
  if(!d.enabled){notifyPanel.append(notifyNode("p",nt("inactive"),"notify-muted"));notifyStatus(value);return}
  const tabs=notifyNode("nav",undefined,"dh-lib-ui-segmented notify-section-menu");
  const sections={};
  for(const [key,label] of [["recipients","recipients"],["system","system"],["general","general"]]){
    const b=notifyButton(nt(label),()=>{notificationSection=key;showSection()});
    b.dataset.notifySection=key;tabs.append(b);
    sections[key]=notifyNode("div",undefined,"notify-section");
  }
  function showSection(){
    for(const [key,el] of Object.entries(sections))el.hidden=key!==notificationSection;
    for(const b of tabs.children)b.setAttribute("aria-pressed",String(b.dataset.notifySection===notificationSection));
  }
  notifyPanel.append(tabs,...Object.values(sections));showSection();
  const recipientPanel=sections.recipients;
  const recHeader=notifyNode("div",undefined,"notify-header");recHeader.append(notifyNode("h3",nt("group")));

  const add=notifyButton(nt("add"),()=>picker("notify",items=>{
    for(const item of items)if(!d.recipients.some(r=>r.key===item.key||r.target===item.entity_id))
      {d.recipients.push(newRecipient(item.key,item.entity_id,item.integration==="telegram_bot"));recipientSelection=item.key;}
    notifyChange(true);
  }));add.dataset.catalog="true";recHeader.append(add);
  const persistent=notifyButton(nt("persistent"),()=>{d.recipients.push(newRecipient(np,np,false));recipientSelection=np;notifyChange(true)});
  persistent.disabled=d.recipients.some(r=>r.key===np);recHeader.append(persistent);recipientPanel.append(recHeader);
  const tree=notifyNode("div",undefined,"notify-recipient-tree");recipientPanel.append(tree);
  if(!d.recipients.some(r=>r.key===recipientSelection))recipientSelection=null;
  const editor=notifyNode("div",undefined,"notify-recipient-editor");
  const nodes=recipientNodes(value);
  recipientTable=DHLibUI.mountTreeTable({target:tree,locale,nodes,expandedIds:priorTable?.expandedIds?.length?priorTable.expandedIds:["default"],selectedId:recipientSelection||"default",
    hierarchyLabel:nt("entity"),columns:[{id:"internet",label:nt("required"),width:130},{id:"active",label:nt("enabled"),width:100}],
    columnWidths:priorTable?.columnWidths||{"$hierarchy":260},onSelect:id=>{if(notificationBusy)return;recipientSelection=id==="default"?null:id;recipientTable.update({selectedId:id});renderRecipientEditor()}});
  recipientTableKey=JSON.stringify(nodes);
  recipientPanel.append(editor);
  function renderRecipientEditor(){
  editor.replaceChildren();
  if(!d.recipients.length)editor.append(notifyNode("p",nt("none"),"notify-muted"));
  else if(!recipientSelection)editor.append(notifyNode("p",nt("selectRecipient"),"notify-muted"));
  for(const r of d.recipients.filter(r=>r.key===recipientSelection)){
    const row=notifyNode("div",undefined,"notify-recipient");
    const name=recipientName(r,value.runtime?.catalog);
    const title=notifyNode("div",undefined,"notify-header");
    const info=notifyNode("div",undefined,"notify-name");
    const integration=notifyNode("small",integrationLabel(r,value.runtime?.catalog),"notify-muted");
    integration.dataset.recipientIntegration=r.key;
    info.append(notifyNode("strong",name),notifyNode("small",r.target,"notify-muted"),integration);
    title.append(info,notifyCheck(nt("enabled"),r.enabled,v=>r.enabled=v));
    const test=notifyButton(nt("test"),()=>notifyCommand("internal/notifications/test",{key:r.key}));
    test.dataset.test="true";test.dataset.key=r.key;title.append(test,notifyButton(nt("remove"),()=>{d.recipients=d.recipients.filter(x=>x.key!==r.key);notifyChange(true)}));
    row.append(title);
    const opts=notifyNode("div",undefined,"notify-options");
    const consolidation=notifyCheck(nt("consolidate"),r.consolidate,v=>r.consolidate=v);
    consolidation.hidden=!r.requires_internet;
    opts.append(notifyCheck(nt("required"),r.requires_internet,v=>{
      r.requires_internet=v;
      if(!v)r.consolidate=false;
      consolidation.querySelector("input").checked=r.consolidate;
      consolidation.hidden=!v;
    }),consolidation);
    const lim=notifyNode("input",undefined,"dh-lib-ui-input");lim.type="number";lim.min=2;lim.max=4000;lim.value=r.max_length;lim.oninput=()=>{r.max_length=Number(lim.value);notifyChange()};
    const limit=notifyNode("label",nt("limit"),"notify-check");limit.append(lim);opts.append(limit);row.append(opts);
    const fmt=notifyNode("div",undefined,"notify-options notify-recipient-format");
    const select=notifyNode("select",undefined,"dh-lib-ui-select");select.setAttribute("aria-label",nt("layout"));
    for(const [v,t] of [["single_line","single"],["multiline","multi"]])select.append(option(v,nt(t)));
    select.value=r.layout;select.onchange=()=>{r.layout=select.value;notifyChange()};
    const layoutLabel=notifyNode("label",nt("layout"),"notify-check");layoutLabel.append(select);
    const home=notifyNode("input",undefined,"dh-lib-ui-input");home.value=r.home;home.maxLength=256;home.oninput=()=>{r.home=home.value;notifyChange()};
    home.placeholder=nt("home");
    const homeLabel=notifyNode("label",nt("home"),"notify-check");homeLabel.append(home);
    fmt.append(layoutLabel,notifyCheck(nt("time"),r.include_time,v=>r.include_time=v),homeLabel);row.append(fmt);
    const noteLabel=notifyNode("label",nt("note"),"notify-note");
    const note=notifyNode("textarea",undefined,"dh-lib-ui-textarea");
    note.rows=2;note.maxLength=1024;note.value=r.note||"";
    note.oninput=()=>{r.note=note.value;info.querySelector("strong").textContent=recipientName(r,latest?.notifications?.runtime?.catalog);notifyChange()};
    noteLabel.append(note);row.append(noteLabel);
    const rs=notifyNode("small",undefined,"notify-muted");rs.dataset.recipientStatus=r.key;row.append(rs);editor.append(row);
  }
  notifyStatus(latest?.notifications||value);
  }
  renderRecipientEditor();
  const form=notifyNode("div",undefined,"notify-format");
  const system=notifyNode("div",undefined,"notify-format");
  system.append(notifyNode("h3",nt("system")));
  const checks=notifyNode("div",undefined,"notify-options");
  for(const key of ["app","ha","mqtt","zigbee2mqtt","sync","telemetry","system_ready"])checks.append(notifyCheck(nt(key),d.system_events[key],v=>d.system_events[key]=v));
  system.append(checks,notifyCheck(nt("aggregate"),d.system_aggregate,v=>d.system_aggregate=v));sections.system.append(system);
  const sensor=notifyNode("div",undefined,"notify-header");sensor.append(notifyNode("span",nt("internet")),notifyNode("small",d.internet_sensor||"—"));
  const choose=notifyButton(nt("choose"),()=>picker("binary_sensor",items=>{if(items.length){d.internet_sensor=items[0].entity_id;notifyChange(true)}}));choose.dataset.catalog="true";
  sensor.append(choose,notifyButton(nt("clear"),()=>{d.internet_sensor=null;notifyChange(true)}));form.append(sensor);sections.general.append(form);
  const footer=notifyNode("div",undefined,"notify-header");
  const all=notifyButton(nt("testAll"),()=>notifyCommand("internal/notifications/test",{key:null}));all.dataset.test="true";
  const save=notifyButton(nt("save"),()=>notifyCommand("internal/notifications/config",structuredClone(d)),true);save.id="notifications-save";footer.append(all,save);
  const clearQueue=notifyButton(nt("clearQueue"),()=>{
    const c=latest?.notifications?.runtime?.clear_confirmation;
    if(c?.count&&confirm(nt("confirmQueue")+" ("+c.count+")")){
      notifyCommand("internal/notifications/clear",{confirm:true,count:c.count,token:c.token});
    }
  });clearQueue.id="notifications-clear";footer.append(clearQueue);notifyPanel.append(footer);
  const result=notifyNode("div",undefined,"notify-status");result.id="notification-test-result";notifyPanel.append(result);
  sections.general.append(eventHelp());
  notifyStatus(value);
}
function notifyStatus(value){
  if(!value)return;
  const runtime=value.runtime, cfg=value.config, isDirty=dirty.has("notifications");
  const box=$("notification-runtime-status");
  if(box){const text=[];if(value.error||runtime?.error)text.push(nt("error")+" · "+(value.error||runtime.error));
    if(runtime)text.push(nt("subscription")+": "+(runtime.subscription?.state||"waiting"),nt("pending")+": "+runtime.pending.reduce((n,x)=>n+x.count,0),
      ...(runtime.orphaned?[nt("orphaned")+": "+runtime.orphaned]:[]),
      nt("rejected")+": "+runtime.rejected,...(runtime.capacity_rejected?[nt("queueFull")+": "+runtime.capacity_rejected]:[]),nt("dropped")+": "+(runtime.event_dispatch?.dropped||0),...(!runtime.catalog_fresh?[nt("fresh")]:[]));
    box.textContent=text.join(" · ")}
  for(const e of notifyPanel.querySelectorAll("[data-catalog]"))e.disabled=notificationBusy||!runtime?.catalog_fresh;
  for(const e of notifyPanel.querySelectorAll("[data-test]"))e.disabled=notificationBusy||isDirty||!runtime||!!runtime.error||!cfg.recipients.some(r=>r.enabled&&(!e.dataset.key||e.dataset.key===r.key));
  for(const e of notifyPanel.querySelectorAll("[data-recipient-status]")){
    const key=e.dataset.recipientStatus,st=runtime?.statuses?.[key];
    const n=runtime?.pending?.find(x=>x.recipient===key)?.count||0;
    e.textContent=nt("pending")+": "+n+(st?.reason?" · "+notifyReason(st.reason):"")+(st?.batch?.duplicate_possible?" · ⚠":"");
  }
  for(const e of notifyPanel.querySelectorAll("[data-recipient-integration]")){
    const r=notificationDraft?.recipients.find(x=>x.key===e.dataset.recipientIntegration);
    if(r)e.textContent=integrationLabel(r,runtime?.catalog);
  }
  for(const e of notifyPanel.querySelectorAll("input,select,textarea"))e.disabled=notificationBusy;
  const clearQueue=$("notifications-clear");if(clearQueue)clearQueue.disabled=notificationBusy||isDirty||!runtime?.clear_confirmation?.count||!!runtime.error||Object.values(runtime.statuses||{}).some(s=>s.batch?.state==="sending");
  const save=$("notifications-save");if(save)save.disabled=notificationBusy||!isDirty;
  const toggle=$("notifications-enabled");if(toggle)toggle.disabled=notificationBusy||pending;
  const result=$("notification-test-result");
  if(result){
    if(isDirty)result.textContent=nt("dirty");
    else if(runtime?.test)result.textContent=nt("testResult")+": "+runtime.test.deliveries.map(x=>(cfg.recipients.find(r=>r.key===x.recipient)?.target||x.recipient)+" — "+nt(x.state==="sent"?"sent":x.state==="cancelled"?"cancelled":"pending")).join(" · ");
    else result.textContent="";
  }
}
function renderNotifications(value){
  notifyPanel.hidden=false;
  if(!value?.config){
    recipientTable?.destroy();recipientTable=null;recipientTableKey=null;
    notificationBase=null;notificationDraft=null;
    notifyPanel.replaceChildren();
    const header=notifyNode("div",undefined,"notify-header");
    const heading=notifyNode("h2",nt("title"),"dh-lib-ui-settings-title");heading.id="notification-title";
    const button=notifyButton(nt("enable"),()=>{},true);button.id="notifications-enabled";button.disabled=true;
    header.append(heading,button);notifyPanel.append(header,notifyNode("p",nt(latest?"missing":"loading"),"notify-muted"));
    return;
  }
  const key=JSON.stringify(value.config);
  if(!notificationDraft||(!dirty.has("notifications")&&notificationBase!==key)){
    notificationDraft=structuredClone(value.config);notificationBase=key;buildNotifications(value);
  }else if(notificationLanguage!==locale.language)buildNotifications(value);
  else {notifyStatus(value);refreshRecipientTree(value)}
}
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
function telemetryLabel(state){return tr(({ok:"OK · отправлено",warning:"Ошибка последней отправки",disabled:"Отключено",unknown:"Неизвестно"})[state]||"Неизвестно")}
function renderChrome(v){
  const telemetry=v.telemetry_status||"unknown";
  const detail=(label,value)=>({label:tr(label),value:String(value)});
  const reason=k=>{const code=v.diagnostics?.[k]?.reason;return tr(({awaiting_probe:"Ожидание проверки",ready:"Проверка пройдена",probe_expired:"Проверка устарела",ha_probe_not_confirmed:"HA не подтвердил MQTT",ha_probe_timeout:"Тайм-аут проверки HA",roundtrip_timeout:"Тайм-аут MQTT"})[code]||code||"Неизвестно")};
  const states={ha:{state:gateStatus(v,"ha_ready"),details:[detail("Причина",reason("ha_ready"))]},mqtt:{state:v.mqtt_connected===false?"error":gateStatus(v,"mqtt_ready"),details:[detail("Подключение",tr(v.mqtt_connected===true?"Подключено":v.mqtt_connected===false?"Нет соединения":"Неизвестно")),detail("Причина",reason("mqtt_ready"))]},sync:{state:"unknown",details:[detail("Подтверждение",tr("Нет подтверждения приёма"))]},telemetry:{state:telemetry,details:[detail("Последняя отправка",telemetryLabel(telemetry))]}};
  shell.setStatuses(states);shell.setVersion(v.version);
  const m=v.app_management||{installed_version:v.version};
  management.setTimeZone(v.ha_timezone);
  management.update(m);
  if(restartWaiter&&m.operation!=="restarting"){
    const w=restartWaiter;restartWaiter=null;
    if(m.operation==="restart_requested"||m.operation==="restart_unconfirmed")w.resolve(m);
    else w.reject(Error("Restart completion not confirmed"));
  }
  settings.setValue("telemetry",telemetryLabel(telemetry));
  settings.setValue("debug",v.journal_debug===true?tr("Вкл."):v.journal_debug===false?tr("Выкл."):"—");
  setBusy(pending);
}
function setBusy(value){
  const operation=latest?.card?.state==="running"||["restarting","restart_requested","restart_unconfirmed"].includes(latest?.app_management?.operation);
  const disconnected=latest?.mqtt_connected===false;
  $("day").disabled=Boolean(value||disconnected||!latest);
  $("night").disabled=Boolean(value||disconnected||!latest);
  shell.setRefreshDisabled(value||operation||disconnected);
  settings.setDisabled("import",value);
  settings.setDisabled("export",!latest);
  if(latest?.notifications?.config)notifyStatus(latest.notifications);
}
setBusy(false);
const messagesLink=document.querySelector('a[href="./messages"]');
function updateMessagesLink(){
  messagesLink.href="./messages?"+new URLSearchParams({ui:"1",lang:locale.language,theme:theme.effective});
}
updateMessagesLink();locale.subscribe(updateMessagesLink);theme.subscribe(updateMessagesLink);
for(const link of [document.querySelector(".dh-lib-ui-nav-log"),messagesLink])link.addEventListener("click",e=>{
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
  renderNotifications(latest?.notifications);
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
