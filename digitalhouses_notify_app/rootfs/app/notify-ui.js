"use strict";
const PRODUCT = "digitalhouses_notify_app";
const $ = id => document.getElementById(id);
const dirty = new Set();
let latest, pending = false, stateRequest = 0, stateFresh=false, polling=false;

async function initialize() {
  let initial;
  try {
    const response = await fetch("./api/state", {cache: "no-store",signal:AbortSignal.timeout(10000)});
    if (response.ok) initial = await response.json();
  } catch {}
  const locale = DHLibUI.createLocale({product: PRODUCT, haLanguage: initial?.notification_language??initial?.ha_language, languages: ["en", "ru"]});
  const theme = DHLibUI.createTheme({product: PRODUCT});
  const messagesTarget = $("messages-workspace");
  const messagesLabel = () => locale.language === "ru" ? "СООБЩЕНИЯ" : "MESSAGES";
  let activePage = "messages", showDisabledHistory = false;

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
    if(id!==activePage)showDisabledHistory=false;
    activePage = id;
    messagesTarget.hidden = id !== "messages";
    $("workspace").hidden = id === "messages";
    $("workspace-settings").hidden = id !== "settings";
    $("status-workspace").hidden = id !== "status";
    if (id === "messages") {
      syncMessages();
    } else {
      messagesTarget.replaceChildren();
    }
    shell.setActive(id);
  }

  const shell = DHLibUI.mount({
    target: $("chrome"), title: "DH Notify", locale, theme, onRefresh: poll,
    active: activePage, statusTarget: $("service-status"), onNavigate: showPage,
    haStatus:initial?.ha_status??{},haTimeZone:initial?.ha_timezone,
    statusSummary:{installed_version:initial?.version,timezone:initial?.ha_timezone},
    onHAReconnect:async()=>{if(!await notifyCommand("internal/ha/retry",{}))throw Error("HA retry failed")},
    items: [
      {id: "messages", label: messagesLabel},
      {id: "settings", labelKey: "settings"},
      {id: "log", href: "./log"}
    ]
  });

  function option(value, label) {
    const element = document.createElement("option");
    element.value = value;
    element.textContent = label;
    return element;
  }

  function render(value) {
    latest = value;stateFresh=true;
    shell.setVersion(value.version);
    shell.setStatusSummary({installed_version:value.version,timezone:value.ha_timezone});
    shell.setStatuses({telemetry: value.telemetry_status});
    shell.setHAStatus(value.ha_status,value.ha_timezone);
    renderNotifications(value.notifications);
    syncMessages();
    const n=value.notifications,rt=n?.runtime;
    const failure=n?.error||rt?.error||(n?.config?.enabled&&(!rt?.worker_alive||rt?.subscription?.state!=="active")?"runtime_unavailable":null);
    const loss=rt?.event_dispatch;
    const hasLoss=!!(loss?.dropped||loss?.callback_errors);
    const gaps=value.notify_subscription_gaps||0;
    const health=$("manager-health");health.hidden=!failure&&!hasLoss&&!gaps;
    const descriptions={
      invalid_settings:["Invalid settings file; restore a valid backup.","Повреждены настройки; восстановите исправную резервную копию."],
      settings_commit_uncertain:["Settings write uncertain; restart and verify configuration.","Сохранение настроек не подтверждено; перезапустите приложение и проверьте конфигурацию."],
      storage_or_queue_failure:["Queue storage unavailable.","Хранилище очереди недоступно."],
      runtime_start_failed:["Dispatcher failed to start.","Не удалось запустить диспетчер."],
      runtime_unavailable:["Dispatcher or event subscription unavailable.","Диспетчер или подписка на события недоступны."],
      ha_unavailable:["Home Assistant unavailable.","Home Assistant недоступен."]
    };
    health.textContent=[failure?(descriptions[failure]?.[locale.language==="ru"?1:0]||failure):"",
      hasLoss?(locale.language==="ru"?"Возможна потеря уведомлений до записи в очередь: ":"Possible notification loss before queue acceptance: ")+(loss.dropped||0)+" / "+(loss.callback_errors||0):"",
      gaps?(locale.language==="ru"?"Разрывов подписки HA (события не воспроизводятся): ":"HA subscription gaps (events are not replayed): ")+gaps:""].filter(Boolean).join(" · ");
  }

  function setBusy(value) {
    shell.setRefreshDisabled(value);
  }

  async function poll() {
    if (document.hidden || pending || polling) return;
    polling=true;const request = ++stateRequest;
    try {
      const response = await fetch("./api/state", {cache: "no-store",signal:AbortSignal.timeout(10000)});
      if (!response.ok) throw Error("HTTP " + response.status);
      const value = await response.json();
      if (request === stateRequest && !pending) render(value);
    } catch {
      if (request === stateRequest && !pending) {
        stateFresh=false;
        shell.setHAStatus(null);
        shell.setStatuses({ha: "unknown", telemetry: "unknown"});
        fieldHealth?.update(null,fieldHasValue());
        notifyStatus(latest?.notifications);
        $("manager-health").hidden=false;$("manager-health").textContent = locale.language === "ru" ? "Связь с приложением потеряна" : "App connection lost";
      }
    } finally { polling=false; }
  }

  const notifyPanel=$("notification-settings");
  const notifyText={
    en:{title:"Notifications",enabled:"Enabled",disabled:"Disabled",enable:"Enable",disable:"Disable",loading:"Waiting for application state…",missing:"Notification settings are unavailable. Reopen the app or check its log.",inactive:"Enable Notification Manager to configure recipients and deliver notifications.",disabledTitle:"Notification Manager is disabled",viewHistory:"View history",
      recipients:"Notification group",general:"General parameters",selectRecipient:"Select a recipient in Explorer",defaultGroup:"Default group",status:"Status",recipientState:"Enabled",note:"Note (optional)",integrationUnknown:"Integration unknown",integrationSuffix:"integration",add:"Add recipient",persistent:"Add HA persistent notification",time:"Add date and time",layout:"Message format",single:"Single line",multi:"Multiline",
      eventHelp:"Send from HA automations or scripts",eventManual:"Developer tools → Events: event type dh_notify; paste the event data below.",copy:"Copy YAML",copied:"Copied",copyFailed:"Select the YAML and copy it manually.",
      internet:"Internet status sensor",choose:"Select",clear:"Clear",required:"Requires internet",consolidate:"Consolidate queued messages",
      limit:"Maximum length",perMinute:"Messages per minute",recommendedRate:"Recommended",limitRate:"Limit messages per minute",test:"Test",testAll:"Test all",save:"Save",remove:"Remove",pending:"Pending",sent:"Sent (HA action confirmed)",
      orphaned:"Pending for removed recipients (restore recipient to resume)",dirty:"Save settings before testing",fresh:"HA catalog unavailable",error:"Runtime error",subscription:"Event subscription",
      rejected:"Rejected events",dropped:"Dropped events",ready:"Ready",offline:"Internet offline",
      unknown:"Internet unknown",blocked:"Blocked",retry:"Retry pending",changed:"Recipient unavailable or changed",
      unavailable:"HA unavailable",disabledRecipient:"Recipient disabled",rate:"Rate limit",sending:"Sending",
      queueFull:"Rejected: queue full",clearQueue:"Cancel pending",confirmQueue:"Cancel all pending deliveries?",cancelled:"Cancelled",
      limitBlocked:"Frozen batch exceeds limit",waiting:"Waiting",testResult:"Test result",discard:"Discard unsaved notification settings?",discardAction:"Discard",confirmTitle:"Confirm action",enableQuestion:"Enable Notification Manager?"},
    ru:{title:"Уведомления",enabled:"Включено",disabled:"Выключено",enable:"Включить",disable:"Выключить",loading:"Ожидание состояния приложения…",missing:"Настройки уведомлений недоступны. Откройте приложение заново или проверьте журнал.",inactive:"Включите диспетчер, чтобы настроить получателей и отправлять уведомления.",disabledTitle:"Notification Manager не запущен",viewHistory:"Просмотреть историю",
      recipients:"Группа уведомлений",general:"Общие параметры",selectRecipient:"Выберите получателя в проводнике",defaultGroup:"Группа по умолчанию",status:"Статус",recipientState:"Включён",note:"Заметка (необязательно)",integrationUnknown:"Интеграция неизвестна",integrationSuffix:"интеграция",add:"Добавить получателя",persistent:"Добавить постоянное уведомление HA",time:"Добавлять дату и время",layout:"Формат сообщения",single:"В одну строку",multi:"Многострочный",
      eventHelp:"Отправка из автоматизаций и скриптов HA",eventManual:"Инструменты разработчика → События: тип dh_notify; вставьте данные события ниже.",copy:"Скопировать YAML",copied:"Скопировано",copyFailed:"Выделите YAML и скопируйте вручную.",
      internet:"Датчик интернета",choose:"Выбрать",clear:"Очистить",required:"Требуется интернет",consolidate:"Консолидировать очередь",
      limit:"Максимальная длина",perMinute:"Сообщений в минуту",recommendedRate:"Рекомендуется",limitRate:"Ограничивать количество сообщений в минуту",test:"Тест",testAll:"Тест всем",save:"Сохранить",remove:"Удалить",pending:"В очереди",sent:"Отправлено (HA подтвердил действие)",
      orphaned:"В очереди для удалённых получателей (восстановите получателя)",dirty:"Сохраните настройки перед тестом",fresh:"Каталог HA недоступен",error:"Ошибка runtime",subscription:"Подписка на события",
      rejected:"Отклонено событий",dropped:"Пропущено событий",ready:"Готово",offline:"Интернет недоступен",
      unknown:"Состояние интернета неизвестно",blocked:"Заблокировано",retry:"Ожидание повтора",changed:"Получатель недоступен или изменён",
      unavailable:"HA недоступен",disabledRecipient:"Получатель отключён",rate:"Ограничение скорости",sending:"Отправляется",
      queueFull:"Отклонено: очередь заполнена",clearQueue:"Отменить очередь",confirmQueue:"Отменить все неотправленные уведомления?",cancelled:"Отменено",
      limitBlocked:"Сохранённый batch превышает лимит",waiting:"Ожидание",testResult:"Результат теста",discard:"Отменить несохранённые настройки уведомлений?",discardAction:"Отменить изменения",confirmTitle:"Подтверждение действия",enableQuestion:"Включить диспетчер уведомлений?"}
  };
  const lastLimitedRate=new WeakMap();
  let lastHistoryRecords=10000,lastHistoryDays=90;
  let notificationDraft=null, notificationBase=null, notificationRevision=null, notificationLanguage=null, notificationBusy=false;
  const nt=k=>notifyText[locale.language]?.[k]||notifyText.en[k]||k;
  const np="persistent_notification.create";
  const rootId="dh_notify_app";
  const groupId="default";
  let recipientTree, treeState, treeModel, selectedKey=null, groupExpanded=true;
  let editorTarget, editedRecipient, sensorValue, fieldHealth;
  const fieldHasValue=()=>selectedParameter==="internet"?!!notificationDraft?.internet_sensor:!!editedRecipient;
  function disposeFieldHealth(){fieldHealth?.destroy();fieldHealth=null}
  function mountFieldHealth(indicatorTarget,messageTarget,hasLastValue){
    disposeFieldHealth();
    fieldHealth=DHLibUI.mountHAFieldStatus({indicatorTarget,messageTarget,locale,
      resources:["states","entities","devices","areas"],status:latest?.ha_status,hasLastValue});
  }
  let recipientSplit, recipientExplorer, recipientEditor, recipientBreadcrumbs;
  let selectedParameter=null, editedParameter=null, paramsExpanded=true, rootExpanded=true, splitWidth=520;
  const paramsId="parameters";
  const parameterIds=["internet","integration","toast","queue","history"];
  const parameterId=k=>"parameter:"+k;
  const catalogState=value=>value?.runtime??value??{};
  const dhSource=value=>{
    const c=catalogState(value);
    const matches=(c.catalog??[]).filter(x=>x.dh_internet);
    return c.catalog_fresh&&matches.length===1?matches[0]:null;
  };
  const sensorStatus=value=>{
    const c=catalogState(value), id=notificationDraft?.internet_sensor;
    if(!id)return "unconfigured";
    const state=c.catalog_fresh?c.catalog?.find(x=>x.entity_id===id)?.state:null;
    return state==="on"?"online":state==="off"?"offline":"unknown";
  };
  const paramText={
    en:{parameters:"Parameters",internet:"Internet",integration:"HA integration",application:"Application",toast:"Toast",queue:"Queue",history:"History",maxRecords:"Maximum records",limitRecords:"Limit number of records",limitDays:"Limit retention days",oneLimit:"At least one retention limit must be enabled. System ceiling: 100,000 records (unfinished messages are protected).",days:"Retention days",records:"Records in database",depth:"Actual history depth",dbSize:"Database size",reclaimable:"Reclaimable space",vacuum:"VACUUM",vacuumHelp:"Reclaims unused database space and reduces its file size. Does not delete retained messages.",vacuumConfirm:"Compact the notification database? Delivery may pause briefly.",vacuumDisabled:"Enable Notification Manager to run VACUUM.",historyRefresh:"Refresh history statistics",historyUnavailable:"History statistics unavailable",historyLimit:"Unfinished messages are never removed automatically. Limits apply to completed history.",dayUnit:"days",before:"Before",after:"After",checkpointBusy:"WAL is busy; physical space may be reclaimed later.",unconfigured:"Not configured",online:"Online",detected:"Detected",notDetected:"Not detected",ambiguous:"Multiple matching sensors",install:"Install DH Internet App to monitor connectivity and recover the connection, or select an existing binary sensor.",use:"Use DH Internet App sensor",select:"Select a parameter or recipient in Explorer",warning:"Internet-dependent notifications are waiting for a configured, available internet source.",draft:"Unsaved source",saved:"Saved source",explorer:"Settings"},
    ru:{parameters:"Параметры",internet:"Интернет",integration:"Интеграция HA",application:"Приложение",toast:"Toast",queue:"Очередь",history:"История",maxRecords:"Максимум записей",limitRecords:"Ограничивать количество записей",limitDays:"Ограничивать глубину хранения",oneLimit:"Необходимо включить хотя бы одно ограничение. Системный максимум: 100 000 записей (неотправленные сообщения защищены).",days:"Глубина хранения (дней)",records:"Записей в БД",depth:"Фактическая глубина истории",dbSize:"Размер БД",reclaimable:"Освобождаемое место",vacuum:"VACUUM",vacuumHelp:"Освобождает неиспользуемое место в базе данных и уменьшает размер её файла. Не удаляет сохранённые сообщения.",vacuumConfirm:"Уплотнить базу уведомлений? Отправка может временно приостановиться.",vacuumDisabled:"Для VACUUM включите Notification Manager.",historyRefresh:"Обновить статистику истории",historyUnavailable:"Статистика истории недоступна",historyLimit:"Неотправленные сообщения не удаляются автоматически. Ограничения применяются к завершённой истории.",dayUnit:"дн.",before:"До",after:"После",checkpointBusy:"WAL занят; физическое место может освободиться позже.",unconfigured:"Не настроено",online:"Доступен",detected:"Обнаружено",notDetected:"Не обнаружено",ambiguous:"Несколько подходящих датчиков",install:"Установите DH Internet App для мониторинга интернета и восстановления соединения или выберите существующий бинарный сенсор.",use:"Использовать датчик DH Internet App",select:"Выберите параметр или получателя в проводнике",warning:"Уведомления, требующие интернет, ожидают настроенного и доступного источника.",draft:"Несохранённый источник",saved:"Сохранённый источник",explorer:"Настройки"}
  };
  const pt=k=>paramText[locale.language]?.[k]??paramText.en[k]??nt(k);
  try {
    const stored=Number(localStorage.getItem(PRODUCT+":recipient-split-width"));
    if(stored>=160&&stored<=1200)splitWidth=stored;
  }catch{}
  function disposeRecipientLayout(){
    disposeFieldHealth();
    $("settings-library-parking").append($("toast-settings"));
    if(recipientTree){treeState=recipientTree.getState();recipientTree.destroy();recipientTree=null}
    if(recipientSplit){splitWidth=recipientSplit.getState().width;recipientBreadcrumbs?.destroy();recipientExplorer?.destroy();recipientEditor?.destroy();recipientSplit.destroy()}
    recipientSplit=recipientExplorer=recipientEditor=recipientBreadcrumbs=null;
  }
  const recipientId=key=>"recipient:"+key;
  function notifyNode(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e}
  function notifyButton(text,fn,primary=false){const b=notifyNode("button",text,"dh-lib-ui-button"+(primary?" dh-lib-ui-primary":""));b.type="button";b.onclick=()=>{if(!notificationBusy&&stateFresh&&latest?.notifications?.config)fn()};return b}
  function notifyChange(){
    dirty.add("notifications");
    updateNotifications(latest?.notifications);
  }
  function notifyCheck(name,checked,change){const label=notifyNode("label",undefined,"notify-check");const e=notifyNode("input");e.type="checkbox";e.checked=checked;e.onchange=()=>{change(e.checked);notifyChange()};label.append(e,notifyNode("span",name));return label}
  function confirmAction(content,onConfirm,{destructive=false,confirmLabel}={}){
    return DHLibUI.openDialog({title:()=>nt("confirmTitle"),content,locale,
      destructive,confirmLabel,onConfirm});
  }
  function notifyReason(reason){return nt(({ready:"ready",internet_offline:"offline",internet_unknown:"unknown",blocked:"blocked",
    retry:"retry",unknown:"retry",recipient_unavailable:"changed",recipient_changed:"changed",ha_unavailable:"unavailable",
    recipient_disabled:"disabledRecipient",rate_limit:"rate",sending:"sending",frozen_batch_exceeds_limit:"limitBlocked"})[reason]||"waiting")}
  async function notifyCommand(topic,payload){
    if(notificationBusy||pending||!stateFresh)return false;
    const focused=editorTarget?.contains(document.activeElement)?document.activeElement:null;
    notificationBusy=true;pending=true;setBusy(true);notifyStatus(latest?.notifications);
    try{
      const response=await fetch("./api/command",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({topic,payload})});
      const v=await response.json();if(!response.ok)throw Error(v.error||"HTTP "+response.status);
      if(topic.endsWith("/config"))dirty.delete("notifications");
      ++stateRequest;render(v);$("result").textContent="";
      if(selectedParameter==="history"){
        if(v.vacuum){
          const out=$("history-vacuum-result");
          if(out)out.textContent=pt("before")+": "+historyBytes(v.vacuum.before_bytes)+" · "+pt("after")+": "+historyBytes(v.vacuum.after_bytes)+(v.vacuum.checkpoint_busy?" · "+pt("checkpointBusy"):"");
        }
        queueMicrotask(()=>$("history-refresh")?.click());
      }
      return true;
    }catch(e){stateFresh=false;$("result").textContent=e.message;return false}
    finally{
      notificationBusy=false;pending=false;setBusy(false);notifyStatus(latest?.notifications);
      if(focused?.isConnected&&document.activeElement===document.body)focused.focus({preventScroll:true});
      if(!stateFresh)void poll();
    }
  }
  function picker(domain,onConfirm){
    const state=catalogState(latest?.notifications);
    if(!stateFresh||!state?.catalog_fresh)return;
    const items=state.catalog.filter(x=>x.entity_id.startsWith(domain+"."));
    DHLibUI.openEntityPicker({items,domains:[domain],maxSelections:domain==="binary_sensor"?1:Infinity,
      locale,onConfirm:ids=>{
        const current=catalogState(latest?.notifications);
        if(!stateFresh||!current.catalog_fresh)return;
        onConfirm(ids.map(id=>items.find(x=>x.entity_id===id)).filter(x=>x&&current.catalog.some(y=>y.entity_id===x.entity_id&&y.key===x.key)));
      }});
  }
  // Product recommendations, not provider-enforced quotas. Only new recipients
  // receive these defaults; existing or explicitly unlimited values are unchanged.
  const recommendedRates=Object.freeze({
    telegram_bot:[15,"Group limit: 20/min. Leave headroom for other sends.","Лимит группы: 20/мин. Оставляем запас для других отправок."],
    smtp:[5,"Mail providers may throttle sending or impose daily quotas.","Почтовые сервисы ограничивают скорость и суточный объём."],
    persistent_notification:[60,"Local delivery; limits excessive HA notifications.","Локальная доставка; защита от потока уведомлений HA."],
    file:[60,"Local delivery; limits excessive file writes.","Локальная доставка; ограничение лишних записей в файл."],
    mobile_app:[10,"Reduces push notification flooding and throttling.","Меньше спама и риска ограничения push-уведомлений."],
    mqtt:[60,"Limits excessive broker traffic.","Ограничение лишнего трафика брокера."],
    rest:[10,"Reduces the risk of remote API throttling.","Меньше риска ограничения запросов к внешнему API."],
    unknown:[10,"Conservative default: delivery limits are unknown.","Осторожное значение: ограничения доставки неизвестны."]
  });
  function rateRecommendation(target,platform){
    const key=target===np?"persistent_notification":platform;
    // The native local channel is identified only by its exact action target.
    return Object.hasOwn(recommendedRates,key)&&
      (key!=="persistent_notification"||target===np)?recommendedRates[key]:recommendedRates.unknown;
  }
  function recipientRate(r,value){
    const c=catalogState(value);
    return rateRecommendation(r.target,recipientPlatform(r,c.catalog_fresh?c.catalog:undefined));
  }
  function updateRateRecommendation(row,r,value){
    const [rate,en,ru]=recipientRate(r,value);
    const title=row.querySelector("[data-rate-recommended]");
    const reason=row.querySelector("[data-rate-reason]");
    const label=nt("recommendedRate")+": "+rate;
    const description=locale.language==="ru"?ru:en;
    if(title.textContent!==label)title.textContent=label;
    if(reason.textContent!==description)reason.textContent=description;
  }
  function newRecipient(key,target,requiresInternet,platform){return {key,target,requires_internet:requiresInternet,consolidate:requiresInternet,max_length:4000,messages_per_minute:rateRecommendation(target,platform)[0],enabled:true,layout:"multiline",include_time:true,home:"",note:""}}
  // Product-owned channel icons. TreeTable only renders the supplied DOM.
  const recipientPlatform=(recipient,catalog)=>catalog?.find(x=>x.key===recipient.key&&x.entity_id.startsWith("notify."))?.integration;
  const recipientIcons=Object.freeze({telegram_bot:"send",smtp:"mail",file:"fileText",mobile_app:"smartphone",mqtt:"network",rest:"globe"});
  const recipientIconPaths=Object.freeze({
    folder:"M3 7V5h7l2 3h9v12H3Z",
    send:"M3 3l18 9-18 9 4-9-4-9ZM7 12h14",
    mail:"M3 5h18v14H3ZM3 6l9 7 9-7",
    bell:"M5 17h14l-2-3V9a5 5 0 0 0-10 0v5ZM10 20a2 2 0 0 0 4 0",
    fileText:"M5 3h9l5 5v13H5ZM14 3v6h5M8 13h8m-8 4h8",
    smartphone:"M7 2h10a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1ZM10 18h4",
    network:"M10 3h4v5h-4ZM3 16h5v5H3Zm13 0h5v5h-5ZM12 8v5M5.5 16v-3h13v3",
    globe:"M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20ZM2 12h20M12 2c-6 5-6 15 0 20 6-5 6-15 0-20Z",
    messageSquare:"M3 4h18v13H9l-6 4Z M7 9h10m-10 4h6"
  });
  function recipientIcon(recipient,catalog){
    if(recipient.target===np)return "bell";
    const platform=recipientPlatform(recipient,catalog);
    return Object.hasOwn(recipientIcons,platform)?recipientIcons[platform]:"messageSquare";
  }
  function renderRecipientIcon(node){
    if(Object.hasOwn(recipientIconPaths,node.icon)){
      const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg"),path=document.createElementNS(ns,"path");
      for(const [key,value] of Object.entries({viewBox:"0 0 24 24",width:16,height:16,fill:"none",stroke:"currentColor","stroke-width":"1.6","stroke-linecap":"round","stroke-linejoin":"round","aria-hidden":"true",focusable:"false","data-notify-icon":node.icon}))svg.setAttribute(key,String(value));
      path.setAttribute("d",recipientIconPaths[node.icon]);svg.append(path);return svg;
    }
    return DHLibUI.createIcon(node.id===rootId?"dashboard":node.id===paramsId?"settings":node.id===parameterId("internet")?"network":node.id===parameterId("integration")?"package":node.id===parameterId("toast")?"changes":"calendar",{size:16});
  }
  function integrationLabel(recipient,catalog){
    if(recipient.target===np)return "Home Assistant";
    const platform=recipientPlatform(recipient,catalog);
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
        const result=await DHLibUI.copyText(yaml,{locale});
        copy.textContent=nt(result.ok?"copied":"copyFailed");
      });
      h.append(copy);box.append(h,pre);
    }
    return box;
  }
  function changeManager(enabled){
    const cfg=latest?.notifications?.config;
    if(!cfg||notificationBusy||pending||cfg.enabled===enabled)return;
    const revision=latest.notifications.config_revision;
    const apply=()=>notifyCommand("internal/notifications/config",{config:{...structuredClone(cfg),enabled},revision});
    const isDirty=dirty.has("notifications");
    const prompts=[...(isDirty?[nt("discard")]:[]),...(enabled?[nt("enableQuestion")]:[])];
    if(prompts.length){
      const body=notifyNode("div");
      for(const text of prompts)body.append(notifyNode("p",text));
      confirmAction(body,apply,{destructive:isDirty,confirmLabel:()=>nt(enabled?"enable":"disable")});
    }else return apply();
  }
  function disabledScreen(messages=false){
    const surface=notifyNode("div",undefined,"notify-disabled-screen");
    surface.dataset.language=locale.language;
    const card=notifyNode("div",undefined,"notify-disabled-content");
    const symbol=notifyNode("span","⏻","notify-disabled-symbol");symbol.setAttribute("aria-hidden","true");
    const heading=notifyNode("h2",nt("disabledTitle"));
    if(!messages)heading.id="notification-title";
    const enable=notifyButton(nt("enable"),()=>changeManager(true),true);
    enable.id=messages?"messages-enable":"notifications-enabled";
    enable.disabled=notificationBusy||pending||["invalid_settings","settings_commit_uncertain"].includes(latest?.notifications?.error);
    const actions=notifyNode("div",undefined,"notify-disabled-actions");actions.append(enable);
    if(messages)actions.append(notifyButton(nt("viewHistory"),()=>{showDisabledHistory=true;syncMessages()}));
    if(["invalid_settings","settings_commit_uncertain"].includes(latest?.notifications?.error)){
      heading.textContent=locale.language==="ru"?"Повреждены настройки уведомлений":"Notification settings are invalid";
      card.append(symbol,heading,notifyNode("p",locale.language==="ru"?"Исходный файл сохранён. Восстановите исправную резервную копию настроек.":"Original file preserved. Restore a valid settings backup.","notify-muted"));
      if(messages)card.append(actions);
    }else card.append(symbol,heading,notifyNode("p",nt("inactive"),"notify-muted"),actions);
    surface.append(card);return surface;
  }
  function syncMessages(){
    if(activePage!=="messages")return;
    const cfg=latest?.notifications?.config;
    if(cfg?.enabled===true)showDisabledHistory=false;
    if(cfg?.enabled===true||showDisabledHistory){
      if(!messagesTarget.querySelector("iframe"))mountMessages();
      return;
    }
    if(cfg?.enabled===false){
      const old=messagesTarget.querySelector(".notify-disabled-screen");
      if(!old||old.dataset.language!==locale.language)messagesTarget.replaceChildren(disabledScreen(true));
      const button=$("messages-enable");if(button)button.disabled=notificationBusy||pending||["invalid_settings","settings_commit_uncertain"].includes(latest?.notifications?.error);
    }else{
      messagesTarget.replaceChildren(notifyNode("p",nt(latest?"missing":"loading"),"notify-disabled-screen"));
    }
  }
  function buildNotifications(value){
    if(!value||!notificationDraft)return;
    notificationLanguage=locale.language;
    disposeRecipientLayout();
    editorTarget=editedRecipient=sensorValue=editedParameter=null;
    const d=notificationDraft;
    notifyPanel.replaceChildren();
    if(!d.enabled){notifyPanel.append(disabledScreen());notifyStatus(value);return;}
    const header=notifyNode("div",undefined,"notify-header");
    const heading=notifyNode("h2",nt("title"),"dh-lib-ui-settings-title");heading.id="notification-title";
    const badge=notifyNode("span",nt(d.enabled?"enabled":"disabled"),"notify-state");
    badge.dataset.tone=d.enabled?"ok":"off";
    const toggle=notifyButton(nt("disable"),()=>changeManager(false));toggle.id="notifications-enabled";
    header.append(heading,badge,toggle);notifyPanel.append(header);
    const status=notifyNode("div",undefined,"notify-status");status.id="notification-runtime-status";notifyPanel.append(status);
    const splitHost=notifyNode("div",undefined,"notify-recipient-workbench");
    notifyPanel.append(splitHost);
    recipientSplit=DHLibUI.mountSplitView({target:splitHost,width:splitWidth,locale,onChange:state=>{
      splitWidth=state.width;
      try{localStorage.setItem(PRODUCT+":recipient-split-width",String(splitWidth))}catch{}
    }});
    recipientExplorer=DHLibUI.mountExplorer({target:recipientSplit.left});
    recipientEditor=DHLibUI.mountEditorArea({target:recipientSplit.right});
    const addNotify=()=>picker("notify",items=>{
      const added=items.filter(item=>!notificationDraft.recipients.some(r=>r.key===item.key));
      addRecipients(added.map(item=>newRecipient(item.key,item.entity_id,item.integration==="telegram_bot",item.integration)));
    });
    const addPersistent=()=>addRecipients([newRecipient(np,np,false)]);
    const groupActions=()=>[
      {id:"add",label:nt("add"),disabled:notificationBusy||!stateFresh||!notificationDraft.enabled||!catalogState(latest?.notifications).catalog_fresh,run:addNotify},
      {id:"persistent",label:nt("persistent"),disabled:notificationBusy||!notificationDraft.enabled||!latest?.notifications?.config||notificationDraft.recipients.some(r=>r.key===np),run:addPersistent}
    ];
    const treeTarget=notifyNode("div",undefined,"notify-tree");
    editorTarget=recipientEditor.content;
    recipientExplorer.content.append(treeTarget);
    recipientBreadcrumbs=DHLibUI.mountBreadcrumbs({target:recipientEditor.breadcrumbs,locale,items:[{id:groupId,label:()=>nt("defaultGroup")}]});
    const nodes=recipientNodes(value);
    recipientTree=DHLibUI.mountTreeTable({
      ...treeState, target:treeTarget, locale, nodes,
      preserveExpandedRootIds:[rootId],
      selectedId:selectedParameter?parameterId(selectedParameter):selectedKey===null?null:recipientId(selectedKey),
      expandedIds:[...(rootExpanded?[rootId]:[]),...(groupExpanded?[groupId]:[]),...(paramsExpanded?[paramsId]:[])],
      onStateChange(state){
        if(notificationDraft.recipients.length)groupExpanded=state.expandedIds.includes(groupId);
        paramsExpanded=state.expandedIds.includes(paramsId);
        rootExpanded=state.expandedIds.includes(rootId);
      },
      hierarchyLabel:()=>pt("explorer"), statusLabel:()=>nt("status"),
      columnWidths:{"$hierarchy":240,...treeState?.columnWidths},
      getRootActions:groupActions,getActions:id=>id===groupId?groupActions():[],
      renderIcon:renderRecipientIcon,
      columns:[
        {id:"enabled",label:()=>nt("recipientState"),width:82,sortable:false},
        {id:"pending",label:()=>nt("pending"),width:85,align:"end",sortable:false}
      ],
      onSelect(id){
        if(notificationBusy)return;
        const param=parameterIds.find(k=>parameterId(k)===id);
        const key=notificationDraft.recipients.find(r=>recipientId(r.key)===id)?.key;
        if(!param&&(key===undefined||!notificationDraft.enabled))return;
        selectedParameter=param??null;
        selectedKey=key??null;
        updateNotifications(latest?.notifications);
      }
    });
    recipientExplorer.setHeader({title:()=>pt("explorer"),locale,items:[
      {id:"new",label:()=>nt("add"),iconName:"plus",onClick:()=>recipientTree.openActions(null,recipientExplorer.root.querySelector(".dh-lib-ui-explorer-tools button"))},
      ...DHLibUI.createTreeExpansionActions(recipientTree,{locale})
    ]});
    treeModel=undefined;
    const footer=notifyNode("div",undefined,"notify-header");
    const all=notifyButton(nt("testAll"),()=>notifyCommand("internal/notifications/test",{key:null}));all.dataset.test="true";
    const save=notifyButton(nt("save"),()=>notifyCommand("internal/notifications/config",{config:structuredClone(notificationDraft),revision:notificationRevision}),true);save.id="notifications-save";
    const reload=notifyButton(locale.language==="ru"?"Загрузить актуальные настройки":"Reload saved settings",()=>{
      confirmAction(nt("discard"),()=>{dirty.delete("notifications");notificationBase=null;render(latest);$("result").textContent=""},{destructive:true,confirmLabel:()=>nt("discardAction")});
    });reload.id="notifications-conflict-reload";reload.hidden=true;footer.append(all,reload,save);
    recipientEditor.actions.append(footer);
    const result=notifyNode("div",undefined,"notify-status");result.id="notification-test-result";recipientEditor.actions.append(result);
    updateNotifications(value);
  }
  function addRecipients(recipients){
    if(!recipients.length)return;
    const wasEmpty=!notificationDraft.recipients.length;
    notificationDraft.recipients.push(...recipients);
    selectedParameter=null;selectedKey??=recipients[0].key;
    notifyChange();
    if(wasEmpty||!rootExpanded||!groupExpanded)recipientTree.reveal(recipientId(selectedKey));
  }
  const recipientTarget=(recipient,catalog)=>catalog?.find(x=>x.key===recipient.key&&x.entity_id.startsWith("notify."))?.entity_id||recipient.target;
  function recipientTitle(recipient,catalog){
    return recipient.note?.trim()||catalog?.find(x=>x.key===recipient.key&&x.entity_id.startsWith("notify."))?.name||recipientTarget(recipient,catalog);
  }
  function recipientNodes(value){
    const runtime=value?.runtime;
    const pendingCounts=new Map(runtime?.pending?.map(x=>[x.recipient,x.count]));
    return [{id:rootId,label:rootId,selectable:false,children:[{
      id:groupId,label:nt("defaultGroup"),description:nt("recipients"),selectable:false,icon:"folder",
      children:(notificationDraft.enabled?notificationDraft.recipients:[]).map(r=>{
        const status=runtime?.statuses?.[r.key];
        const reason=!r.enabled?nt("disabledRecipient"):notifyReason(status?.reason);
        return {
          id:recipientId(r.key),label:recipientTitle(r,runtime?.catalog),description:recipientTarget(r,runtime?.catalog),icon:recipientIcon(r,runtime?.catalog_fresh?runtime.catalog:undefined),
          cells:{enabled:nt(r.enabled?"enabled":"disabled"),pending:pendingCounts.get(r.key)??0},
          value:reason+(status?.batch?.duplicate_possible?" · ⚠":"")
        };
      })
    },{id:paramsId,label:pt("parameters"),selectable:false,children:parameterIds.map(k=>{
      const item={id:parameterId(k),label:pt(k)};
      if(k==="internet"){
        const status=sensorStatus(value);
        item.value=pt(status);
        item.status={tone:status==="online"?"ok":status==="offline"?"error":"warning",label:pt(status)};
      }
      return item;
    })}]}];
  }
  function buildParameterEditor(k){
    const box=notifyNode("div",undefined,"notify-parameter");
    box.append(notifyNode("h3",pt(k)));
    if(k==="toast"){
      box.append($("toast-settings"));
    }else if(k==="integration")box.append(eventHelp());
    else if(k==="queue"){
      const clear=notifyButton(nt("clearQueue"),()=>{
        const c=latest?.notifications?.runtime?.clear_confirmation;
        if(c?.count)confirmAction(nt("confirmQueue")+" ("+c.count+")",
          ()=>notifyCommand("internal/notifications/clear",{confirm:true,count:c.count,token:c.token}),{destructive:true,confirmLabel:()=>nt("clearQueue")});
      });clear.id="notifications-clear";box.append(clear);
    }else if(k==="history"){
      buildHistoryEditor(box);
    }else{
      const line=notifyNode("div",undefined,"notify-header");
      const link=notifyNode("a","DH Internet App");
      link.href="https://github.com/DigitalHouses/home-assistant-apps/tree/main/digitalhouses_internet_app";
      link.target="_blank";link.rel="noopener noreferrer";
      const detected=notifyNode("span");detected.id="internet-discovery";
      line.append(link,detected);box.append(line);
      const help=notifyNode("p",pt("install"),"notify-muted");help.id="internet-install";box.append(help);
      const use=notifyButton(pt("use"),()=>{const candidate=dhSource(latest?.notifications);if(candidate){notificationDraft.internet_sensor=candidate.entity_id;notifyChange()}});
      use.id="internet-use-dh";box.append(use);
      const sensor=notifyNode("div",undefined,"notify-header");
      sensorValue=notifyNode("small");sensorValue.id="internet-source";
      const sensorLabel=notifyNode("span",nt("internet"));sensor.append(sensorLabel,sensorValue);
      const choose=notifyButton(nt("choose"),()=>picker("binary_sensor",items=>{if(items.length){notificationDraft.internet_sensor=items[0].entity_id;notifyChange()}}));choose.dataset.catalog="true";
      sensor.append(choose,notifyButton(nt("clear"),()=>{notificationDraft.internet_sensor=null;notifyChange()}));box.append(sensor);
      const healthMessage=notifyNode("div");box.append(healthMessage);
      mountFieldHealth(sensorLabel,healthMessage,!!notificationDraft.internet_sensor);
      const state=notifyNode("p");state.id="internet-state";box.append(state);
      const warning=notifyNode("p",pt("warning"),"notify-muted");warning.id="internet-warning";box.append(warning);
    }
    return box;
  }
  function historyBytes(n){
    if(!Number.isSafeInteger(n)||n<0)return "—";
    const [divisor,unit]=n>=1000000?[10000,"MB"]:[10,"KB"];
    const hundredths=Math.round(n/divisor);
    return (hundredths/100).toFixed(2)+" "+unit;
  }
  function buildHistoryEditor(box){
    const form=notifyNode("div",undefined,"notify-recipient-fields");
    const field=(label,control)=>{const e=notifyNode("label",undefined,"notify-field");e.append(notifyNode("span",label),control);return e};
    const number=(value,max,change)=>{
      const input=notifyNode("input",undefined,"dh-lib-ui-input");
      input.type="number";input.min=1;input.max=max;input.step=1;input.required=true;input.value=value??"";
      input.oninput=()=>{change(input.validity.valid&&input.value!==""?Number(input.value):null);notifyChange()};
      return input;
    };
    if(notificationDraft.history_max_records>0)lastHistoryRecords=notificationDraft.history_max_records;
    if(notificationDraft.history_retention_days>0)lastHistoryDays=notificationDraft.history_retention_days;
    const max=number(notificationDraft.history_max_records||lastHistoryRecords,100000,v=>{
      notificationDraft.history_max_records=v;if(v)lastHistoryRecords=v;
    });
    const days=number(notificationDraft.history_retention_days||lastHistoryDays,365,v=>{
      notificationDraft.history_retention_days=v;if(v)lastHistoryDays=v;
    });
    const maxField=field(pt("maxRecords"),max),daysField=field(pt("days"),days);
    const limitCount=notifyNode("input"),limitDays=notifyNode("input");
    limitCount.type=limitDays.type="checkbox";
    limitCount.checked=notificationDraft.history_max_records!==0;
    limitDays.checked=notificationDraft.history_retention_days!==0;
    limitCount.id="history-limit-count";limitDays.id="history-limit-days";
    max.id="history-max-records";days.id="history-retention-days";
    function visibility(){
      maxField.hidden=!limitCount.checked;daysField.hidden=!limitDays.checked;
      limitCount.disabled=notificationBusy||!limitDays.checked;
      limitDays.disabled=notificationBusy||!limitCount.checked;
    }
    limitCount.onchange=()=>{
      notificationDraft.history_max_records=limitCount.checked?lastHistoryRecords:0;
      if(limitCount.checked)max.value=lastHistoryRecords;
      visibility();notifyChange();
    };
    limitDays.onchange=()=>{
      notificationDraft.history_retention_days=limitDays.checked?lastHistoryDays:0;
      if(limitDays.checked)days.value=lastHistoryDays;
      visibility();notifyChange();
    };
    visibility();
    form.append(field(pt("limitRecords"),limitCount),maxField,field(pt("limitDays"),limitDays),daysField);
    box.append(form,notifyNode("p",pt("oneLimit"),"notify-muted"),notifyNode("p",pt("historyLimit"),"notify-muted"));
    const stats=notifyNode("div",undefined,"notify-recipient-fields");
    const values={};
    for(const k of ["records","depth","dbSize","reclaimable"]){
      const line=notifyNode("div",undefined,"notify-field"),v=notifyNode("span","—");
      line.append(notifyNode("span",pt(k)),v);stats.append(line);values[k]=v;
    }
    box.append(stats);
    const help=notifyNode("p",pt("vacuumHelp"),"notify-muted");
    const result=notifyNode("p",undefined,"notify-muted");result.id="history-vacuum-result";
    const vacuum=notifyButton(pt("vacuum"),()=>confirmAction(pt("vacuumConfirm"),()=>notifyCommand("internal/notifications/vacuum",{confirm:true}),{confirmLabel:()=>pt("vacuum")}));
    vacuum.id="history-vacuum";vacuum.disabled=true;
    const unavailable=notifyNode("p",pt("vacuumDisabled"),"notify-muted");unavailable.hidden=true;
    const refresh=notifyButton(pt("historyRefresh"),()=>load());refresh.id="history-refresh";
    async function load(){
      if(refresh.dataset.loading)return;
      refresh.dataset.loading="1";
      try{
        const response=await fetch("./api/history",{cache:"no-store"});
        if(!response.ok)throw Error();
        const data=await response.json();
        if(!box.isConnected)return;
        values.records.textContent=String(data.records);
        const age=data.oldest_at?Math.max(0,(Date.now()-Date.parse(data.oldest_at))/86400000):0;
        values.depth.textContent=age.toFixed(1)+" "+pt("dayUnit");
        values.dbSize.textContent=historyBytes(data.database_bytes);
        values.reclaimable.textContent=historyBytes(data.reclaimable_bytes);
        vacuum.dataset.available=data.can_vacuum?"1":"0";
        unavailable.hidden=data.can_vacuum;unavailable.textContent=pt("vacuumDisabled");
      }catch{
        vacuum.dataset.available="0";unavailable.hidden=false;unavailable.textContent=pt("historyUnavailable");
      }finally{
        delete refresh.dataset.loading;notifyStatus(latest?.notifications);
      }
    }
    box.append(refresh,vacuum,help,unavailable,result);
    void load();
  }
  function updateInternet(value){
    if(selectedParameter!=="internet"||!$("internet-discovery"))return;
    const c=catalogState(value), candidate=dhSource(value), status=sensorStatus(value);
    const matches=(c.catalog??[]).filter(x=>x.dh_internet);
    $("internet-discovery").textContent=!c.catalog_fresh?nt("fresh"):candidate?pt("detected"):matches.length>1?pt("ambiguous"):pt("notDetected");
    $("internet-discovery").dataset.tone=candidate?"ok":"warning";
    $("internet-install").hidden=!!candidate||!c.catalog_fresh;
    const use=$("internet-use-dh");use.hidden=!candidate;use.disabled=notificationBusy||!candidate||notificationDraft.internet_sensor===candidate.entity_id;
    if(candidate)use.title=candidate.entity_id;
    sensorValue.textContent=notificationDraft.internet_sensor||"—";
    $("internet-state").textContent=pt(status)+" · "+pt(notificationDraft.internet_sensor===value?.config?.internet_sensor?"saved":"draft");
    $("internet-state").dataset.tone=status==="online"?"ok":status==="offline"?"error":"warning";
    $("internet-warning").hidden=!(status!=="online"&&notificationDraft.recipients.some(r=>r.enabled&&r.requires_internet));
  }
  function buildRecipientEditor(r){
    const row=notifyNode("div",undefined,"notify-recipient");
    const title=notifyNode("div",undefined,"notify-header");
    const info=notifyNode("div",undefined,"notify-name");
    const integration=notifyNode("small",undefined,"notify-muted");
    integration.dataset.recipientIntegration="";
    const heading=notifyNode("h3");
    heading.dataset.recipientTitle="";
    const headingText=notifyNode("span");headingText.dataset.recipientTitle="";
    delete heading.dataset.recipientTitle;heading.append(headingText);
    const healthMessage=notifyNode("div");
    info.append(heading,notifyNode("small",recipientTarget(r,catalogState(latest?.notifications).catalog),"notify-muted"),integration,healthMessage);
    if(r.target!==np)mountFieldHealth(heading,healthMessage,true);
    title.append(info);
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
    const form=notifyNode("div",undefined,"notify-recipient-fields");
    // One shared label/control grid, including checkboxes and message formatting.
    const field=(label,control)=>{
      const item=notifyNode("label",undefined,"notify-field");
      item.append(notifyNode("span",label),control);
      return item;
    };
    const check=(name,checked,change)=>{
      const input=notifyNode("input");input.type="checkbox";input.checked=checked;
      input.onchange=()=>{change(input.checked);notifyChange()};
      return field(name,input);
    };
    const select=notifyNode("select",undefined,"dh-lib-ui-select");
    select.setAttribute("aria-label",nt("layout"));
    for(const [v,t] of [["single_line","single"],["multiline","multi"]])select.append(option(v,nt(t)));
    select.value=r.layout;select.onchange=()=>{r.layout=select.value;notifyChange()};
    const lim=notifyNode("input",undefined,"dh-lib-ui-input");
    lim.type="number";lim.min=2;lim.max=4000;lim.value=r.max_length;
    lim.oninput=()=>{r.max_length=Number(lim.value);notifyChange()};
    const rpm=notifyNode("input",undefined,"dh-lib-ui-input");
    const validRate=value=>Number.isInteger(value)&&value>=1&&value<=3600;
    rpm.type="number";rpm.min=1;rpm.max=3600;rpm.step=1;rpm.required=true;
    const rateDefault=()=>recipientRate(r,latest?.notifications)[0];
    rpm.value=r.messages_per_minute===0?(lastLimitedRate.get(r)??rateDefault()):(r.messages_per_minute??"");
    rpm.hidden=r.messages_per_minute===0;
    rpm.setAttribute("aria-label",nt("perMinute"));
    rpm.setAttribute("aria-describedby","recipient-rate-reason");
    const advice=notifyNode("div",undefined,"notify-rate-advice");
    const recommended=notifyNode("span");recommended.dataset.rateRecommended="";
    const reason=notifyNode("small",undefined,"notify-muted");reason.dataset.rateReason="";reason.id="recipient-rate-reason";
    advice.append(recommended,reason);
    const rateControl=notifyNode("div",undefined,"notify-rate-control");
    rateControl.append(rpm,advice);
    const rateField=field(nt("perMinute"),rateControl);
    rateField.classList.add("notify-rate-field");
    rpm.oninput=()=>{
      r.messages_per_minute=rpm.validity.valid&&rpm.value!==""?Number(rpm.value):null;
      if(validRate(r.messages_per_minute))lastLimitedRate.set(r,r.messages_per_minute);
      notifyChange();
    };
    const limited=check(nt("limitRate"),r.messages_per_minute!==0,v=>{
      if(!v){
        if(validRate(r.messages_per_minute))lastLimitedRate.set(r,r.messages_per_minute);
        r.messages_per_minute=0;
      }else{
        r.messages_per_minute=lastLimitedRate.get(r)??rateDefault();
        rpm.value=r.messages_per_minute;
      }
      rpm.hidden=!v;
    });
    const consolidation=check(nt("consolidate"),r.consolidate,v=>r.consolidate=v);
    consolidation.hidden=!r.requires_internet;
    const note=notifyNode("textarea",undefined,"dh-lib-ui-textarea");
    note.rows=2;note.maxLength=1024;note.value=r.note||"";
    note.oninput=()=>{r.note=note.value;notifyChange()};
    form.append(
      check(nt("enabled"),r.enabled,v=>r.enabled=v),
      check(nt("time"),r.include_time,v=>r.include_time=v),
      field(nt("layout"),select),
      field(nt("limit"),lim),
      limited,
      rateField,
      check(nt("required"),r.requires_internet,v=>{
        r.requires_internet=v;
        if(!v)r.consolidate=false;
        consolidation.querySelector("input").checked=r.consolidate;
        consolidation.hidden=!v;
      }),
      consolidation,
      field(nt("note"),note)
    );
    row.append(form);
    return row;
  }
  function updateNotifications(value){
    if(recipientTree){
      const nodes=recipientNodes(value);
      const selectedId=selectedParameter?parameterId(selectedParameter):selectedKey===null?null:recipientId(selectedKey);
      const model=JSON.stringify([nodes,selectedId]);
      if(treeModel!==model){
        recipientTree.update({nodes,selectedId});
        treeModel=model;
      }
      const selected=notificationDraft.enabled?notificationDraft.recipients.find(r=>r.key===selectedKey):undefined;
      if(selected!==editedRecipient||selectedParameter!==editedParameter){
        disposeFieldHealth();
        $("settings-library-parking").append($("toast-settings"));
        editorTarget.replaceChildren(selectedParameter?buildParameterEditor(selectedParameter):selected?buildRecipientEditor(selected):notifyNode("p",pt("select"),"notify-muted"));
        editedRecipient=selected;editedParameter=selectedParameter;
      }
      const crumbItems=selectedParameter?[{id:paramsId,label:()=>pt("parameters")},{id:parameterId(selectedParameter),label:()=>pt(selectedParameter)}]:[{id:groupId,label:()=>nt("defaultGroup")}];
      crumbItems.unshift({id:rootId,label:rootId});
      if(selected)crumbItems.push({id:recipientId(selected.key),label:recipientTitle(selected,value?.runtime?.catalog)});
      const crumbSignature=JSON.stringify(crumbItems.map(x=>[x.id,typeof x.label==="function"?x.label():x.label]));
      if(recipientEditor.breadcrumbs.dataset.signature!==crumbSignature){
        recipientBreadcrumbs.update(crumbItems);recipientEditor.breadcrumbs.dataset.signature=crumbSignature;
      }
      if(selected){
        editorTarget.querySelector("[data-recipient-title]").textContent=recipientTitle(selected,value?.runtime?.catalog);
        editorTarget.querySelector("[data-recipient-integration]").textContent=integrationLabel(selected,value?.runtime?.catalog);
        updateRateRecommendation(editorTarget,selected,value);
      }
      updateInternet(value);
      fieldHealth?.update(stateFresh?latest?.ha_status:null,fieldHasValue());
    }
    notifyStatus(value);
  }
  function notifyStatus(value){
    const runtime=value?.runtime, cfg=value?.config, isDirty=dirty.has("notifications");
    const unavailable=notificationBusy||!stateFresh||!cfg||["invalid_settings","settings_commit_uncertain"].includes(value?.error);
    const box=$("notification-runtime-status");
    if(box){const text=[];if(!cfg)text.push(nt("missing"));if(value?.error||runtime?.error)text.push(nt("error")+" · "+(value.error||runtime.error));
      if(runtime)text.push(nt("subscription")+": "+(runtime.subscription?.state||"waiting"),nt("pending")+": "+runtime.pending.reduce((n,x)=>n+x.count,0),
        ...(runtime.orphaned?[nt("orphaned")+": "+runtime.orphaned]:[]),
        nt("rejected")+": "+runtime.rejected,...(runtime.capacity_rejected?[nt("queueFull")+": "+runtime.capacity_rejected]:[]),nt("dropped")+": "+(runtime.event_dispatch?.dropped||0),...(!runtime.catalog_fresh?[nt("fresh")]:[]));
      box.textContent=text.join(" · ")}
    for(const e of notifyPanel.querySelectorAll("[data-catalog]"))e.disabled=unavailable||!catalogState(value).catalog_fresh;
    for(const e of notifyPanel.querySelectorAll("[data-test]"))e.disabled=unavailable||isDirty||!runtime||!!runtime.error||!cfg.recipients.some(r=>r.enabled&&(!e.dataset.key||e.dataset.key===r.key));
    for(const input of notifyPanel.querySelectorAll(".notify-recipient input,.notify-recipient select,.notify-recipient textarea"))input.disabled=notificationBusy;
    const remove=notifyPanel.querySelector("[data-remove-recipient]");
    if(remove)remove.disabled=unavailable;
    const clearQueue=$("notifications-clear");if(clearQueue)clearQueue.disabled=unavailable||isDirty||!runtime?.clear_confirmation?.count||!!runtime.error||Object.values(runtime.statuses||{}).some(s=>s.batch?.state==="sending");
    const conflict=isDirty&&!!value?.config_revision&&notificationRevision!==value.config_revision;
    const reload=$("notifications-conflict-reload");if(reload){reload.hidden=!conflict;reload.disabled=unavailable}
    const save=$("notifications-save");if(save)save.disabled=unavailable||conflict||!isDirty||!Number.isInteger(notificationDraft?.history_max_records)||notificationDraft.history_max_records<0||notificationDraft.history_max_records>100000||!Number.isInteger(notificationDraft?.history_retention_days)||notificationDraft.history_retention_days<0||notificationDraft.history_retention_days>365||(!notificationDraft.history_max_records&&!notificationDraft.history_retention_days)||notificationDraft?.recipients.some(r=>!Number.isInteger(r.max_length)||r.max_length<2||r.max_length>4000||!Number.isInteger(r.messages_per_minute)||r.messages_per_minute<0||r.messages_per_minute>3600);
    const countLimit=$("history-limit-count"),daysLimit=$("history-limit-days");
    if(countLimit&&daysLimit){countLimit.disabled=notificationBusy||!daysLimit.checked;daysLimit.disabled=notificationBusy||!countLimit.checked;$("history-max-records").disabled=notificationBusy;$("history-retention-days").disabled=notificationBusy;}
    const vacuum=$("history-vacuum");if(vacuum)vacuum.disabled=unavailable||isDirty||vacuum.dataset.available!=="1"||!runtime||!!runtime.error||Object.values(runtime.statuses||{}).some(s=>s.batch?.state==="sending");
    const toggle=$("notifications-enabled");if(toggle)toggle.disabled=unavailable||pending;
    const messageEnable=$("messages-enable");if(messageEnable)messageEnable.disabled=unavailable||pending;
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
      disposeRecipientLayout();editorTarget=editedRecipient=sensorValue=editedParameter=null;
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
      notificationBase=key;notificationRevision=value.config_revision;
      if(!draft.enabled||!draft.recipients.some(r=>r.key===selectedKey))selectedKey=null;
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
    if(!dirty.size)return;
    event.preventDefault();
    const href=event.currentTarget.href;
    confirmAction(nt("discard"),()=>{window.location.assign(href)},{destructive:true,confirmLabel:()=>nt("discardAction")});
  });
  const toastTarget = $("toast-settings");
  const toast = globalThis.DHLibJournalToast?.mount({
    product: PRODUCT, language: () => locale.language, settingsTarget: toastTarget, onEvents: poll
  });
  toastTarget.hidden = !toast;
  let languageWrite=Promise.resolve();
  let savedLanguage=initial?.notification_language;
  function syncLanguage(language){
    languageWrite=languageWrite.catch(()=>{}).then(async()=>{
      if(savedLanguage===language)return;
      const response=await fetch("./api/command",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({topic:"internal/notifications/language",payload:{language}})});
      if(!response.ok)throw Error("Language save failed");
      savedLanguage=language;
    }).catch(()=>{$("result").textContent=locale.language==="ru"?"Не удалось сохранить язык уведомлений":"Could not save notification language"});
  }
  locale.subscribe(language => {
    syncLanguage(language);
    if (activePage === "messages") {
      if(messagesTarget.querySelector("iframe"))mountMessages();else syncMessages();
    }
    renderNotifications(latest?.notifications);
    toast?.setLanguage(language);
  });
  showPage(activePage);
  if (initial) render(initial);
  else poll();
  setInterval(poll, 3000);
}
initialize().catch(error => { $("result").textContent = error.message; });
