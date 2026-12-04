"use strict";
const PRODUCT = "digitalhouses_notify_app";
const $ = id => document.getElementById(id);
const dirty = new Set();
let latest, pending = false, stateRequest = 0;

async function initialize() {
  let initial;
  try {
    const response = await fetch("./api/state", {cache: "no-store"});
    if (response.ok) initial = await response.json();
  } catch {}
  const locale = DHLibUI.createLocale({product: PRODUCT, haLanguage: initial?.ha_language, languages: ["en", "ru"]});
  const theme = DHLibUI.createTheme({product: PRODUCT});
  const shell = DHLibUI.mount({
    target: $("chrome"), title: "DH Notify", locale, theme, onRefresh: poll,
    active: "home", statusTarget: $("service-status"),
    onNavigate(id) {
      $("workspace-home").hidden = id !== "home";
      $("service-status").hidden = id !== "status";
      shell.setActive(id);
    },
    items: [
      {id: "home"},
      {id: "messages", label: () => locale.language === "ru" ? "СООБЩЕНИЯ" : "MESSAGES", href: "./messages"},
      {id: "log", href: "./log"}
    ]
  });

  const management = DHLibUI.mountAppManagement({
    target: $("app-management"), product: PRODUCT, locale
  });

  function option(value, label) {
    const element = document.createElement("option");
    element.value = value;
    element.textContent = label;
    return element;
  }

  function render(value) {
    latest = value;
    shell.setVersion(value.version);
    management.update({installed_version: value.version});
    management.setTimeZone(value.ha_timezone);
    shell.setStatuses({ha: value.ha_ready ? "ok" : "error", telemetry: value.telemetry_status});
    renderNotifications(value.notifications);
  }

  function setBusy(value) {
    shell.setRefreshDisabled(value);
  }

  async function poll() {
    if (document.hidden || pending) return;
    const request = ++stateRequest;
    try {
      const response = await fetch("./api/state", {cache: "no-store"});
      if (!response.ok) throw Error("HTTP " + response.status);
      const value = await response.json();
      if (request === stateRequest && !pending) render(value);
    } catch {
      if (request === stateRequest && !pending) {
        shell.setStatuses({ha: "unknown", telemetry: "unknown"});
        $("result").textContent = locale.language === "ru" ? "Связь с приложением потеряна" : "App connection lost";
      }
    }
  }

  const notifyPanel=$("notification-settings");
  const notifyText={
    en:{title:"Notifications",enabled:"Enabled",disabled:"Disabled",enable:"Enable",disable:"Disable",loading:"Waiting for application state…",missing:"Notification settings are unavailable. Reopen the app or check its log.",inactive:"Enable Notification Manager to configure recipients and send a test.",
      recipients:"Recipients",note:"Note (optional)",integrationUnknown:"Integration unknown",integrationSuffix:"integration",add:"Add recipient",persistent:"Add HA notification",home:"House name (optional)",time:"Add date and time",layout:"Message format",single:"Single line",multi:"Multiline",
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
  function notifyNode(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e}
  function notifyButton(text,fn,primary=false){const b=notifyNode("button",text,"dh-lib-ui-button"+(primary?" dh-lib-ui-primary":""));b.type="button";b.onclick=()=>{if(!notificationBusy)fn()};return b}
  function notifyDirty(){dirty.add("notifications");notifyStatus(latest?.notifications)}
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
    notifyPanel.replaceChildren();
    const header=notifyNode("div",undefined,"notify-header");
    const heading=notifyNode("h2",nt("title"),"dh-lib-ui-settings-title");heading.id="notification-title";
    const badge=notifyNode("span",nt(d.enabled?"enabled":"disabled"),"notify-state");
    badge.dataset.tone=d.enabled?"ok":"off";
    const toggle=notifyButton(nt(d.enabled?"disable":"enable"),async()=>{
      if(dirty.has("notifications")&&!confirm(nt("discard")))return;
      if(!d.enabled&&!confirm(locale.language==="ru"
        ?"Убедитесь, что диспетчер уведомлений DH System Globals выключен."
        :"Confirm that the DH System Globals notification dispatcher is disabled."))return;
      await notifyCommand("internal/notifications/config",{...structuredClone(latest.notifications.config),enabled:!d.enabled});
    },!d.enabled);toggle.id="notifications-enabled";
    header.append(heading,badge,toggle);notifyPanel.append(header);
    const status=notifyNode("div",undefined,"notify-status");status.id="notification-runtime-status";notifyPanel.append(status);
    if(!d.enabled){notifyPanel.append(notifyNode("p",nt("inactive"),"notify-muted"));notifyStatus(value);return}
    const recHeader=notifyNode("div",undefined,"notify-header");recHeader.append(notifyNode("h3",nt("recipients")+" · default"));
    const add=notifyButton(nt("add"),()=>picker("notify",items=>{
      for(const item of items)if(!d.recipients.some(r=>r.key===item.key||r.target===item.entity_id))
        d.recipients.push(newRecipient(item.key,item.entity_id,item.integration==="telegram_bot"));
      notifyChange(true);
    }));add.dataset.catalog="true";recHeader.append(add);
    const persistent=notifyButton(nt("persistent"),()=>{d.recipients.push(newRecipient(np,np,false));notifyChange(true)});
    persistent.disabled=d.recipients.some(r=>r.key===np);recHeader.append(persistent);notifyPanel.append(recHeader);
    if(!d.recipients.length)notifyPanel.append(notifyNode("p",nt("none"),"notify-muted"));
    for(const r of d.recipients){
      const row=notifyNode("div",undefined,"notify-recipient");
      const name=value.runtime?.catalog?.find(x=>x.key===r.key&&x.entity_id===r.target)?.name||r.target;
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
      note.oninput=()=>{r.note=note.value;notifyChange()};
      noteLabel.append(note);row.append(noteLabel);
      const rs=notifyNode("small",undefined,"notify-muted");rs.dataset.recipientStatus=r.key;row.append(rs);notifyPanel.append(row);
    }
    const form=notifyNode("div",undefined,"notify-format");
    const sensor=notifyNode("div",undefined,"notify-header");sensor.append(notifyNode("span",nt("internet")),notifyNode("small",d.internet_sensor||"—"));
    const choose=notifyButton(nt("choose"),()=>picker("binary_sensor",items=>{if(items.length){d.internet_sensor=items[0].entity_id;notifyChange(true)}}));choose.dataset.catalog="true";
    sensor.append(choose,notifyButton(nt("clear"),()=>{d.internet_sensor=null;notifyChange(true)}));form.append(sensor);notifyPanel.append(form);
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
    notifyPanel.append(eventHelp());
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
    else notifyStatus(value);
  }
  const messages = document.querySelector('a[href="./messages"]');
  function updateMessagesLink() {
    messages.href = "./messages?" + new URLSearchParams({ui: "1", lang: locale.language, theme: theme.effective});
  }
  updateMessagesLink();
  theme.subscribe(updateMessagesLink);
  for (const link of [messages, document.querySelector(".dh-lib-ui-nav-log")]) {
    link.addEventListener("click", event => {
      if (dirty.size && !confirm(nt("discard"))) event.preventDefault();
    });
  }
  const toastTarget = $("toast-settings");
  const toast = globalThis.DHLibJournalToast?.mount({
    product: PRODUCT, language: () => locale.language, settingsTarget: toastTarget, onEvents: poll
  });
  toastTarget.hidden = !toast;
  locale.subscribe(language => {
    updateMessagesLink();
    renderNotifications(latest?.notifications);
    toast?.setLanguage(language);
  });
  if (initial) render(initial);
  else poll();
  setInterval(poll, 3000);
}
initialize().catch(error => { $("result").textContent = error.message; });
