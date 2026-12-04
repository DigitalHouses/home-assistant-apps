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
  const messagesTarget = $("messages-workspace");
  const messagesLabel = () => locale.language === "ru" ? "СООБЩЕНИЯ" : "MESSAGES";
  let activePage = "messages";

  function mountMessages() {
    const frame = document.createElement("iframe");
    frame.title = messagesLabel();
    frame.style.visibility = "hidden";
    frame.src = "./messages?" + new URLSearchParams({lang: locale.language, theme: theme.effective});
    frame.addEventListener("load", () => {
      const doc = frame.contentDocument;
      if (doc) {
        // The same-origin standalone viewer keeps its own controls and API lifecycle.
        const style = doc.createElement("style");
        style.textContent = `
          .dh-lib-journal-header { padding-inline-end: 16px; min-height: 0; }
          #back, #heading, #dh-lib-journal-close { display: none; }
        `;
        doc.head.append(style);
        doc.documentElement.dataset.dhLibUiTheme = theme.effective;
      }
      frame.style.removeProperty("visibility");
    }, {once: true});
    messagesTarget.replaceChildren(frame);
  }

  function showPage(id) {
    activePage = id;
    messagesTarget.hidden = id !== "messages";
    $("workspace").hidden = id === "messages";
    $("workspace-settings").hidden = id !== "settings";
    $("service-status").hidden = id !== "status";
    if (id === "messages") {
      if (!messagesTarget.firstElementChild) mountMessages();
    } else {
      messagesTarget.replaceChildren();
    }
    shell.setActive(id);
  }

  const shell = DHLibUI.mount({
    target: $("chrome"), title: "DH Notify", locale, theme, onRefresh: poll,
    active: activePage, statusTarget: $("service-status"), onNavigate: showPage,
    items: [
      {id: "messages", label: messagesLabel},
      {id: "settings", labelKey: "settings"},
      {id: "log", href: "./log"}
    ]
  });
  showPage(activePage);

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
      recipients:"Group and recipients",general:"General parameters",selectRecipient:"Select a recipient in Explorer",collapse:"Collapse all",defaultGroup:"Default group",status:"Status",recipientState:"Enabled",note:"Note (optional)",integrationUnknown:"Integration unknown",integrationSuffix:"integration",add:"Add recipient",persistent:"Add HA persistent notification",time:"Add date and time",layout:"Message format",single:"Single line",multi:"Multiline",
      eventHelp:"Send from HA automations or scripts",eventManual:"Developer tools → Events: event type dh_notify; paste the event data below.",copy:"Copy YAML",copied:"Copied",copyFailed:"Select the YAML and copy it manually.",
      internet:"Internet status sensor",choose:"Select",clear:"Clear",required:"Requires internet",consolidate:"Consolidate backlog",
      limit:"Maximum length",test:"Test",testAll:"Test all",save:"Save",remove:"Remove",pending:"Pending",sent:"Sent (HA action confirmed)",
      orphaned:"Pending for removed recipients (restore recipient to resume)",dirty:"Save settings before testing",fresh:"HA catalog unavailable",error:"Runtime error",subscription:"Event subscription",
      rejected:"Rejected events",dropped:"Dropped events",ready:"Ready",offline:"Internet offline",
      unknown:"Internet unknown",blocked:"Blocked",retry:"Retry pending",changed:"Recipient unavailable or changed",
      unavailable:"HA unavailable",disabledRecipient:"Recipient disabled",rate:"Rate limit",sending:"Sending",
      queueFull:"Rejected: queue full",clearQueue:"Cancel pending",confirmQueue:"Cancel all pending deliveries?",cancelled:"Cancelled",
      limitBlocked:"Frozen batch exceeds limit",waiting:"Waiting",testResult:"Test result",discard:"Discard unsaved notification settings?"},
    ru:{title:"Уведомления",enabled:"Включено",disabled:"Выключено",enable:"Включить",disable:"Выключить",loading:"Ожидание состояния приложения…",missing:"Настройки уведомлений недоступны. Откройте приложение заново или проверьте журнал.",inactive:"Notification Manager не запущен. Включите его, чтобы настроить получателей и отправить тест.",
      recipients:"Группа и получатели",general:"Общие параметры",selectRecipient:"Выберите получателя в проводнике",collapse:"Свернуть всё",defaultGroup:"Группа по умолчанию",status:"Статус",recipientState:"Включён",note:"Заметка (необязательно)",integrationUnknown:"Интеграция неизвестна",integrationSuffix:"интеграция",add:"Добавить получателя",persistent:"Добавить постоянное уведомление HA",time:"Добавлять дату и время",layout:"Формат сообщения",single:"В одну строку",multi:"Многострочный",
      eventHelp:"Отправка из автоматизаций и скриптов HA",eventManual:"Инструменты разработчика → События: тип dh_notify; вставьте данные события ниже.",copy:"Скопировать YAML",copied:"Скопировано",copyFailed:"Выделите YAML и скопируйте вручную.",
      internet:"Датчик интернета",choose:"Выбрать",clear:"Очистить",required:"Требуется интернет",consolidate:"Консолидировать очередь",
      limit:"Максимальная длина",test:"Тест",testAll:"Тест всем",save:"Сохранить",remove:"Удалить",pending:"В очереди",sent:"Отправлено (HA подтвердил действие)",
      orphaned:"В очереди для удалённых получателей (восстановите получателя)",dirty:"Сохраните настройки перед тестом",fresh:"Каталог HA недоступен",error:"Ошибка runtime",subscription:"Подписка на события",
      rejected:"Отклонено событий",dropped:"Пропущено событий",ready:"Готово",offline:"Интернет недоступен",
      unknown:"Состояние интернета неизвестно",blocked:"Заблокировано",retry:"Ожидание повтора",changed:"Получатель недоступен или изменён",
      unavailable:"HA недоступен",disabledRecipient:"Получатель отключён",rate:"Ограничение скорости",sending:"Отправляется",
      queueFull:"Отклонено: очередь заполнена",clearQueue:"Отменить очередь",confirmQueue:"Отменить все неотправленные уведомления?",cancelled:"Отменено",
      limitBlocked:"Сохранённый batch превышает лимит",waiting:"Ожидание",testResult:"Результат теста",discard:"Отменить несохранённые настройки уведомлений?"}
  };
  let notificationDraft=null, notificationBase=null, notificationLanguage=null, notificationBusy=false;
  const nt=k=>notifyText[locale.language]?.[k]||notifyText.en[k]||k;
  const np="persistent_notification.create";
  const groupId="default";
  let recipientTree, treeState, treeModel, selectedKey=null, groupExpanded=true;
  let editorTarget, editedRecipient, sensorValue;
  let recipientSplit, recipientExplorer, recipientEditor, recipientBreadcrumbs;
  let generalOpen=false, splitWidth=520;
  try {
    const stored=Number(localStorage.getItem(PRODUCT+":recipient-split-width"));
    if(stored>=160&&stored<=1200)splitWidth=stored;
  }catch{}
  function disposeRecipientLayout(){
    if(recipientTree){treeState=recipientTree.getState();recipientTree.destroy();recipientTree=null}
    if(recipientSplit){splitWidth=recipientSplit.getState().width;recipientBreadcrumbs?.destroy();recipientExplorer?.destroy();recipientEditor?.destroy();recipientSplit.destroy()}
    recipientSplit=recipientExplorer=recipientEditor=recipientBreadcrumbs=null;
  }
  const recipientId=key=>"recipient:"+key;
  function notifyNode(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e}
  function notifyButton(text,fn,primary=false){const b=notifyNode("button",text,"dh-lib-ui-button"+(primary?" dh-lib-ui-primary":""));b.type="button";b.onclick=()=>{if(!notificationBusy&&latest?.notifications?.config)fn()};return b}
  function notifyChange(){
    dirty.add("notifications");
    updateNotifications(latest?.notifications);
  }
  function notifyCheck(name,checked,change){const label=notifyNode("label",undefined,"notify-check");const e=notifyNode("input");e.type="checkbox";e.checked=checked;e.onchange=()=>{change(e.checked);notifyChange()};label.append(e,notifyNode("span",name));return label}
  function notifyReason(reason){return nt(({ready:"ready",internet_offline:"offline",internet_unknown:"unknown",blocked:"blocked",
    retry:"retry",unknown:"retry",recipient_unavailable:"changed",recipient_changed:"changed",ha_unavailable:"unavailable",
    recipient_disabled:"disabledRecipient",rate_limit:"rate",sending:"sending",frozen_batch_exceeds_limit:"limitBlocked"})[reason]||"waiting")}
  async function notifyCommand(topic,payload){
    if(notificationBusy||pending)return false;
    const focused=editorTarget?.contains(document.activeElement)?document.activeElement:null;
    notificationBusy=true;pending=true;setBusy(true);notifyStatus(latest?.notifications);
    try{
      const response=await fetch("./api/command",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({topic,payload})});
      const v=await response.json();if(!response.ok)throw Error(v.error||"HTTP "+response.status);
      if(topic.endsWith("/config"))dirty.delete("notifications");
      ++stateRequest;render(v);$("result").textContent="";return true;
    }catch(e){$("result").textContent=e.message;return false}
    finally{
      notificationBusy=false;pending=false;setBusy(false);notifyStatus(latest?.notifications);
      if(focused?.isConnected&&document.activeElement===document.body)focused.focus({preventScroll:true});
    }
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
    disposeRecipientLayout();
    editorTarget=editedRecipient=sensorValue=null;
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
    const splitHost=notifyNode("div",undefined,"notify-recipient-workbench");
    notifyPanel.append(splitHost);
    recipientSplit=DHLibUI.mountSplitView({target:splitHost,width:splitWidth,locale,onChange:state=>{
      splitWidth=state.width;
      try{localStorage.setItem(PRODUCT+":recipient-split-width",String(splitWidth))}catch{}
    }});
    recipientExplorer=DHLibUI.mountExplorer({target:recipientSplit.left});
    recipientEditor=DHLibUI.mountEditorArea({target:recipientSplit.right});
    const addNotify=()=>picker("notify",items=>{
      const added=items.filter(item=>!notificationDraft.recipients.some(r=>r.key===item.key||r.target===item.entity_id));
      addRecipients(added.map(item=>newRecipient(item.key,item.entity_id,item.integration==="telegram_bot")));
    });
    const addPersistent=()=>addRecipients([newRecipient(np,np,false)]);
    const groupActions=()=>[
      {id:"add",label:nt("add"),disabled:notificationBusy||!latest?.notifications?.runtime?.catalog_fresh,run:addNotify},
      {id:"persistent",label:nt("persistent"),disabled:notificationBusy||!latest?.notifications?.config||notificationDraft.recipients.some(r=>r.key===np),run:addPersistent}
    ];
    const treeTarget=notifyNode("div",undefined,"notify-tree");
    editorTarget=recipientEditor.content;
    recipientExplorer.content.append(treeTarget);
    recipientExplorer.setHeader({title:()=>nt("recipients"),locale,items:[
      {id:"new",label:()=>nt("add"),iconName:"plus",onClick:()=>recipientTree.openActions(null,recipientExplorer.root.querySelector(".dh-lib-ui-explorer-tools button"))},
      {id:"collapse",label:()=>nt("collapse"),iconName:"collapse",onClick:()=>recipientTree.setExpandedIds([])}
    ]});
    recipientBreadcrumbs=DHLibUI.mountBreadcrumbs({target:recipientEditor.breadcrumbs,locale,items:[{id:groupId,label:()=>nt("defaultGroup")}]});
    const nodes=recipientNodes(value.runtime);
    recipientTree=DHLibUI.mountTreeTable({
      ...treeState, target:treeTarget, locale, nodes,
      selectedId:selectedKey===null?null:recipientId(selectedKey),
      expandedIds:groupExpanded?[groupId]:[],
      onStateChange(state){
        if(notificationDraft.recipients.length)groupExpanded=state.expandedIds.includes(groupId);
      },
      hierarchyLabel:()=>nt("recipients"), statusLabel:()=>nt("status"),
      columnWidths:{"$hierarchy":240,...treeState?.columnWidths},
      getRootActions:groupActions,getActions:id=>id===groupId?groupActions():[],
      renderIcon:node=>DHLibUI.createIcon(node.id===groupId?"newFolder":node.id===recipientId(np)?"dashboard":"network",{size:16}),
      columns:[
        {id:"enabled",label:()=>nt("recipientState"),width:82,sortable:false},
        {id:"pending",label:()=>nt("pending"),width:85,align:"end",sortable:false}
      ],
      onSelect(id){
        const key=notificationDraft.recipients.find(r=>recipientId(r.key)===id)?.key;
        if(key===undefined||selectedKey===key||notificationBusy)return;
        selectedKey=key;
        updateNotifications(latest?.notifications);
      }
    });
    treeModel=undefined;
    const common=notifyNode("details",undefined,"notify-general");
    common.open=generalOpen;
    common.addEventListener("toggle",()=>{if(common.isConnected)generalOpen=common.open});
    common.append(notifyNode("summary",nt("general")));
    const form=notifyNode("div",undefined,"notify-format");
    const sensor=notifyNode("div",undefined,"notify-header");
    sensorValue=notifyNode("small");
    sensor.append(notifyNode("span",nt("internet")),sensorValue);
    const choose=notifyButton(nt("choose"),()=>picker("binary_sensor",items=>{if(items.length){notificationDraft.internet_sensor=items[0].entity_id;notifyChange()}}));choose.dataset.catalog="true";
    sensor.append(choose,notifyButton(nt("clear"),()=>{notificationDraft.internet_sensor=null;notifyChange()}));form.append(sensor);common.append(form);
    const footer=notifyNode("div",undefined,"notify-header");
    const all=notifyButton(nt("testAll"),()=>notifyCommand("internal/notifications/test",{key:null}));all.dataset.test="true";
    const save=notifyButton(nt("save"),()=>notifyCommand("internal/notifications/config",structuredClone(notificationDraft)),true);save.id="notifications-save";footer.append(all,save);
    const clearQueue=notifyButton(nt("clearQueue"),()=>{
      const c=latest?.notifications?.runtime?.clear_confirmation;
      if(c?.count&&confirm(nt("confirmQueue")+" ("+c.count+")")){
        notifyCommand("internal/notifications/clear",{confirm:true,count:c.count,token:c.token});
      }
    });clearQueue.id="notifications-clear";common.append(clearQueue);recipientEditor.actions.append(footer);
    const result=notifyNode("div",undefined,"notify-status");result.id="notification-test-result";notifyPanel.append(result);
    common.append(eventHelp());notifyPanel.append(common);
    updateNotifications(value);
  }
  function addRecipients(recipients){
    if(!recipients.length)return;
    const wasEmpty=!notificationDraft.recipients.length;
    notificationDraft.recipients.push(...recipients);
    selectedKey??=recipients[0].key;
    notifyChange();
    if(wasEmpty&&groupExpanded)recipientTree.reveal(recipientId(selectedKey));
  }
  function recipientTitle(recipient,catalog){
    return recipient.note?.trim()||catalog?.find(x=>x.key===recipient.key&&x.entity_id===recipient.target)?.name||recipient.target;
  }
  function recipientNodes(runtime){
    const pendingCounts=new Map(runtime?.pending?.map(x=>[x.recipient,x.count]));
    return [{
      id:groupId,label:nt("defaultGroup"),description:groupId,selectable:false,
      children:notificationDraft.recipients.map(r=>{
        const status=runtime?.statuses?.[r.key];
        const reason=!r.enabled?nt("disabledRecipient"):notifyReason(status?.reason);
        return {
          id:recipientId(r.key),label:recipientTitle(r,runtime?.catalog),description:r.target,
          cells:{enabled:nt(r.enabled?"enabled":"disabled"),pending:pendingCounts.get(r.key)??0},
          value:reason+(status?.batch?.duplicate_possible?" · ⚠":"")
        };
      })
    }];
  }
  function buildRecipientEditor(r){
    const row=notifyNode("div",undefined,"notify-recipient");
    const title=notifyNode("div",undefined,"notify-header");
    const info=notifyNode("div",undefined,"notify-name");
    const integration=notifyNode("small",undefined,"notify-muted");
    integration.dataset.recipientIntegration="";
    const heading=notifyNode("h3");
    heading.dataset.recipientTitle="";
    info.append(heading,notifyNode("small",r.target,"notify-muted"),integration);
    title.append(info,notifyCheck(nt("enabled"),r.enabled,v=>r.enabled=v));
    const test=notifyButton(nt("test"),()=>notifyCommand("internal/notifications/test",{key:r.key}));
    test.dataset.test="true";test.dataset.key=r.key;
    const remove=notifyButton(nt("remove"),()=>{
      const recipients=notificationDraft.recipients;
      const index=recipients.indexOf(r);
      recipients.splice(index,1);
      selectedKey=(recipients[index]??recipients[index-1])?.key??null;
      notifyChange();
      const id=selectedKey===null?groupId:recipientId(selectedKey);
      const selector=id=>'[data-dh-lib-ui-tree-id="'+CSS.escape(id)+'"]';
      const focusRow=notifyPanel.querySelector(selector(id))??notifyPanel.querySelector(selector(groupId));
      focusRow?.focus({preventScroll:true});
    });
    remove.dataset.removeRecipient="";
    title.append(test,remove);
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
    fmt.append(layoutLabel,notifyCheck(nt("time"),r.include_time,v=>r.include_time=v));row.append(fmt);
    const noteLabel=notifyNode("label",nt("note"),"notify-note");
    const note=notifyNode("textarea",undefined,"dh-lib-ui-textarea");
    note.rows=2;note.maxLength=1024;note.value=r.note||"";
    note.oninput=()=>{r.note=note.value;notifyChange()};
    noteLabel.append(note);row.append(noteLabel);
    return row;
  }
  function updateNotifications(value){
    if(recipientTree){
      const nodes=recipientNodes(value?.runtime);
      const selectedId=selectedKey===null?null:recipientId(selectedKey);
      const model=JSON.stringify([nodes,selectedId]);
      if(treeModel!==model){
        recipientTree.update({nodes,selectedId});
        treeModel=model;
      }
      const selected=notificationDraft.recipients.find(r=>r.key===selectedKey);
      if(selected!==editedRecipient){
        editorTarget.replaceChildren(selected?buildRecipientEditor(selected):notifyNode("p",nt("selectRecipient"),"notify-muted"));
        editedRecipient=selected;
      }
      const crumbItems=[{id:groupId,label:()=>nt("defaultGroup")}];
      if(selected)crumbItems.push({id:recipientId(selected.key),label:recipientTitle(selected,value?.runtime?.catalog)});
      const crumbSignature=JSON.stringify(crumbItems.map(x=>[x.id,typeof x.label==="function"?x.label():x.label]));
      if(recipientEditor.breadcrumbs.dataset.signature!==crumbSignature){
        recipientBreadcrumbs.update(crumbItems);recipientEditor.breadcrumbs.dataset.signature=crumbSignature;
      }
      if(selected){
        editorTarget.querySelector("[data-recipient-title]").textContent=recipientTitle(selected,value?.runtime?.catalog);
        editorTarget.querySelector("[data-recipient-integration]").textContent=integrationLabel(selected,value?.runtime?.catalog);
      }
      sensorValue.textContent=notificationDraft.internet_sensor||"—";
    }
    notifyStatus(value);
  }
  function notifyStatus(value){
    const runtime=value?.runtime, cfg=value?.config, isDirty=dirty.has("notifications");
    const unavailable=notificationBusy||!cfg;
    const box=$("notification-runtime-status");
    if(box){const text=[];if(!cfg)text.push(nt("missing"));if(value?.error||runtime?.error)text.push(nt("error")+" · "+(value.error||runtime.error));
      if(runtime)text.push(nt("subscription")+": "+(runtime.subscription?.state||"waiting"),nt("pending")+": "+runtime.pending.reduce((n,x)=>n+x.count,0),
        ...(runtime.orphaned?[nt("orphaned")+": "+runtime.orphaned]:[]),
        nt("rejected")+": "+runtime.rejected,...(runtime.capacity_rejected?[nt("queueFull")+": "+runtime.capacity_rejected]:[]),nt("dropped")+": "+(runtime.event_dispatch?.dropped||0),...(!runtime.catalog_fresh?[nt("fresh")]:[]));
      box.textContent=text.join(" · ")}
    for(const e of notifyPanel.querySelectorAll("[data-catalog]"))e.disabled=notificationBusy||!runtime?.catalog_fresh;
    for(const e of notifyPanel.querySelectorAll("[data-test]"))e.disabled=unavailable||isDirty||!runtime||!!runtime.error||!cfg.recipients.some(r=>r.enabled&&(!e.dataset.key||e.dataset.key===r.key));
    for(const input of notifyPanel.querySelectorAll("input,select,textarea"))input.disabled=notificationBusy;
    const remove=notifyPanel.querySelector("[data-remove-recipient]");
    if(remove)remove.disabled=unavailable;
    const clearQueue=$("notifications-clear");if(clearQueue)clearQueue.disabled=unavailable||isDirty||!runtime?.clear_confirmation?.count||!!runtime.error||Object.values(runtime.statuses||{}).some(s=>s.batch?.state==="sending");
    const save=$("notifications-save");if(save)save.disabled=unavailable||!isDirty;
    const toggle=$("notifications-enabled");if(toggle)toggle.disabled=unavailable||pending;
    const result=$("notification-test-result");
    if(result){
      if(isDirty)result.textContent=nt("dirty");
      else if(cfg&&runtime?.test)result.textContent=nt("testResult")+": "+runtime.test.deliveries.map(x=>(cfg.recipients.find(r=>r.key===x.recipient)?.target||x.recipient)+" — "+nt(x.state==="sent"?"sent":x.state==="cancelled"?"cancelled":"pending")).join(" · ");
      else result.textContent="";
    }
  }
  function renderNotifications(value){
    notifyPanel.hidden=false;
    if(!value?.config){
      if(notificationDraft?.enabled){notifyStatus(value);return}
      notificationBase=null;notificationDraft=null;
      disposeRecipientLayout();editorTarget=editedRecipient=sensorValue=null;
      notifyPanel.replaceChildren();
      const header=notifyNode("div",undefined,"notify-header");
      const heading=notifyNode("h2",nt("title"),"dh-lib-ui-settings-title");heading.id="notification-title";
      const button=notifyButton(nt("enable"),()=>{},true);button.id="notifications-enabled";button.disabled=true;
      header.append(heading,button);notifyPanel.append(header,notifyNode("p",nt(latest?"missing":"loading"),"notify-muted"));
      return;
    }
    const key=JSON.stringify(value.config);
    if(!notificationDraft||(!dirty.has("notifications")&&notificationBase!==key)){
      const previous=notificationDraft;
      const draft=structuredClone(value.config);
      // Keep the selected editor and its input nodes when Save acknowledges its values.
      const recipients=new Map(previous?.recipients.map(r=>[r.key,r]));
      draft.recipients=draft.recipients.map(r=>{
        const prior=recipients.get(r.key);
        return prior&&Object.keys(r).every(field=>r[field]===prior[field])?prior:r;
      });
      notificationDraft=draft;
      notificationBase=key;
      if(!draft.recipients.some(r=>r.key===selectedKey))selectedKey=null;
      if(previous?.enabled!==draft.enabled||notificationLanguage!==locale.language)buildNotifications(value);
      else updateNotifications(value);
    }else if(notificationLanguage!==locale.language)buildNotifications(value);
    else updateNotifications(value);
  }
  theme.subscribe(() => {
    const root = messagesTarget.firstElementChild?.contentDocument?.documentElement;
    if (root) DHLibUI.setTheme(theme.effective, root);
  });
  document.querySelector(".dh-lib-ui-nav-log").addEventListener("click", event => {
    if (dirty.size && !confirm(nt("discard"))) event.preventDefault();
  });
  const toastTarget = $("toast-settings");
  const toast = globalThis.DHLibJournalToast?.mount({
    product: PRODUCT, language: () => locale.language, settingsTarget: toastTarget, onEvents: poll
  });
  toastTarget.hidden = !toast;
  locale.subscribe(language => {
    if (activePage === "messages") mountMessages();
    renderNotifications(latest?.notifications);
    toast?.setLanguage(language);
  });
  if (initial) render(initial);
  else poll();
  setInterval(poll, 3000);
}
initialize().catch(error => { $("result").textContent = error.message; });
