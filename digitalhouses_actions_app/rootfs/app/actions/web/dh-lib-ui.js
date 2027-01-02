"use strict";
(() => {
  const VERSION = "0.12.0";
  const themes = new Set(["auto", "light", "dark"]);
  // BEGIN GENERATED LOCALES
  const words = {"en":{"settings":"Settings","refresh":"Refresh data","available":"Available","statuses":"Service status","ok":"OK","error":"Error","warning":"Warning","unknown":"Unknown","disabled":"Disabled","app":"Application","interface":"Interface","config":"Configuration","diagnostics":"Diagnostics","version":"Installed version","latest":"Available version","timezone":"HA timezone","check":"Check version","update":"Install update","restart":"Restart","language":"Language","theme":"Theme","toast":"Notifications","import":"Import JSON","export":"Export JSON","telemetry":"Telemetry","debug":"DEBUG","name":"English","nav":"App sections","home":"Home","overview":"Overview","status":"Status","log":"LOG","ha":"Home Assistant","mqtt":"MQTT","sync":"DH Sync","overall":"Overall status","noServices":"No service data","system":"System","light":"Light","dark":"Dark","pickerTitle":"Select entities","pickerClose":"Close","pickerSearch":"Search name, entity_id or device","pickerArea":"Area","pickerDomain":"Domain","pickerIntegration":"Integration","pickerAvailability":"Availability","pickerAllAreas":"All areas","pickerNoArea":"No area","pickerAllDomains":"All domains","pickerAllIntegrations":"All integrations","pickerNoIntegration":"No integration","pickerAllStates":"All states","pickerAvailable":"Available","pickerUnavailable":"Unavailable","pickerMissing":"Not found","pickerOutside":"Outside filters","pickerUsed":"Assigned to","pickerFound":"Found","pickerNarrow":"Refine filters","pickerEmpty":"No matching entities","pickerSelected":"Selected","pickerCancel":"Cancel","pickerApply":"Apply selection","pickerDeviceTitle":"Select devices","pickerAreaTitle":"Select areas","pickerDeviceSearch":"Search name, device ID, manufacturer or model","pickerAreaSearch":"Search area name or ID","pickerDeviceEmpty":"No matching devices","pickerAreaEmpty":"No matching areas","pickerShowOther":"Show other entities","pickerInvalidSelection":"Invalid selection","treeLabel":"Tree","treeExpand":"Expand","treeExpandAll":"Expand all","treeCollapseAll":"Collapse all","treeCollapse":"Collapse","treeActions":"Actions","confirm":"Confirm","treeTableLabel":"Tree table","tableLabel":"Table","treeObject":"Object","resizeColumn":"Resize column","resizeExplorer":"Resize Explorer","toolbar":"Toolbar","actions":"Actions","breadcrumbs":"Object path","codeSearch":"Search source","codePrevious":"Previous match","codeNext":"Next match","codeCopy":"Copy","codeDownload":"Download","codeOpenSource":"GitHub","codeSource":"Source file","codeNotFound":"No match","codeLine":"Line","codeCopied":"Copied","codeCopyFailed":"Clipboard unavailable; select and copy the source manually","dialogFailed":"Operation failed. Review the application and try again.","managementNativeVersion":"Available in Supervisor","managementCheckedAt":"Last checked","managementUnchecked":"Not checked","managementChecking":"Checking versions…","managementRestarting":"Requesting restart…","managementRestartRequested":"Restart requested; reopen the app after it returns","managementRestartUnconfirmed":"Restart not confirmed; verify the app before retrying","managementAvailable":"Update available","managementWaiting":"Published on GitHub; awaiting Supervisor","managementCurrent":"Up to date","managementNativeCurrent":"No native update available; GitHub version unknown","managementNativeUnknown":"New release published; native availability unknown","managementCheckFailed":"Version check failed","managementInconsistent":"Supervisor version state is inconsistent","managementSupervisorFailed":"Supervisor check failed","managementReleaseFailed":"GitHub release check failed","managementNativeHint":"Installation is confirmed in Home Assistant.","managementInstallInHA":"Update in HA","managementOpenInHA":"Open app in Home Assistant","managementRestartConfirm":"Restart this application? Unsaved changes may be lost. Home Assistant Core will not restart.","managementUtcFallback":"UTC (fallback)","haReady":"Ready","haNotReady":"Not ready","haConnected":"Connected","haDisconnected":"Disconnected","haConnecting":"Connecting","haWebSocket":"HA WebSocket","haCache":"HA Cache","haSubscriptions":"HA Event Subscriptions","haConnectedSince":"Connected since","haLastResponse":"Last response","haReconnects":"Reconnects","haRetryInterval":"Retry interval","haNextRetry":"Next retry","haLastError":"Last error","haReconnect":"Reconnect","haStates":"States","haConfiguration":"Configuration","haEntities":"Entities","haDevices":"Devices","haAreas":"Areas","haStale":"Stale","haLoading":"Loading","haActive":"Active","haInactive":"Inactive","haFieldDisconnected":"Home Assistant disconnected.","haFieldCacheUnavailable":"Home Assistant cache unavailable.","haFieldLastKnown":"Last known value.","haFieldNoData":"No data available.","haFieldReady":"Home Assistant data available","haLastLoaded":"Last loaded","haLoadDuration":"Load duration","haCount":"Count","haSeconds":"sec","haStateStream":"subscribe_entities (state stream)","haResource":"Resource","haMilliseconds":"ms","runtime":"Runtime","runtimeCPU":"CPU","runtimeMemory":"Memory","runtimeAverage":"Avg","runtimePeak":"Peak","runtimeLastHour":"Last 60 min","runtimeCollecting":"Collecting…","runtimeUnavailable":"Unavailable","runtimeCpuHint":"CPU usage; 100% equals one logical CPU. Multi-core use may exceed 100%."},"ru":{"settings":"Настройки","refresh":"Обновить данные","available":"Доступна","statuses":"Состояние сервисов","ok":"OK","error":"Ошибка","warning":"Внимание","unknown":"Неизвестно","disabled":"Отключено","app":"Приложение","interface":"Интерфейс","config":"Конфигурация","diagnostics":"Диагностика","version":"Установленная версия","latest":"Доступная версия","timezone":"Часовой пояс HA","check":"Проверить версию","update":"Установить обновление","restart":"Перезапустить","language":"Язык","theme":"Тема","toast":"Уведомления","import":"Импорт JSON","export":"Экспорт JSON","telemetry":"Telemetry","debug":"DEBUG","name":"Русский","nav":"Разделы приложения","home":"Главная","overview":"Обзор","status":"Статус","log":"LOG","ha":"Home Assistant","mqtt":"MQTT","sync":"DH Sync","overall":"Общее состояние","noServices":"Нет данных о сервисах","system":"Системная","light":"Светлая","dark":"Тёмная","pickerTitle":"Выбор сущностей","pickerClose":"Закрыть","pickerSearch":"Имя, entity_id или устройство","pickerArea":"Помещение","pickerDomain":"Домен","pickerIntegration":"Интеграция","pickerAvailability":"Доступность","pickerAllAreas":"Все помещения","pickerNoArea":"Без помещения","pickerAllDomains":"Все домены","pickerAllIntegrations":"Все интеграции","pickerNoIntegration":"Без интеграции","pickerAllStates":"Все состояния","pickerAvailable":"Доступные","pickerUnavailable":"Недоступно","pickerMissing":"Не найдено","pickerOutside":"Вне фильтра","pickerUsed":"Назначено","pickerFound":"Найдено","pickerNarrow":"Уточните фильтры","pickerEmpty":"Нет подходящих сущностей","pickerSelected":"Выбрано","pickerCancel":"Отмена","pickerApply":"Применить выбор","pickerDeviceTitle":"Выбор устройств","pickerAreaTitle":"Выбор помещений","pickerDeviceSearch":"Имя, ID устройства, производитель или модель","pickerAreaSearch":"Название или ID помещения","pickerDeviceEmpty":"Нет подходящих устройств","pickerAreaEmpty":"Нет подходящих помещений","pickerShowOther":"Показать другие сущности","pickerInvalidSelection":"Недопустимый выбор","treeLabel":"Дерево","treeExpand":"Раскрыть","treeExpandAll":"Развернуть всё","treeCollapseAll":"Свернуть всё","treeCollapse":"Свернуть","treeActions":"Действия","confirm":"Подтвердить","treeTableLabel":"Древовидная таблица","tableLabel":"Таблица","treeObject":"Объект","resizeColumn":"Ширина колонки","resizeExplorer":"Ширина проводника","toolbar":"Панель инструментов","actions":"Действия","breadcrumbs":"Путь к объекту","codeSearch":"Поиск по файлу","codePrevious":"Предыдущее совпадение","codeNext":"Следующее совпадение","codeCopy":"Копировать","codeDownload":"Скачать","codeOpenSource":"GitHub","codeSource":"Исходный файл","codeNotFound":"Нет совпадений","codeLine":"Строка","codeCopied":"Скопировано","codeCopyFailed":"Буфер обмена недоступен; выделите и скопируйте текст вручную","dialogFailed":"Операция не выполнена. Проверьте приложение и повторите.","managementNativeVersion":"Доступна в Supervisor","managementCheckedAt":"Последняя проверка","managementUnchecked":"Не проверено","managementChecking":"Проверка версий…","managementRestarting":"Запрос перезапуска…","managementRestartRequested":"Перезапуск запрошен; откройте приложение после запуска","managementRestartUnconfirmed":"Перезапуск не подтверждён; проверьте приложение перед повтором","managementAvailable":"Доступно обновление","managementWaiting":"Опубликовано на GitHub; ожидается Supervisor","managementCurrent":"Актуальная версия","managementNativeCurrent":"В Supervisor обновлений нет; версия GitHub неизвестна","managementNativeUnknown":"Новый релиз опубликован; доступность установки неизвестна","managementCheckFailed":"Ошибка проверки версии","managementInconsistent":"Версии Supervisor не согласованы","managementSupervisorFailed":"Ошибка проверки Supervisor","managementReleaseFailed":"Ошибка проверки GitHub","managementNativeHint":"Установка подтверждается в Home Assistant.","managementInstallInHA":"Обновить в HA","managementOpenInHA":"Открыть приложение в Home Assistant","managementRestartConfirm":"Перезапустить это приложение? Несохранённые изменения могут быть потеряны. Home Assistant Core не перезапускается.","managementUtcFallback":"UTC (временно)","haReady":"Готово","haNotReady":"Не готово","haConnected":"Подключён","haDisconnected":"Отключён","haConnecting":"Подключение","haWebSocket":"HA WebSocket","haCache":"Кеш HA","haSubscriptions":"Подписки на события HA","haConnectedSince":"Подключён с","haLastResponse":"Последний ответ","haReconnects":"Переподключения","haRetryInterval":"Период повтора","haNextRetry":"Следующая попытка","haLastError":"Последняя ошибка","haReconnect":"Подключить","haStates":"Состояния","haConfiguration":"Конфигурация","haEntities":"Сущности","haDevices":"Устройства","haAreas":"Помещения","haStale":"Устарел","haLoading":"Загрузка","haActive":"Активно","haInactive":"Неактивно","haFieldDisconnected":"Home Assistant отключён.","haFieldCacheUnavailable":"Кеш Home Assistant недоступен.","haFieldLastKnown":"Последнее известное значение.","haFieldNoData":"Нет данных.","haFieldReady":"Данные Home Assistant доступны","haLastLoaded":"Последняя загрузка","haLoadDuration":"Время загрузки","haCount":"Количество","haSeconds":"сек","haStateStream":"subscribe_entities (поток состояний)","haResource":"Ресурс","haMilliseconds":"мс","runtime":"Ресурсы","runtimeCPU":"CPU","runtimeMemory":"Память","runtimeAverage":"Среднее","runtimePeak":"Пик","runtimeLastHour":"Последние 60 мин","runtimeCollecting":"Сбор данных…","runtimeUnavailable":"Недоступно","runtimeCpuHint":"Загрузка CPU; 100% равно одному логическому ядру. На нескольких ядрах значение может превышать 100%."}};
  // END GENERATED LOCALES
  const states = new Set(["ok","error","warning","unknown","disabled"]);
  const services = {ha:"HA",mqtt:"MQTT",sync:"DH Sync",telemetry:"Telemetry"};
  const serviceOrder = Object.keys(services);
  const sectionOrder = ["app","interface","config","diagnostics"];
  const validId = id => typeof id === "string" && /^[a-z][a-z0-9_-]*$/.test(id);
  const dictionary = lang => Object.hasOwn(words,lang)?words[lang]:words.en;
  function createLocale({product, haLanguage, languages, translations={}, storage, root=document.documentElement}={}) {
    if (typeof product!=="string" || !product.trim()) throw new TypeError("Locale product is required");
    const catalogs={...words,...translations};
    const supported=(languages ?? Object.keys(catalogs)).filter((id,i,a)=>a.indexOf(id)===i && Object.hasOwn(catalogs,id) && typeof catalogs[id]?.name==="string");
    if (!supported.includes("en")) throw new TypeError("English locale is required");
    const key="dh-lib-ui-language:"+product;
    let saved;
    try { storage=storage ?? globalThis.localStorage; saved=storage?.getItem(key); } catch {}
    const resolve=value=>{const id=String(value??"").toLowerCase();return supported.includes(id)?id:supported.includes(id.split("-")[0])?id.split("-")[0]:null};
    let current=resolve(saved)||resolve(haLanguage)||"en";
    const listeners=new Set();
    function apply(){root.setAttribute("lang",current)}
    apply();
    return Object.freeze({
      get language(){return current},
      get languages(){return supported.map(id=>({id,label:catalogs[id].name}))},
      t(id){return (Object.hasOwn(catalogs[current],id)?catalogs[current][id]:undefined) ?? (Object.hasOwn(words.en,id)?words.en[id]:id)},
      setLanguage(id){
        if(!supported.includes(id))throw new TypeError("Unsupported language");
        if(id===current)return;
        current=id;apply();
        try{storage?.setItem(key,id)}catch{}
        for(const callback of [...listeners]){try{callback(id)}catch(error){globalThis.console?.error("DH Lib UI locale callback",error)}}
      },
      subscribe(callback){listeners.add(callback);return ()=>listeners.delete(callback)}
    });
  }
  const translator=(locale,language)=>locale ? key=>locale.t(key) : key=>dictionary(language)[key]??key;
  const itemLabel=(item,t)=>typeof item.label==="function"?item.label():item.label ?? t(item.labelKey??item.id);
  const statusState=value=>typeof value==="string"?value:value?.state;
  const overall=values=>{
    const list=Object.values(values).map(statusState);
    return ["error","warning","unknown","ok","disabled"].find(state=>list.includes(state))??"unknown";
  };
  function relativeHref(value) {
    // Restrict to same Ingress directory, including encoded traversal and controls.
    if (typeof value !== "string" || !value || value !== value.trim() ||
        /[\\\u0000-\u0020\u007f]/.test(value) || /^[a-z][a-z0-9+.-]*:/i.test(value) ||
        value.startsWith("/") || value.startsWith("?") || value.startsWith("#")) {
      throw new TypeError("DH Lib UI requires a local relative URL");
    }
    const path = value.split(/[?#]/, 1)[0];
    let decoded;
    try { decoded = decodeURIComponent(path); } catch { throw new TypeError("Invalid URL encoding"); }
    if (decoded.includes("%") || /[\\\u0000-\u0020\u007f]/.test(decoded) ||
        decoded.startsWith("/") || /^[a-z][a-z0-9+.-]*:/i.test(decoded) ||
        decoded.split("/").includes("..")) throw new TypeError("Unsafe relative URL");
    return value;
  }
  function setTheme(theme, root = document.documentElement) {
    if (!themes.has(theme)) throw new TypeError("Invalid DH Lib UI theme");
    root.setAttribute("data-dh-lib-ui-theme", theme);
  }
  function createTheme({product, haTheme, storage, root=document.documentElement}={}) {
    if(typeof product!=="string" || !product.trim())throw new TypeError("Theme product is required");
    const key="dh-lib-ui-theme:"+product;
    let saved;
    try{storage=storage??globalThis.localStorage;saved=storage?.getItem(key)}catch{}
    let mode=themes.has(saved)?saved:"auto";
    let ha=haTheme==="light"||haTheme==="dark"?haTheme:null;
    const listeners=new Set();
    const effective=()=>mode==="auto"?(ha??"auto"):mode;
    function apply(){setTheme(effective(),root)}
    function notify(){for(const cb of [...listeners]){try{cb(mode,effective())}catch(error){globalThis.console?.error("DH Lib UI theme callback",error)}}}
    apply();
    return Object.freeze({
      get mode(){return mode},
      get effective(){return effective()},
      setMode(value){
        if(!themes.has(value))throw new TypeError("Invalid DH Lib UI theme");
        if(value===mode)return;
        mode=value;apply();
        try{storage?.setItem(key,mode)}catch{}
        notify();
      },
      setHATheme(value){
        if(value!=null&&value!=="light"&&value!=="dark")throw new TypeError("Invalid HA theme");
        if(ha===value)return;
        ha=value;apply();notify();
      },
      subscribe(callback){listeners.add(callback);return ()=>listeners.delete(callback)}
    });
  }
  function mount({target, title, version, availableVersion, iconHref, items, active, language = "en", locale, theme, onNavigate, statuses = {}, statusTarget, onRefresh, layout, haStatus, onHAReconnect, haTimeZone, statusSummary, runtimeMetrics}) {
    if(runtimeMetrics!=null&&(typeof runtimeMetrics!=="object"||Array.isArray(runtimeMetrics)))throw new TypeError("Invalid runtime metrics");
    if (!target || typeof target.replaceChildren !== "function" || !Array.isArray(items) ||
        typeof title !== "string" || !title.trim()) throw new TypeError("Invalid shell options");
    const doc = target.ownerDocument;
    const t = translator(locale,language);
    if (onRefresh !== undefined && typeof onRefresh !== "function") throw new TypeError("Invalid refresh callback");
    if (onHAReconnect !== undefined && typeof onHAReconnect !== "function") throw new TypeError("Invalid HA reconnect callback");
    function validateStatuses(values) {
      if (!values || typeof values !== "object" || Array.isArray(values)) throw new TypeError("Invalid statuses");
      for (const [id,state] of Object.entries(values)) {
        if (!serviceOrder.includes(id) || !states.has(statusState(state))) throw new TypeError("Invalid service status: "+id);
        if(typeof state==="object" && state.details!==undefined && (!Array.isArray(state.details)||state.details.some(d=>!d||typeof d.label!=="string"||typeof d.value!=="string")))throw new TypeError("Invalid service details");
      }
    }
    validateStatuses(statuses);
    const create = (tag, cls, value) => {
      const node = doc.createElement(tag);
      if (cls) node.className = cls;
      if (value !== undefined) node.textContent = String(value);
      return node;
    };
    if(statusTarget && typeof onNavigate!=="function")throw new TypeError("Status page needs onNavigate");
    if(statusTarget && (statusTarget===target || statusTarget.ownerDocument!==doc || typeof statusTarget.replaceChildren!=="function"))throw new TypeError("Invalid status target");
    items=[...items];
    if(!items.some(item=>item?.id==="status"))items.push({id:"status",labelKey:"status"});
    const ids = new Set();
    for (const item of items) {
      if (!item || typeof item.id !== "string" || !item.id || ids.has(item.id) ||
          typeof itemLabel(item,t) !== "string" || !itemLabel(item,t).trim()) throw new TypeError("Invalid menu item");
      ids.add(item.id);
      if (item.href !== undefined) relativeHref(item.href);
      else if (item.id!=="status" && typeof onNavigate !== "function") throw new TypeError("Internal navigation needs onNavigate");
    }
    if (active != null && !ids.has(active)) throw new TypeError("Unknown active menu item");
    if (iconHref !== undefined) relativeHref(iconHref);
    const header = create("header", "dh-lib-ui-header");
    if(layout==="workbench")header.setAttribute("data-layout","workbench");
    const heading = create("div", "dh-lib-ui-heading");
    if (iconHref !== undefined) {
      const icon = create("img", "dh-lib-ui-icon");
      icon.src = iconHref;
      icon.alt = "";
      heading.append(icon);
    }
    const identity=create("div","dh-lib-ui-identity");
    identity.append(create("h1","dh-lib-ui-title",title));
    heading.append(identity);
    const versionNode = create("span","dh-lib-ui-version",version == null ? "" : "v" + version);
    identity.append(versionNode);
    const updateNode = create("span","dh-lib-ui-available");
    identity.append(updateNode);
    let installed, availableValue;
    function setVersion(value, available) {
      installed=value;availableValue=available;
      versionNode.textContent = value == null ? "" : "v" + value;
      updateNode.textContent = available != null && available !== value ? t("available") + " v" + available : "";
      updateNode.hidden = !updateNode.textContent;
    }
    setVersion(version, availableVersion);
    let themeSelect,themeIcon;
    const themeOptions=[["light","light","☀"],["dark","dark","☾"],["auto","system","▣"]];
    if(theme){
      const picker=create("span","dh-lib-ui-theme-picker");
      themeIcon=create("span","dh-lib-ui-theme-icon");
      themeIcon.setAttribute("aria-hidden","true");
      themeSelect=create("select","dh-lib-ui-theme-select");
      for(const [id,key] of themeOptions){
        const option=create("option","",t(key));option.value=id;themeSelect.append(option);
      }
      themeSelect.addEventListener("change",()=>theme.setMode(themeSelect.value));
      picker.append(themeIcon,themeSelect);heading.append(picker);
    }
    let languageSelect,languageCode;
    if(locale){
      const picker=create("span","dh-lib-ui-language-picker");
      languageCode=create("span","dh-lib-ui-language-code");
      languageCode.setAttribute("aria-hidden","true");
      languageSelect=create("select","dh-lib-ui-language");
      for(const entry of locale.languages){
        const option=create("option","",entry.label);option.value=entry.id;languageSelect.append(option);
      }
      languageSelect.value=locale.language;
      languageSelect.addEventListener("change",()=>locale.setLanguage(languageSelect.value));
      picker.append(languageCode,languageSelect);heading.append(picker);
    }
    const nav = create("nav","dh-lib-ui-nav");
    nav.setAttribute("aria-label", t("nav"));
    const entries = new Map();
    const ordered = [...items.filter(item=>!["log","status"].includes(item.id)),...items.filter(item=>item.id==="status"),...items.filter(item=>item.id==="log")];
    for (const item of ordered) {
      const link = item.href !== undefined;
      const node = create(link ? "a" : "button","dh-lib-ui-nav-item");
      node.append(create("span","dh-lib-ui-nav-label",itemLabel(item,t)));
      if (item.id === "log") node.className += " dh-lib-ui-nav-log";
      if (link) node.setAttribute("href",item.href);
      else {
        node.type = "button";
        node.addEventListener("click", () => {
          if(item.id==="status" && !statusTarget){panel.hidden=!panel.hidden;node.setAttribute("aria-expanded",String(!panel.hidden));return}
          onNavigate?.(item.id);
        });
      }
      nav.append(node);
      entries.set(item.id,node);
    }
    if(layout==="workbench"){heading.insertBefore(nav,themeSelect?.parentElement??languageSelect?.parentElement??null);header.append(heading)}else header.append(heading,nav);
    const statusEntry=entries.get("status");
    const dot=create("span","dh-lib-ui-status-dot");
    statusEntry.append(dot);
    const panel=create("section","dh-lib-ui-status-panel");
    const statusList=create("div","dh-lib-ui-settings");
    const empty=create("p","dh-lib-ui-status-empty");
    const summary=create("div","dh-lib-ui-status-summary");
    panel.append(statusList,empty,summary);
    summary.hidden=true;
    if(!statusTarget){panel.hidden=true;statusEntry.setAttribute("aria-expanded","false");header.append(panel)}
    const statusNodes=new Map();
    for(const id of serviceOrder){
      const node=create("section","dh-lib-ui-panel dh-lib-ui-status-card");
      const line=create("div","dh-lib-ui-status-heading");
      const name=create("h2","dh-lib-ui-settings-title");
      const state=create("span","dh-lib-ui-service-state");
      line.append(name,state);
      const details=create("div","dh-lib-ui-status-details");
      node.append(line,details);statusList.append(node);statusNodes.set(id,{node,name,state,details});
    }
    const runtimePanel=create("section","dh-lib-ui-runtime");
    runtimePanel.hidden=runtimeMetrics==null;
    const runtimeHeading=create("div","dh-lib-ui-runtime-heading");
    runtimeHeading.append(create("strong","",t("runtime")));
    const runtimeWindow=create("span","dh-lib-ui-runtime-window",t("runtimeLastHour"));
    const runtimeBody=create("div","dh-lib-ui-runtime-body");
    function makeRuntimeMetric(id,label){
      const root=create("div","dh-lib-ui-runtime-metric dh-lib-ui-runtime-"+id);
      const meta=create("div","dh-lib-ui-runtime-meta");
      const name=create("span","dh-lib-ui-runtime-name",t(label));
      const current=create("strong","dh-lib-ui-runtime-current","—");
      const stats=create("span","dh-lib-ui-runtime-stats",t("runtimeCollecting"));
      meta.append(name,current,stats);
      const svg=doc.createElementNS("http://www.w3.org/2000/svg","svg");
      svg.setAttribute("viewBox","0 0 240 32");svg.setAttribute("preserveAspectRatio","none");svg.setAttribute("role","img");
      const area=doc.createElementNS("http://www.w3.org/2000/svg","path");area.setAttribute("class","dh-lib-ui-runtime-area");
      const line=doc.createElementNS("http://www.w3.org/2000/svg","path");line.setAttribute("class","dh-lib-ui-runtime-line");
      const point=doc.createElementNS("http://www.w3.org/2000/svg","circle");point.setAttribute("class","dh-lib-ui-runtime-point");point.setAttribute("r","2.5");point.hidden=true;
      svg.append(area,line,point);root.append(meta,svg);
      return {root,name,current,stats,svg,area,line,point};
    }
    const runtimeCpu=makeRuntimeMetric("cpu","runtimeCPU"),runtimeMemory=makeRuntimeMetric("memory","runtimeMemory");
    runtimeBody.append(runtimeCpu.root,runtimeMemory.root);
    runtimePanel.append(runtimeHeading,runtimeBody,runtimeWindow);
    statusList.insertBefore(runtimePanel,statusNodes.get("mqtt").node);
    let runtimeSnapshot=runtimeMetrics;
    function formatRuntime(value){
      if(typeof value!=="number"||!Number.isFinite(value)||value<0)return "—";
      return String(Number(value.toFixed(1)));
    }
    function drawRuntime(metric,node,now,windowSeconds){
      const points=(Array.isArray(metric?.history)?metric.history:[]).filter(p=>
        p&&typeof p.timestamp==="number"&&Number.isFinite(p.timestamp)&&
        typeof p.value==="number"&&Number.isFinite(p.value)&&p.value>=0&&
        p.timestamp>=now-windowSeconds
      ).slice(-360);
      const {area,line,point,svg}=node;
      if(!points.length){area.setAttribute("d","");line.setAttribute("d","");point.hidden=true;return}
      const values=points.map(p=>p.value),min=Math.min(...values),max=Math.max(...values),range=max-min;
      const start=now-windowSeconds;
      const coords=points.map(p=>({
        x:Math.max(0,Math.min(240,(p.timestamp-start)/windowSeconds*240)),
        y:range===0?16:27-(p.value-min)/range*22
      }));
      const path=coords.map((p,i)=>(i?"L":"M")+p.x.toFixed(2)+" "+p.y.toFixed(2)).join(" ");
      line.setAttribute("d",path);
      area.setAttribute("d",path+" L"+coords[coords.length-1].x.toFixed(2)+" 30 L"+coords[0].x.toFixed(2)+" 30 Z");
      point.setAttribute("cx",coords[coords.length-1].x.toFixed(2));point.setAttribute("cy",coords[coords.length-1].y.toFixed(2));point.hidden=false;
    }
    function renderRuntimeMetrics(){
      const value=runtimeSnapshot;
      runtimePanel.hidden=value==null;
      runtimeWindow.textContent=t("runtimeLastHour");
      runtimeHeading.firstChild.textContent=t("runtime");
      const now=typeof value?.timestamp==="number"&&Number.isFinite(value.timestamp)?value.timestamp:Date.now()/1000;
      const windowSeconds=typeof value?.window_seconds==="number"&&value.window_seconds>0?value.window_seconds:3600;
      for(const [id,node] of [["cpu",runtimeCpu],["memory",runtimeMemory]]){
        const metric=value?.[id],isCpu=id==="cpu";
        const current=metric?.[isCpu?"current_percent":"current_bytes"];
        const average=metric?.[isCpu?"average_percent":"average_bytes"];
        const peak=metric?.[isCpu?"peak_percent":"peak_bytes"];
        const available=metric?.available===true&&typeof current==="number"&&Number.isFinite(current)&&current>=0;
        const format=n=>isCpu?formatRuntime(n)+"%":formatRuntime(n/1_000_000)+" MB";
        node.name.textContent=t(isCpu?"runtimeCPU":"runtimeMemory");
        node.svg.setAttribute("aria-label",t(isCpu?"runtimeCpuHint":"runtimeMemory"));
        node.svg.setAttribute("title",t(isCpu?"runtimeCpuHint":"runtimeMemory"));
        node.current.textContent=available?format(current):"—";
        node.stats.textContent=available&&typeof average==="number"&&typeof peak==="number"
          ?t("runtimeAverage")+" "+format(average)+" · "+t("runtimePeak")+" "+format(peak)
          :metric?.collecting===true?t("runtimeCollecting"):t("runtimeUnavailable");
        drawRuntime(metric,node,now,windowSeconds);
      }
    }
    renderRuntimeMetrics();
    const refresh=onRefresh && create("button","dh-lib-ui-nav-item dh-lib-ui-refresh","⟳");
    if(refresh){refresh.type="button";refresh.addEventListener("click",onRefresh);nav.append(refresh)}
    let summarySnapshot=statusSummary, snapshot={}, haSnapshot=haStatus, reconnectBusy=false, reconnectFailed=false, haZone=haTimeZone;
    const reconnect=create("button","dh-lib-ui-button");
    reconnect.type="button";
    const haTop=create("div","dh-lib-ui-ha-top"),haSocket=create("div","dh-lib-ui-ha-socket"),haConnection=create("div"),haActions=create("div","dh-lib-ui-actions"),haResources=create("div"),haEvents=create("div");
    haSocket.append(haConnection,haActions);
    haTop.append(haSocket,haEvents);
    const haActionError=create("p","dh-lib-ui-field-error");
    haActionError.setAttribute("role","alert");
    haSocket.append(haActionError);
    if(onHAReconnect)haActions.append(reconnect);
    reconnect.addEventListener("click",async()=>{
      if(reconnect.disabled || reconnectBusy || !onHAReconnect)return;
      reconnectBusy=true;reconnectFailed=false;reconnect.disabled=true;
      try{await onHAReconnect()}catch{reconnectFailed=true}
      finally{reconnectBusy=false;setStatuses(snapshot)}
    });
    function haDetails(details,ha){
      // Keep the action mounted across heartbeat/timestamp updates.
      if(haTop.parentNode!==details || haResources.parentNode!==details)
        details.replaceChildren(haTop,runtimePanel,haResources);
      else if(runtimePanel.parentNode!==details)
        details.insertBefore(runtimePanel,haResources);
      haConnection.replaceChildren();haResources.replaceChildren();haEvents.replaceChildren();
      let content=haConnection;
      const row=(label,value,tone)=>{
        const r=create("div","dh-lib-ui-settings-row"),v=create("span","dh-lib-ui-settings-value",value??"—");
        if(tone){v.setAttribute("data-tone",tone);v.className+=" dh-lib-ui-ha-state"}
        r.append(create("span","dh-lib-ui-settings-label",label),v);content.append(r);
      };
      const group=(label,ready,status)=>{const h=create("h3","dh-lib-ui-ha-group");h.append(create("span","",label));
        if(ready!==undefined){const v=create("span","dh-lib-ui-ha-state",status??t(ready?"haReady":"haNotReady"));v.setAttribute("data-tone",ready?"success":"error");h.append(v)}content.append(h)};
      const date=value=>{if(typeof value!=="number"||!Number.isFinite(value))return "—";
        const d=new Date(value*1000);
        if(!Number.isFinite(d.getTime()))return "—";
        let zone=haZone,parts;
        const format=z=>Object.fromEntries(new Intl.DateTimeFormat("en-GB",{timeZone:z,day:"2-digit",month:"2-digit",year:"2-digit",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"}).formatToParts(d).map(p=>[p.type,p.value]));
        try{parts=format(zone||"UTC")}catch{zone=null;parts=format("UTC")}
        return parts.day+"/"+parts.month+"/"+parts.year+" "+parts.hour+":"+parts.minute+":"+parts.second+(zone?"":" · "+t("managementUtcFallback"))};
      const seconds=value=>typeof value==="number"&&Number.isFinite(value)?Number(value.toFixed(2))+" "+t("haSeconds"):"—";
      const phase=ha?.phase;
      group(t("haWebSocket"),ha?.connected===true,ha?.connected===true?t("haConnected"):phase==="CONNECTING"?t("haConnecting"):t("haDisconnected"));
      row(t("haConnectedSince"),date(ha?.connected_since));row(t("haLastResponse"),date(ha?.last_response));
      row(t("haReconnects"),ha?.reconnect_count);row(t("haRetryInterval"),seconds(ha?.retry_interval));
      if(ha?.retry_at!=null)row(t("haNextRetry"),date(ha.retry_at));
      if(ha?.last_error)row(t("haLastError"),ha.last_error,ha?.ha_ready===true?undefined:"error");
      haActions.hidden=!onHAReconnect;
      if(onHAReconnect){reconnect.textContent=t("haReconnect");reconnect.disabled=reconnectBusy||ha?.retry_in==null}
      haActionError.hidden=!reconnectFailed;haActionError.textContent=reconnectFailed?t("dialogFailed"):"";
      content=haResources;
      group(t("haCache"),ha?.cache_ready===true);
      const names={states:"haStates",config:"haConfiguration",entities:"haEntities",devices:"haDevices",areas:"haAreas"};
      const resources={states:ha?.state_cache,...ha?.resources};
      const scroll=create("div","dh-lib-ui-ha-table-scroll"),table=create("table","dh-lib-ui-ha-table"),thead=create("thead"),tbody=create("tbody"),head=create("tr");
      for(const key of ["haResource","haCount","haLastLoaded","haLoadDuration","status"]){const th=create("th","",t(key));th.setAttribute("scope","col");head.append(th)}
      thead.append(head);table.append(thead,tbody);scroll.append(table);haResources.append(scroll);
      for(const [key,res] of Object.entries(resources)){
        if(!res)continue;
        const value=res.fresh===true?t("haReady"):res.error||(!ha?.connected&&res.available?t("haStale"):t("haLoading"));
        const tr=create("tr"),name=create("th","",t(names[key]??key));name.setAttribute("scope","row");tr.append(name);
        for(const cell of [res.count??"—",date(res.last_loaded),typeof res.load_duration==="number"&&Number.isFinite(res.load_duration)?Math.round(res.load_duration*1000)+" "+t("haMilliseconds"):"—"]){tr.append(create("td","",cell))}
        const state=create("td","dh-lib-ui-ha-state",value);state.setAttribute("data-tone",res.fresh===true?"success":"error");tr.append(state);tbody.append(tr);
      }
      content=haEvents;
      const systemOrder=["core_config_updated","area_registry_updated","device_registry_updated","entity_registry_updated"];
      const rank=key=>systemOrder.includes(key)?systemOrder.indexOf(key):systemOrder.length;
      const events=[[t("haStateStream"),ha?.state_subscription],...Object.entries(ha?.events??{}).sort(([a],[b])=>rank(a)-rank(b)||(a<b?-1:a>b?1:0))].filter(([,entry])=>entry);
      const activeCount=events.filter(([,entry])=>entry.state==="active").length;
      const subscriptionsReady=ha?.subscriptions_ready===true;
      group(t("haSubscriptions"),subscriptionsReady,events.length?activeCount+"/"+events.length+" "+t("haActive"):t(subscriptionsReady?"haReady":"haNotReady"));
      for(const [key,entry] of events){
        if(!entry)continue;
        const active=entry.state==="active";
        row(key,active?t("haActive"):entry.error||t("haInactive"),active?"success":"error");
      }
    }
    function setStatuses(values){
      validateStatuses(values);snapshot={...values};
      summary.hidden=summarySnapshot==null;
      summary.replaceChildren();
      if(summarySnapshot!=null){
        const cells=[[t("version"),summarySnapshot.installed_version??"—"],[t("timezone"),summarySnapshot.timezone??t("managementUtcFallback")]];
        if(values.telemetry!==undefined)cells.push([t("telemetry"),t(statusState(values.telemetry))]);
        for(const [label,value] of cells){const item=create("div","dh-lib-ui-status-summary-item");item.append(create("span","dh-lib-ui-settings-label",label),create("strong","",value));summary.append(item)}
      }
      if(haSnapshot!==undefined)values={...values,ha:{state:haSnapshot==null?"unknown":haSnapshot.ha_ready===true?"ok":"error"}};
      for(const id of serviceOrder){
        const {node,name,state,details}=statusNodes.get(id),value=values[id],kind=statusState(value);
        node.hidden=value===undefined||(id==="telemetry"&&summarySnapshot!=null&&!(value?.details?.length));name.textContent=t(id);
        node.setAttribute("data-dh-lib-ui-service",id);
        node.setAttribute("data-dh-lib-ui-compact-ha",String(id==="ha"&&haSnapshot!=null));
        if(value===undefined)continue;
        node.setAttribute("data-dh-lib-ui-state",kind);state.textContent=t(kind);
        if(id==="ha"&&haSnapshot!==undefined&&haSnapshot!==null){
          state.textContent=t(haSnapshot.ha_ready===true?"haReady":"haNotReady");
          haDetails(details,haSnapshot);
        }else details.replaceChildren(...(value.details??[]).map(detail=>{
          const row=create("div","dh-lib-ui-settings-row");
          row.append(create("span","dh-lib-ui-settings-label",detail.label),create("span","dh-lib-ui-settings-value",detail.value));return row;
        }));
        if(id==="ha"&&runtimeSnapshot!=null&&runtimePanel.parentNode!==details)
          details.insertBefore(runtimePanel,details.firstChild);
      }
      const kind=overall(values);
      dot.setAttribute("data-dh-lib-ui-state",kind);
      statusEntry.setAttribute("aria-label",t("status")+" · "+t(kind));statusEntry.title=t("overall")+": "+t(kind);
      const hasContent=summarySnapshot!=null||Object.keys(values).length!==0||runtimeSnapshot!=null;
      statusEntry.hidden=!statusTarget&&!hasContent;
      empty.hidden=hasContent;empty.textContent=t("noServices");
      if(statusEntry.hidden&&!statusTarget){panel.hidden=true;statusEntry.setAttribute("aria-expanded","false")}
    }
    function updateLogLinks(){
      for(const item of items){
        const node=entries.get(item.id);
        if((locale||theme) && item.id==="log" && item.href!==undefined){
          const [before,hash]=item.href.split("#",2), separator=before.indexOf("?");
          const path=separator<0?before:before.slice(0,separator);
          const params=new URLSearchParams(separator<0?"":before.slice(separator+1));
          if(locale)params.set("lang",locale.language);
          if(theme)params.set("theme",theme.effective);
          if(locale&&theme)params.set("ui","1");
          node.setAttribute("href",path+"?"+params.toString()+(hash===undefined?"":"#"+hash));
        }
      }
    }
    function localizeTheme(){
      if(themeSelect){
        const current=themeOptions.find(option=>option[0]===theme.mode);
        themeIcon.textContent=current[2];themeIcon.setAttribute("data-dh-lib-ui-mode",theme.mode);
        themeSelect.value=theme.mode;
        themeSelect.setAttribute("aria-label",t("theme")+": "+t(current[1]));
        themeSelect.title=t("theme")+": "+t(current[1]);
        for(let i=0;i<themeOptions.length;i++)themeSelect.children[i].textContent=t(themeOptions[i][1]);
      }
      updateLogLinks();
    }
    function localize(){
      nav.setAttribute("aria-label",t("nav"));
      for(const item of items)entries.get(item.id).children[0].textContent=itemLabel(item,t);
      localizeTheme();
      if(languageSelect){
        languageSelect.value=locale.language;
        const entry=locale.languages.find(item=>item.id===locale.language);
        const code=locale.language.split("-")[0].toUpperCase();
        languageCode.textContent=code;
        languageSelect.setAttribute("aria-label",t("language"));
        languageSelect.title=entry?.label ?? t("language");
      }
      if(refresh){refresh.setAttribute("aria-label",t("refresh"));refresh.title=t("refresh")}
      setVersion(installed,availableValue);setStatuses(snapshot);renderRuntimeMetrics();
    }
    setStatuses(statuses);localize();
    if(statusTarget)statusTarget.replaceChildren(panel);
    const unsubscribe=locale?.subscribe(localize);
    const unsubscribeTheme=theme?.subscribe(localizeTheme);
    const setActive = id => {
      if (id != null && !entries.has(id)) throw new TypeError("Unknown active menu item");
      if(!statusTarget){panel.hidden=true;statusEntry.setAttribute("aria-expanded","false")}
      for (const [key,node] of entries) {
        if (key === id) node.setAttribute("aria-current","page");
        else node.removeAttribute("aria-current");
      }
    };
    setActive(active);
    target.replaceChildren(header);
    return Object.freeze({
      setActive,
      setVersion, setStatuses,
      setStatusSummary(value) {summarySnapshot=value;setStatuses(snapshot)},
      setRuntimeMetrics(value) {
        if(value!=null&&(typeof value!=="object"||Array.isArray(value)))throw new TypeError("Invalid runtime metrics");
        runtimeSnapshot=value;renderRuntimeMetrics();
        const haDetailsNode=statusNodes.get("ha").details;
        if(haTop.parentNode===haDetailsNode&&haResources.parentNode===haDetailsNode)haDetailsNode.insertBefore(runtimePanel,haResources);
        else if(haSnapshot!==undefined)haDetailsNode.insertBefore(runtimePanel,haDetailsNode.firstChild);
        else statusList.insertBefore(runtimePanel,statusNodes.get("mqtt").node);
        const hasContent=summarySnapshot!=null||Object.keys(snapshot).length!==0||runtimeSnapshot!=null;
        statusEntry.hidden=!statusTarget&&!hasContent;empty.hidden=hasContent;
        if(statusEntry.hidden&&!statusTarget){panel.hidden=true;statusEntry.setAttribute("aria-expanded","false")}
      },
      setHAStatus(value, timeZone=haZone) {
        haSnapshot=value;haZone=timeZone;reconnectFailed=false;setStatuses(snapshot);
      },
      setRefreshDisabled(value) { if (refresh) refresh.disabled = Boolean(value); },
      destroy() { unsubscribe?.();unsubscribeTheme?.();panel.remove();header.remove(); }
    });
  }
  // Optional slots beside a HA-dependent field and below it; never replace the field itself.
  function mountHAFieldStatus({indicatorTarget,messageTarget,locale,language="en",resources=["states"],status=null,hasLastValue=false}={}){
    const doc=layoutTarget(indicatorTarget),t=translator(locale,language);
    if(layoutTarget(messageTarget)!==doc||indicatorTarget===messageTarget||!Array.isArray(resources)||
       resources.some(key=>!["states","config","entities","devices","areas"].includes(key)))throw new TypeError("Invalid HA field status options");
    const dot=layoutNode(doc,"span","ha-field-dot"),message=layoutNode(doc,"span","ha-field-message");
    dot.setAttribute("role","img");message.setAttribute("role","status");message.setAttribute("aria-live","polite");
    indicatorTarget.append(dot);messageTarget.append(message);
    let current=status,known=hasLastValue,closed=false;
    const render=()=>{
      const connected=current?.connected===true;
      const fresh=connected&&resources.every(key=>key==="states"?current.state_cache?.fresh===true:current.resources?.[key]?.fresh===true);
      dot.hidden=!fresh;dot.setAttribute("aria-label",t("haFieldReady"));dot.title=t("haFieldReady");
      message.hidden=fresh;
      message.textContent=fresh?"":"● "+t(connected?"haFieldCacheUnavailable":"haFieldDisconnected")+" "+t(known?"haFieldLastKnown":"haFieldNoData");
    };
    const unsub=locale?.subscribe(render);render();
    return Object.freeze({update(value,lastValue=known){if(closed)return;current=value;known=lastValue;render()},
      destroy(){closed=true;unsub?.();dot.remove();message.remove()}});
  }
  // Build common settings sections once. The App owns all supplied controls,
  // callbacks, pending state, validation, and persisted preferences.
  function mountSettings({target, language="en", locale, sections}) {
    if (!target || typeof target.replaceChildren !== "function" || !Array.isArray(sections)) throw new TypeError("Invalid settings options");
    const doc = target.ownerDocument, t = translator(locale,language);
    const create = (tag,cls,text) => {
      const node=doc.createElement(tag); node.className=cls;
      if (text !== undefined) node.textContent=String(text);
      return node;
    };
    const ids=new Set(), groups=new Set(), values=new Map(), actions=new Map();
    const label = item => itemLabel(item,t);
    const localized=[];
    for (const section of sections) {
      if (!section || !sectionOrder.includes(section.id) || groups.has(section.id) ||
          !Array.isArray(section.rows ?? []) || !Array.isArray(section.actions ?? [])) throw new TypeError("Invalid settings section");
      groups.add(section.id);
      if(section.content!==undefined&&(!section.content||section.content.ownerDocument!==doc||section.content.nodeType!==1))throw new TypeError("Invalid settings content");
      for (const item of [...(section.rows ?? []),...(section.actions ?? [])]) {
        if (!item || !validId(item.id) || ids.has(item.id) || typeof label(item)!=="string" || !label(item).trim()) throw new TypeError("Invalid settings item");
        ids.add(item.id);
      }
      for (const row of section.rows ?? []) {
        if (row.control !== undefined && (!row.control || row.control.ownerDocument!==doc || row.value !== undefined)) throw new TypeError("Invalid settings control");
      }
      for (const action of section.actions ?? []) if (typeof action.onClick !== "function") throw new TypeError("Invalid settings action");
    }
    const layout=create("div","dh-lib-ui-settings");
    for (const id of sectionOrder) {
      const section=sections.find(s=>s.id===id);
      if (!section) continue;
      const panel=create("section","dh-lib-ui-panel dh-lib-ui-settings-panel");
      const heading=create("h2","dh-lib-ui-settings-title",t(id));panel.append(heading);localized.push([heading,()=>t(id)]);
      for (const row of section.rows ?? []) {
        const line=create("div","dh-lib-ui-settings-row");
        const rowLabel=create("span","dh-lib-ui-settings-label",label(row));line.append(rowLabel);localized.push([rowLabel,()=>label(row)]);
        if (row.control !== undefined) {
          const slot=create("div","dh-lib-ui-settings-control");
          slot.append(row.control); line.append(slot);
        } else {
          const value=create("span","dh-lib-ui-settings-value",row.value ?? "—");
          values.set(row.id,value); line.append(value);
        }
        panel.append(line);
      }
      if(section.content!==undefined)panel.append(section.content);
      if ((section.actions ?? []).length) {
        const list=create("div","dh-lib-ui-actions");
        for (const action of section.actions) {
          const button=create("button","dh-lib-ui-button"+(action.primary?" dh-lib-ui-primary":""),label(action));
          button.type="button"; button.disabled=Boolean(action.disabled);localized.push([button,()=>label(action)]);
          button.addEventListener("click",action.onClick); actions.set(action.id,button); list.append(button);
        }
        panel.append(list);
      }
      layout.append(panel);
    }
    target.replaceChildren(layout);
    const unsubscribe=locale?.subscribe(()=>{for(const [node,text] of localized)node.textContent=text()});
    return Object.freeze({
      setValue(id,value) {
        if (!values.has(id)) throw new TypeError("Unknown settings value");
        values.get(id).textContent=value ?? "—";
      },
      setDisabled(id,value) {
        if (!actions.has(id)) throw new TypeError("Unknown settings action");
        actions.get(id).disabled=Boolean(value);
      },
      destroy() { unsubscribe?.();layout.remove(); }
    });
  }
  // App-owned catalog snapshot; no HA requests or persistence.
  function openEntityPicker(options){return openPicker("entity",options)}
  function openDevicePicker(options){return openPicker("device",options)}
  function openAreaPicker(options){return openPicker("area",options)}
  function openPicker(kind,{items, values=[], domains, maxSelections=Infinity, areaId,
      locale, language="en", onConfirm, usage={}, renderAction,
      additionalFilter, filterLabel, title: contextTitle, validateSelection, areas}={}) {
    if (!Array.isArray(items) || !Array.isArray(values) || typeof onConfirm!=="function" ||
        (domains!==undefined && !Array.isArray(domains)) ||
        !(maxSelections===Infinity || Number.isSafeInteger(maxSelections)&&maxSelections>0))
      throw new TypeError("Invalid "+kind+" picker options");
    const entity=kind==="entity", device=kind==="device", areaKind=kind==="area";
    const idField=kind+"_id", idOf=x=>x[idField];
    const validId=id=>typeof id==="string" && (entity?/^[a-z0-9_]+\.[a-z0-9_]+$/.test(id):!!id.trim()&&id===id.trim()&&!/[\s\x00-\x1f\x7f]/.test(id));
    if(!entity&&[domains,additionalFilter,filterLabel,contextTitle,validateSelection,areas].some(v=>v!==undefined))
      throw new TypeError("Extended options are only supported by Entity Picker");
    const isLabel=v=>typeof v==="string"||typeof v==="function";
    if((additionalFilter!==undefined&&typeof additionalFilter!=="function")||
       (filterLabel!==undefined&&(!additionalFilter||!isLabel(filterLabel)))||
       (contextTitle!==undefined&&!isLabel(contextTitle))||
       (validateSelection!==undefined&&typeof validateSelection!=="function"))
      throw new TypeError("Invalid Entity Picker extension options");
    if (values.some(id=>!validId(id))) throw new TypeError("Invalid selected "+kind+" ID");
    const byId=new Map();
    for (const item of items) {
      if (!item || !validId(idOf(item)) || byId.has(idOf(item))) throw new TypeError("Invalid or duplicate "+kind+" ID");
      byId.set(idOf(item),entity?{...item,domain:idOf(item).split(".")[0]}:{...item});
    }
    const allowed=domains===undefined?null:new Set(domains);
    const eligible=[...byId.values()].filter(t=>!allowed||allowed.has(t.domain));
    const chosen=new Set(values);
    const t=translator(locale,language), lang=()=>locale?.language??language;
    const create=(tag,cls,value)=>{
      const node=document.createElement(tag);
      if(cls)node.className="dh-lib-ui-"+cls;
      if(value!==undefined)node.textContent=String(value);
      return node;
    };
    const d=create("dialog","entity-picker"+(entity?"":" dh-lib-ui-"+kind+"-picker")), head=create("div","picker-head");
    const title=create("h2"), exit=create("button","button","×");
    exit.type="button"; head.append(title,exit);
    const filterRow=create("div","picker-filters"), search=create("input");
    search.type="search";
    const area=create("select"), domain=create("select"), integration=create("select"), availability=create("select");
    filterRow.append(search);
    if(!areaKind)filterRow.append(area);
    if(entity)filterRow.append(domain);
    if(!areaKind)filterRow.append(integration);
    if(entity)filterRow.append(availability);
    let includeOther=false, toggle, toggleText;
    if(additionalFilter){
      const label=create("label","picker-toggle");
      toggle=create("input");toggle.type="checkbox";toggle.checked=false;
      toggleText=create("span");label.append(toggle,toggleText);filterRow.append(label);
    }
    const count=create("div","picker-meta"), rows=create("div","picker-rows");
    count.setAttribute("role","status");
    const footer=create("div","actions"), summary=create("span","picker-meta"), cancel=create("button","button"), confirm=create("button","button dh-lib-ui-primary");
    cancel.type=confirm.type="button"; footer.append(summary,cancel,confirm);
    if(validateSelection)summary.setAttribute("role","status");
    d.append(head,filterRow,count,rows,footer);
    // Sentinels cannot collide with catalog values: real values are prefixed.
    const all="*", none="-", key=v=>v?"v:"+v:none;
    const names=new Map(eligible.filter(x=>x.area_id).map(x=>[x.area_id,x.area||x.area_id]));
    if(areas!==undefined){
      if(!Array.isArray(areas))throw new TypeError("Invalid Entity Picker areas");
      const seen=new Set();
      for(const a of areas){
        if(!a||typeof a.area_id!=="string"||!a.area_id||/[\s\x00-\x1f\x7f]/.test(a.area_id)||seen.has(a.area_id)||
            (a.name!==undefined&&typeof a.name!=="string"))throw new TypeError("Invalid or duplicate area ID");
        seen.add(a.area_id);names.set(a.area_id,a.name||a.area_id);
      }
    }
    const initialArea=!areaKind&&names.has(areaId)&&areaId?key(areaId):all;
    const filters={area:initialArea,domain:all,integration:all,availability:all};
    const integrations=[...new Set(eligible.map(x=>x.integration).filter(Boolean))];
    const domainNames=allowed?[...allowed]:[...new Set(eligible.map(x=>x.domain))];
    const sort=(a,b)=>String(a).localeCompare(String(b),lang());
    const available=x=>!x.missing && typeof x.state==="string" && !["","unavailable","unknown"].includes(x.state);
    let closed=false,unsubscribe;
    const returnFocus=document.activeElement;
    function close(){
      if(closed)return;
      closed=true;unsubscribe?.();if(d.open)d.close();d.remove();
      if(returnFocus?.isConnected)returnFocus.focus();
    }
    function choices(node,opts,value){
      node.replaceChildren();
      for(const [id,label] of opts){const opt=create("option",null,label);opt.value=id;node.append(opt)}
      node.value=value;
    }
    function matches(x){
      return (!additionalFilter||includeOther||additionalFilter(x)===true) &&
        (filters.area===all||filters.area===key(x.area_id)) &&
        (filters.domain===all||filters.domain===key(x.domain)) &&
        (filters.integration===all||filters.integration===key(x.integration)) &&
        (filters.availability===all||available(x)===(filters.availability==="yes")) &&
        [x.name,x.friendly_name,idOf(x),x.area,x.device_name,x.integration,...(device?[x.manufacturer,x.model]:[])].filter(Boolean)
          .join(" ").toLocaleLowerCase(lang()).includes(search.value.trim().toLocaleLowerCase(lang()));
    }
    function validationError(){
      if(!validateSelection)return null;
      try{
        const result=validateSelection([...chosen]);
        if(result===true)return null;
        if(typeof result==="string"&&result.trim())return result;
      }catch{}
      return t("pickerInvalidSelection");
    }
    function updateConfirmation(){
      const error=validationError();
      summary.textContent=t("pickerSelected")+": "+chosen.size+(maxSelections===Infinity?"":" / "+maxSelections)+(error?" · "+error:"");
      confirm.disabled=chosen.size>maxSelections||error!==null;
      return !confirm.disabled;
    }
    function refresh(){
      const attr="data-dh-lib-ui-"+kind;
      const focused=document.activeElement, focusId=focused?.getAttribute?.(attr);
      const scroll=rows.scrollTop;
      const found=eligible.filter(matches), ids=new Set(found.map(idOf));
      const visible=[...chosen].map(id=>byId.get(id)||{[idField]:id,missing:true});
      const rest=found.filter(x=>!chosen.has(idOf(x))).sort((a,b)=>sort(a.name||a.friendly_name||idOf(a),b.name||b.friendly_name||idOf(b))||sort(idOf(a),idOf(b)));
      visible.push(...rest.slice(0,150));
      rows.replaceChildren();count.textContent=t("pickerFound")+": "+found.length+(rest.length>150?" · "+t("pickerNarrow"):"");
      let restore;
      for(const x of visible){
        const id=idOf(x), selected=chosen.has(id);
        const line=create("div","picker-line"), button=create("button","picker-result");
        button.type="button";button.setAttribute("aria-pressed",String(selected));button.setAttribute(attr,id);
        button.disabled=!selected&&(x.missing||chosen.size>=maxSelections&&maxSelections!==1);
        const info=create("span","picker-info");
        info.append(create("strong",null,x.name||x.friendly_name||id),create("small",null,id));
        const details=(entity?[x.area,x.device_name,x.integration]:device?[x.area,x.manufacturer,x.model,x.integration]:[]).filter(Boolean).join(" · ");
        if(details)info.append(create("small",null,details));
        if(Array.isArray(usage[id])&&usage[id].length)info.append(create("small",null,t("pickerUsed")+": "+usage[id].join(", ")));
        if(selected&&!ids.has(id)&&!x.missing)info.append(create("small",null,t("pickerOutside")));
        button.append(create("span",null,selected?"☑":"☐"),info);
        if(entity||x.missing)button.append(create("small","picker-state",x.missing?t("pickerMissing"):available(x)?x.state:t("pickerUnavailable")));
        button.addEventListener("click",()=>{
          if(chosen.has(id))chosen.delete(id);
          else if(!x.missing){if(maxSelections===1)chosen.clear();if(chosen.size<maxSelections)chosen.add(id)}
          refresh();
        });
        line.append(button);
        const action=renderAction?.(x);if(action)line.append(action);
        rows.append(line);
        if(id===focusId)restore=button;
      }
      if(!visible.length)rows.append(create("p","picker-meta",t(entity?"pickerEmpty":device?"pickerDeviceEmpty":"pickerAreaEmpty")));
      updateConfirmation();
      if(restore&&!restore.disabled)restore.focus({preventScroll:true});
      rows.scrollTop=scroll;
    }
    function relabel(){
      const customTitle=typeof contextTitle==="function"?contextTitle():contextTitle;
      const titleText=customTitle||t(entity?"pickerTitle":device?"pickerDeviceTitle":"pickerAreaTitle");
      if(toggle){
        const customLabel=typeof filterLabel==="function"?filterLabel():filterLabel;
        toggleText.textContent=customLabel||t("pickerShowOther");
      }
      d.setAttribute("aria-label",titleText);title.textContent=titleText;
      exit.setAttribute("aria-label",t("pickerClose")); search.placeholder=t(entity?"pickerSearch":device?"pickerDeviceSearch":"pickerAreaSearch");search.setAttribute("aria-label",search.placeholder);
      for(const [node,label] of [[area,"pickerArea"],[domain,"pickerDomain"],[integration,"pickerIntegration"],[availability,"pickerAvailability"]])node.setAttribute("aria-label",t(label));
      choices(area,[[all,t("pickerAllAreas")],[none,t("pickerNoArea")],...[...names].sort((a,b)=>sort(a[1],b[1])).map(([id,label])=>[key(id),label])],filters.area);
      choices(domain,[[all,t("pickerAllDomains")],...domainNames.slice().sort(sort).map(x=>[key(x),x])],filters.domain);
      choices(integration,[[all,t("pickerAllIntegrations")],[none,t("pickerNoIntegration")],...integrations.slice().sort(sort).map(x=>[key(x),x])],filters.integration);
      choices(availability,[[all,t("pickerAllStates")],["yes",t("pickerAvailable")],["no",t("pickerUnavailable")]],filters.availability);
      cancel.textContent=t("pickerCancel");confirm.textContent=t("pickerApply");refresh();
    }
    for(const [node,k] of [[area,"area"],[domain,"domain"],[integration,"integration"],[availability,"availability"]])
      node.addEventListener("change",()=>{filters[k]=node.value;refresh()});
    search.addEventListener("input",refresh);
    toggle?.addEventListener("change",()=>{includeOther=toggle.checked;refresh()});
    exit.addEventListener("click",close);cancel.addEventListener("click",close);
    confirm.addEventListener("click",()=>{if(closed||!updateConfirmation())return;const result=[...chosen];close();onConfirm(result)});
    d.addEventListener("cancel",e=>{e.preventDefault();close()});
    d.addEventListener("close",close);
    try {
      relabel();document.body.append(d);d.showModal();search.focus();
      unsubscribe=locale?.subscribe(relabel);
    } catch(e){close();throw e}
    return Object.freeze({close});
  }
  // Presentation only. Stable occurrence IDs, not product object identity.
  const treeMenuOwners=new WeakMap();
  function mountTree({target,nodes,locale,language="en",selectedId=null,expandedIds=[],preserveExpandedRootIds=[],
      onSelect,getActions,getRootActions,renderIcon, onStateChange,scrollTop=0,scrollLeft=0}={}, grid=null) {
    if(!target||typeof target.replaceChildren!=="function"||
       [onSelect,getActions,getRootActions,renderIcon,onStateChange].some(fn=>fn!==undefined&&typeof fn!=="function"))
      throw new TypeError("Invalid Tree options");
    const t=translator(locale,language), doc=target.ownerDocument;
    const make=(tag,cls)=>{const el=doc.createElement(tag);el.className="dh-lib-ui-tree"+(cls?"-"+cls:"");return el};
    const put=(el,value)=>{value=value??"";if(el.textContent!==value)el.textContent=value};
    const idValid=id=>typeof id==="string"&&id.trim().length>0;
    function idsOf(ids){
      if(!Array.isArray(ids)||ids.some(id=>!idValid(id)))throw new TypeError("Invalid Tree IDs");
      return new Set(ids);
    }
    const preservedRoots=idsOf(preserveExpandedRootIds);
    const tones=new Set(["ok","success","warning","error","unknown","disabled","info","changed"]);
    const inputColumns=grid?.columns??[],columnIds=new Set();
    if(!Array.isArray(inputColumns))throw new TypeError("Invalid table columns");
    for(const c of inputColumns){
      if(!c||!idValid(c.id)||c.id==="$hierarchy"||columnIds.has(c.id)||(typeof c.label!=="string"&&typeof c.label!=="function")||
        (c.format!==undefined&&typeof c.format!=="function")||(c.compare!==undefined&&typeof c.compare!=="function")||
        (c.align!==undefined&&!["start","center","end"].includes(c.align)))throw new TypeError("Invalid table column");
      columnIds.add(c.id);
    }
    const columns=inputColumns.map(c=>({...c}));
    const bounds=c=>{const min=Math.max(40,Number.isFinite(c.minWidth)?c.minWidth:64),max=Math.max(min,Number.isFinite(c.maxWidth)?c.maxWidth:1200);return [min,max]};
    const clamp=(c,w)=>{const [min,max]=bounds(c);return Math.max(min,Math.min(max,Number.isFinite(w)?w:120))};
    const hierarchyColumn={id:"$hierarchy",label:()=>displayLabel(grid?.hierarchyLabel??t("treeObject")),minWidth:120,maxWidth:1200,width:230};
    const widths=new Map((grid?[hierarchyColumn,...columns]:columns).map(c=>[c.id,clamp(c,grid?.columnWidths?.[c.id]??c.width)]));
    const sortValid=v=>v===null||v&&columnIds.has(v.id)&&columns.find(c=>c.id===v.id)?.sortable!==false&&["asc","desc"].includes(v.direction);
    let sort=grid?.sort??null;if(!sortValid(sort))throw new TypeError("Invalid table sort");if(sort)sort={...sort};
    function cellValue(node,c){return node.cells?.[c.id]??null}
    function ordered(items){
      if(!sort)return items;
      const c=columns.find(x=>x.id===sort.id);
      return items.slice().sort((a,b)=>{
        const x=cellValue(a,c),y=cellValue(b,c);
        if(x===null||y===null)return x===y?0:x===null?1:-1;
        const n=c.compare?Number(c.compare(x,y,a,b)):typeof x==="number"&&typeof y==="number"?x-y:String(x).localeCompare(String(y),locale?.language??language,{numeric:true});
        return Number.isFinite(n)?n*(sort.direction==="asc"?1:-1):0;
      });
    }
    function readNodes(list){
      const map=new Map(), order=[];
      function visit(items,parent,depth){
        if(!Array.isArray(items))throw new TypeError("Tree nodes must be arrays");
        const direct=[];
        ordered(items).forEach((node,i)=>{
          if(!node||!idValid(node.id)||map.has(node.id)||typeof node.label!=="string"||
             ["icon","description","value","tooltip"].some(k=>node[k]!==undefined&&typeof node[k]!=="string")||
             ["selectable","highlight"].some(k=>node[k]!==undefined&&typeof node[k]!=="boolean")||
             (node.status!==undefined&&(!node.status||!tones.has(node.status.tone)||typeof node.status.label!=="string")))
            throw new TypeError("Invalid or duplicate Tree node");
          if(node.valueTone!==undefined&&!tones.has(node.valueTone))throw new TypeError("Invalid Tree value tone");
          if(grid&&node.cells!==undefined&&(!node.cells||typeof node.cells!=="object"||Array.isArray(node.cells)||
             Object.values(node.cells).some(v=>v!==null&&!(typeof v==="number"&&Number.isFinite(v))&&!["string","boolean"].includes(typeof v))))throw new TypeError("Invalid table cells");
          const children=node.children===undefined?[]:node.children;
          if(grid?.flat&&children.length)throw new TypeError("Flat table does not accept children");
          if(!Array.isArray(children))throw new TypeError("Invalid Tree children");
          const n={node,parent,depth,pos:i+1,size:items.length,children:[]};
          map.set(node.id,n);order.push(node.id);direct.push(node.id);n.children=visit(children,node.id,depth+1);
        });
        return direct;
      }
      visit(list,null,1);return {map,order};
    }
    let source=nodes, model=readNodes(source), expanded=idsOf(expandedIds), selected=selectedId, focusId=null;
    if(selected!==null&&!idValid(selected))throw new TypeError("Invalid Tree selection");
    const root=make("div");root.setAttribute("role",grid?(grid.flat?"grid":"treegrid"):"tree");
    const rowsHost=grid?make("div","grid-body"):root;
    const header=grid?make("div","grid-header"):null, headers=new Map();
    if(grid){
      root.classList.add("dh-lib-ui-tree-grid");
      header.setAttribute("role","row");rowsHost.setAttribute("role","rowgroup");
      for(const c of [hierarchyColumn,...columns]){
        const head=make("div","grid-column"),b=make(c.id==="$hierarchy"?"span":"button",c.id==="$hierarchy"?"grid-title":"grid-sort"),handle=make("span","grid-resize");
        head.setAttribute("role","columnheader");
        if(c.id!=="$hierarchy")b.style.textAlign=c.align??"start";
        if(c.id!=="$hierarchy"){b.type="button";b.disabled=c.sortable===false;b.addEventListener("click",()=>setSort({id:c.id,direction:sort?.id===c.id&&sort.direction==="asc"?"desc":"asc"}))}
        b.textContent=displayLabel(c.label);
        handle.setAttribute("role","separator");handle.setAttribute("aria-orientation","vertical");handle.tabIndex=0;
        handle.addEventListener("keydown",e=>{
          if(!["ArrowLeft","ArrowRight","Home","End"].includes(e.key))return;e.preventDefault();
          const [min,max]=bounds(c);setWidth(c.id,e.key==="Home"?min:e.key==="End"?max:widths.get(c.id)+(e.key==="ArrowRight"?1:-1)*(e.shiftKey?32:8));
        });
        let drag=null;
        handle.addEventListener("pointerdown",e=>{if(e.button!==0)return;e.preventDefault();drag={id:e.pointerId,x:e.clientX,w:widths.get(c.id)};handle.setPointerCapture(e.pointerId)});
        handle.addEventListener("pointermove",e=>{if(drag?.id===e.pointerId)setWidth(c.id,drag.w+e.clientX-drag.x,false)});
        const stop=e=>{if(drag?.id===e.pointerId){drag=null;notify()}};
        handle.addEventListener("pointerup",stop);handle.addEventListener("pointercancel",stop);handle.addEventListener("lostpointercapture",stop);
        head.append(b,handle);header.append(head);headers.set(c.id,{head,b,handle});
      }
      const last=make("span","grid-title");last.classList.add("dh-lib-ui-tree-grid-status-title");last.setAttribute("role","columnheader");header.append(last);
      root.append(header,rowsHost);root.setAttribute("aria-colcount",String(columns.length+2));
    }
    root.dataset.hasActions=String(!!getActions);root.tabIndex=-1;
    const records=new Map();let visible=[],visibleSet=new Set(),menu=null,destroyed=false,activeGuide=null;
    const relabel=()=>{
      root.setAttribute("aria-label",grid?t(grid.flat?"tableLabel":"treeTableLabel"):t("treeLabel"));
      if(grid){
        headers.get("$hierarchy").b.textContent=displayLabel(hierarchyColumn.label);
        header.lastChild.textContent=displayLabel(grid.statusLabel??t("status"));
        for(const c of [hierarchyColumn,...columns]){const h=headers.get(c.id);h.handle.setAttribute("aria-label",t("resizeColumn")+": "+displayLabel(c.label))}
      }
    };
    function getState(){return {selectedId:selected,expandedIds:[...expanded],...(grid?{sort:sort?{...sort}:null,columnWidths:Object.fromEntries(widths)}:{}),scrollTop:(grid?root:target).scrollTop,scrollLeft:(grid?root:target).scrollLeft}}
    function notify(){onStateChange?.(getState())}
    function applyWidths(){
      if(!grid)return;
      root.style.setProperty("--dh-tree-grid-columns",widths.get("$hierarchy")+"px "+columns.map(c=>widths.get(c.id)+"px").join(" ")+" minmax(100px,1fr)");
      root.style.setProperty("--dh-tree-grid-min",(100+[...widths.values()].reduce((a,b)=>a+b,0))+"px");
      for(const c of [hierarchyColumn,...columns]){const h=headers.get(c.id),[min,max]=bounds(c);h.handle.setAttribute("aria-valuemin",String(min));h.handle.setAttribute("aria-valuemax",String(max));h.handle.setAttribute("aria-valuenow",String(widths.get(c.id)))}
    }
    function applySort(){
      if(!grid)return;
      for(const c of columns){const h=headers.get(c.id);h.head.setAttribute("aria-sort",sort?.id===c.id?(sort.direction==="asc"?"ascending":"descending"):"none");put(h.b,displayLabel(c.label)+(sort?.id===c.id?(sort.direction==="asc"?" ↑":" ↓"):""))}
    }
    function setWidth(id,w,emit=true){ensureLive();const c=id==="$hierarchy"?hierarchyColumn:columns.find(x=>x.id===id);if(!c||!Number.isFinite(w))throw new TypeError("Invalid column width");widths.set(id,clamp(c,w));applyWidths();if(emit)notify()}
    function setSort(v){ensureLive();if(!sortValid(v))throw new TypeError("Invalid table sort");const old=sort;sort=v?{...v}:null;try{model=readNodes(source)}catch(e){sort=old;throw e}applySort();render();notify()}
    function actionsFor(id){
      const actions=(id===null?getRootActions?.():getActions?.(id))??[];
      function validate(items,depth=0){
        if(depth>8||!Array.isArray(items))throw new TypeError("Invalid Tree actions");
        for(const a of items){
          if(!a||typeof a!=="object")throw new TypeError("Invalid Tree action");
          if(a.separator)continue;
          if(typeof a.label!=="string"||!a.label.trim()||(a.id!==undefined&&!idValid(a.id))||
            (a.children!==undefined?(a.run!==undefined||!Array.isArray(a.children)):typeof a.run!=="function"))
            throw new TypeError("Invalid Tree action");
          if(a.children!==undefined)validate(a.children,depth+1);
        }
      }
      validate(actions);return actions;
    }
    function focus(id){
      if(id===null){root.focus({preventScroll:true});return true}
      if(!visibleSet.has(id))return false;
      setFocusId(id);records.get(id).row.focus({preventScroll:true});return true;
    }
    function closeMenu(restore=true){
      if(!menu)return;
      const old=menu;menu=null;old.el.remove();
      doc.removeEventListener("pointerdown",old.outside,true);
      doc.defaultView.removeEventListener("resize",old.resize);
      doc.removeEventListener("scroll",old.scroll,true);
      if(treeMenuOwners.get(doc)===closeMenu)treeMenuOwners.delete(doc);
      if(restore){if(old.anchor?.isConnected)old.anchor.focus({preventScroll:true});else focus(old.id)}
    }
    function openMenu(id,event,anchor){
      const actions=actionsFor(id);
      if(!actions.some(a=>!a.separator))return false;
      treeMenuOwners.get(doc)?.(false);closeMenu(false);
      const el=make("div","menu-host"),win=doc.defaultView,panels=[];
      doc.body.append(el);
      const outside=e=>{if(!el.contains(e.target))closeMenu(false)};
      const resize=()=>closeMenu(),scroll=e=>{if(!el.contains(e.target))closeMenu(false)};
      menu={el,id,outside,resize,scroll,anchor};
      treeMenuOwners.set(doc,closeMenu);
      doc.addEventListener("pointerdown",outside,true);win.addEventListener("resize",resize);
      doc.addEventListener("scroll",scroll,true);
      function trim(level){
        while(panels.length>level){const p=panels.pop();p.parent?.setAttribute("aria-expanded","false");p.el.remove()}
      }
      function resolve(path){
        if(id!==null&&!model.map.has(id))return null;
        let list=actionsFor(id),current;
        for(const part of path){
          current=list[part.index];
          if(!current||current.separator||current.disabled||current.label!==part.label||current.id!==part.id)return null;
          list=current.children??[];
        }
        return current;
      }
      function panel(items,path,parent,x,y,focusFirst=true){
        const level=path.length;trim(level);
        const surface=make("div","menu");surface.setAttribute("role","menu");
        surface.setAttribute("aria-label",path.at(-1)?.label??t("treeActions"));
        const buttons=[];
        for(const [index,a] of items.entries()){
          if(a.separator){const sep=make("div","separator");sep.setAttribute("role","separator");surface.append(sep);continue}
          const b=make("button","action"),label=make("span","action-label");
          b.type="button";b.setAttribute("role","menuitem");b.tabIndex=-1;put(label,a.label);b.append(label);
          b.disabled=!!a.disabled||(a.children!==undefined&&!a.children.some(x=>!x.separator));
          if(a.destructive)b.setAttribute("data-destructive","true");
          const nextPath=[...path,{index,label:a.label,id:a.id}];
          const submenu=()=>{const current=resolve(nextPath);if(!current?.children?.some(x=>!x.separator)){closeMenu();return}
            const rect=b.getBoundingClientRect();panel(current.children,nextPath,b,rect.right-2,rect.top);};
          if(a.children!==undefined){
            b.setAttribute("aria-haspopup","menu");b.setAttribute("aria-expanded","false");
            const arrow=make("span","submenu-arrow");arrow.setAttribute("aria-hidden","true");b.append(arrow);
            b.addEventListener("click",submenu);
            b.addEventListener("pointerenter",e=>{if(e.pointerType==="mouse"&&!b.disabled){
              if(panels[level+1]?.parent===b)return;
              submenu();
            }});
          }else{
            b.addEventListener("pointerenter",()=>trim(level+1));
            b.addEventListener("click",()=>{const current=resolve(nextPath);closeMenu();if(current&&typeof current.run==="function"&&!current.children)current.run()});
          }
          buttons.push(b);surface.append(b);
        }
        const enabled=buttons.filter(b=>!b.disabled);
        surface.addEventListener("keydown",e=>{
          const i=enabled.indexOf(doc.activeElement);let next;
          switch(e.key){
            case "Escape":case "ArrowLeft":
              if(level){trim(level);parent.focus()}else closeMenu();
              e.preventDefault();return;
            case "Tab":closeMenu();return;
            case "ArrowRight":if(enabled[i]?.getAttribute("aria-haspopup")==="menu")enabled[i].click();e.preventDefault();return;
            case "ArrowDown":next=enabled[(i+1)%enabled.length];break;
            case "ArrowUp":next=enabled[(i-1+enabled.length)%enabled.length];break;
            case "Home":next=enabled[0];break;
            case "End":next=enabled.at(-1);break;
            default:return;
          }
          if(next){trim(level+1);e.preventDefault();next.focus()}
        });
        el.append(surface);panels.push({el:surface,parent});parent?.setAttribute("aria-expanded","true");
        if(parent&&x+surface.offsetWidth>win.innerWidth-4)x=parent.getBoundingClientRect().left-surface.offsetWidth+2;
        surface.style.left=Math.max(4,Math.min(x,win.innerWidth-surface.offsetWidth-4))+"px";
        surface.style.top=Math.max(4,Math.min(y,win.innerHeight-surface.offsetHeight-4))+"px";
        if(focusFirst){if(enabled.length)enabled[0].focus({preventScroll:true});else{surface.tabIndex=-1;surface.focus({preventScroll:true})}}
      }
      const rect=(anchor??records.get(id)?.row??root).getBoundingClientRect();
      const pointer=event?.type==="contextmenu"&&(event.clientX!==0||event.clientY!==0);
      panel(actions,[],null,pointer?event.clientX:rect.left,pointer?event.clientY:rect.bottom);
      return true;
    }
    function toggle(id){
      if(!model.map.get(id)?.children.length)return;
      if(expanded.has(id))expanded.delete(id);else expanded.add(id);
      render();notify();
    }
    function select(id){
      if(model.map.get(id)?.node.selectable!==false)onSelect?.(id);
    }
    function createRow(id){
      const row=make("div","row"), disclosure=make("button","toggle"), icon=make("span","icon"),
            info=make("span","info"), label=make("span","label"), description=make("span","description"),
            value=make("span","value"), status=make("span","status"), more=make("button","more");
      row.setAttribute("role",grid?"row":"treeitem");row.setAttribute("data-dh-lib-ui-tree-id",id);
      disclosure.type=more.type="button";disclosure.tabIndex=more.tabIndex=-1;
      put(more,"⋯");icon.setAttribute("aria-hidden","true");
      info.append(label,description);
      const cells=[];
      let hierarchy=row;
      if(grid){
        hierarchy=make("div","grid-hierarchy");hierarchy.setAttribute("role","gridcell");
        hierarchy.append(disclosure,icon,info);row.append(hierarchy);
        for(const c of columns){const cell=make("span","grid-cell");cell.setAttribute("role","gridcell");cell.style.textAlign=c.align??"start";cells.push(cell);row.append(cell)}
        const tail=make("div","grid-tail");tail.setAttribute("role","gridcell");tail.append(value,status,more);row.append(tail);
      }else row.append(disclosure,icon,info,value,status,more);
      row.classList.toggle("dh-lib-ui-tree-grid-row",!!grid);
      return {row,disclosure,icon,info,label,description,value,status,more,hierarchy,cells};
    }
    // Shared delegated listeners, independent of the number of rows.
    const rowFor=e=>{const row=e.target.closest?.("[data-dh-lib-ui-tree-id]");return row&&rowsHost.contains(row)?row.getAttribute("data-dh-lib-ui-tree-id"):null};
    // One lightweight gradient per row, with a stripe only for an ancestor
    // that has multiple children. The 12-bit mask follows existing depth cap.
    function guideBackground(mask){
      if(!mask)return "linear-gradient(transparent,transparent)";
      const stops=[];
      for(let level=0;level<12;level++)if(mask&(1<<level)){
        const x=level*8;
        stops.push("transparent "+x+"px","var(--dh-tree-guide-idle) "+x+"px "+(x+1)+"px","transparent "+(x+1)+"px");
      }
      return "linear-gradient(to right,"+stops.join(",")+",transparent 100%)";
    }
    function setActiveGuide(id,force=false){
      const n=model.map.get(id),branch=n?(n.children.length&&expanded.has(id)?id:n.parent):null;
      if(!force&&activeGuide===branch)return;
      activeGuide=branch;
      const depth=model.map.get(branch)?.depth;
      for(const [key,r] of records){
        let parent=model.map.get(key)?.parent,found=false;
        while(parent!=null){if(parent===branch){found=true;break}parent=model.map.get(parent)?.parent}
        if(found&&depth<=12&&(r.guideMask&(1<<(depth-1))))r.hierarchy.style.setProperty("--dh-tree-active-guide",((depth-1)*8)+"px");
        else r.hierarchy.style.removeProperty("--dh-tree-active-guide");
      }
    }
    function setFocusId(id){
      if(focusId!==id){const prev=records.get(focusId);if(prev)prev.row.tabIndex=-1;focusId=id}
      const r=records.get(id);if(r)r.row.tabIndex=0;
      setActiveGuide(id);
    }
    function onTreeFocus(e){const id=rowFor(e);if(id!==null&&e.target===records.get(id)?.row)setFocusId(id)}
    function onTreeClick(e){
      const id=rowFor(e);if(id===null)return;
      const r=records.get(id);focus(id);
      if(r.disclosure.contains(e.target)){toggle(id);return}
      if(r.more.contains(e.target)){openMenu(id,e);return}
      select(id);
    }
    function onTreeContext(e){const id=rowFor(e);if(!actionsFor(id).some(a=>!a.separator))return;e.preventDefault();focus(id);openMenu(id,e)}
    function onTreeKey(e){
      const id=rowFor(e);if(id===null||e.target!==records.get(id)?.row)return;
      const i=visible.indexOf(id),n=model.map.get(id);let next;
      switch(e.key){
        case "ArrowDown":next=visible[i+1];break;
        case "ArrowUp":next=visible[i-1];break;
        case "Home":next=visible[0];break;
        case "End":next=visible.at(-1);break;
        case "ArrowRight":if(n.children.length&&!expanded.has(id))toggle(id);else next=n.children[0];break;
        case "ArrowLeft":if(n.children.length&&expanded.has(id))toggle(id);else next=n.parent;break;
        case "Enter":case " ":select(id);break;
        case "ContextMenu":openMenu(id,e);break;
        case "F10":if(!e.shiftKey)return;openMenu(id,e);break;
        default:return;
      }
      e.preventDefault();if(next&&focus(next))records.get(next).row.scrollIntoView({block:"nearest",inline:"nearest"});
    }
    const rowEvents={focusin:onTreeFocus,click:onTreeClick,contextmenu:onTreeContext,keydown:onTreeKey};
    for(const [event,handler] of Object.entries(rowEvents))rowsHost.addEventListener(event,handler);
    const onBlankContext=e=>{if(!root.contains(e.target)&&e.target===target&&getRootActions)onTreeContext(e)};
    target.addEventListener("contextmenu",onBlankContext);
    const onRootKey=e=>{if(e.target!==root||!getRootActions||!(e.key==="ContextMenu"||e.key==="F10"&&e.shiftKey))return;if(openMenu(null,e))e.preventDefault()};
    root.addEventListener("keydown",onRootKey);
    function render(){
      const before=doc.activeElement, hadFocus=root.contains(before);
      const menuHadFocus=!!menu&&menu.el.contains(before);
      const oldFocus=focusId, priorVisible=visible;
      // Keep visible surviving rows by occurrence ID; collapsed branches own no row DOM.
      expanded=new Set([...expanded].filter(id=>model.map.get(id)?.children.length));
      if(!model.map.has(selected))selected=null;
      if(menu&&menu.id!==null&&!model.map.has(menu.id))closeMenu(false);
      const shown=new Set();visibleSet=shown;visible=[];
      for(const id of model.order){
        const n=model.map.get(id), isVisible=n.parent===null||(shown.has(n.parent)&&expanded.has(n.parent));
        if(isVisible){shown.add(id);visible.push(id)}
      }
      if(menu&&menu.id!==null&&!shown.has(menu.id))closeMenu(false);
      for(const [id,r] of records)if(!shown.has(id)){r.row.remove();records.delete(id)}
      let cursor=rowsHost.firstChild;
      if(grid)root.setAttribute("aria-rowcount",String(visible.length+1));
      for(const [visibleIndex,id] of visible.entries()){
        const n=model.map.get(id), x=n.node;
        let r=records.get(id);if(!r){r=createRow(id);records.set(id,r)}
        if(r.row!==cursor)rowsHost.insertBefore(r.row,cursor);else cursor=cursor.nextSibling;
        const indent=Math.min(n.depth-1,12)*8;
        // Visible rows are processed parent-first. Preserve qualifying ancestor
        // guides through nested singleton branches, without drawing their own.
        const parent=model.map.get(n.parent);
        const guideMask=parent?((records.get(n.parent)?.guideMask??0)|(parent.depth<=12&&parent.children.length>1?1<<(parent.depth-1):0)):0;
        if(r.guideMask!==guideMask){
          r.guideMask=guideMask;
          r.hierarchy.style.setProperty("--dh-tree-guides",guideBackground(guideMask));
        }
        r.hierarchy.style.setProperty("--dh-tree-indent",indent+"px");
        if(grid)r.row.setAttribute("aria-rowindex",String(visibleIndex+2));
        if(grid)columns.forEach((c,i)=>{const v=cellValue(x,c),formatted=v===null?"":c.format?c.format(v,x):String(v);put(r.cells[i],String(formatted??""));r.cells[i].title=String(formatted??"")});
        if(!grid?.flat){r.row.setAttribute("aria-level",String(n.depth));r.row.setAttribute("aria-posinset",String(n.pos));r.row.setAttribute("aria-setsize",String(n.size))}
        if(x.selectable===false)r.row.removeAttribute("aria-selected");else r.row.setAttribute("aria-selected",String(selected===id));
        r.row.setAttribute("data-highlight",String(x.highlight===true));
        r.row.setAttribute("data-selectable",String(x.selectable!==false));
        if(n.children.length)r.row.setAttribute("aria-expanded",String(expanded.has(id)));else r.row.removeAttribute("aria-expanded");
        r.disclosure.style.visibility=n.children.length?"visible":"hidden";
        r.disclosure.disabled=!n.children.length;
        r.disclosure.classList.toggle("dh-lib-ui-tree-expanded",expanded.has(id));
        r.disclosure.setAttribute("aria-label",t(expanded.has(id)?"treeCollapse":"treeExpand"));
        put(r.label,x.label);r.label.title=x.label;put(r.description,x.description);r.description.hidden=!x.description;r.description.title=x.description??"";
        put(r.value,x.value);r.value.hidden=x.value===undefined||x.value==="";r.value.title=x.value??"";
        if(x.valueTone)r.value.setAttribute("data-tone",x.valueTone);else r.value.removeAttribute("data-tone");
        r.row.title=x.tooltip??"";
        if(renderIcon&&shown.has(id)){
          const custom=renderIcon(x);
          if(custom!=null){
            if(custom.nodeType!==1||custom.ownerDocument!==doc)throw new TypeError("Tree icon must be an App-owned DOM element");
            if(r.icon.firstChild!==custom){
              if(!r.icon.firstChild?.isEqualNode(custom))r.icon.replaceChildren(custom);
            }
          }else {if(r.icon.firstElementChild)r.icon.replaceChildren();put(r.icon,x.icon);}
        }else if(!renderIcon)put(r.icon,x.icon);
        r.icon.hidden=!r.icon.firstChild;
        r.status.hidden=!x.status;
        if(x.status){r.status.setAttribute("data-tone",x.status.tone);r.status.setAttribute("aria-label",x.status.label);r.status.title=x.status.label;r.status.setAttribute("role","img")}
        else{r.status.removeAttribute("data-tone");r.status.removeAttribute("aria-label");r.status.title="";r.status.removeAttribute("role")}
        r.more.hidden=!shown.has(id)||!actionsFor(id).some(a=>!a.separator);
        r.more.setAttribute("aria-label",t("treeActions"));r.more.setAttribute("aria-haspopup","menu");
        r.row.tabIndex=-1;
      }
      if(!shown.has(focusId)){
        let parent=model.map.get(oldFocus)?.parent;
        while(parent!==null&&parent!==undefined&&!shown.has(parent))parent=model.map.get(parent)?.parent;
        focusId=parent??(shown.has(selected)?selected:visible[Math.min(Math.max(0,priorVisible.indexOf(oldFocus)),visible.length-1)])??null;
      }
      root.tabIndex=visible.length?-1:0;
      if(focusId!==null)records.get(focusId).row.tabIndex=0;
      setActiveGuide(focusId??selected,true);
      if((hadFocus||(menuHadFocus&&!menu))&&(!root.contains(doc.activeElement)||before===root&&focusId!==null)){
        if(focusId!==null)focus(focusId);else root.focus({preventScroll:true});
      }
    }
    function ensureLive(){if(destroyed)throw new Error("Tree is destroyed")}
    function setExpandedIds(ids){ensureLive();expanded=idsOf(ids);render();notify()}
    relabel();applyWidths();applySort();render();target.replaceChildren(root);
    (grid?root:target).scrollTop=Math.max(0,Number(scrollTop)||0);(grid?root:target).scrollLeft=Math.max(0,Number(scrollLeft)||0);
    const unsubscribe=locale?.subscribe(()=>{closeMenu();relabel();applySort();if(grid&&sort)model=readNodes(source);render()});
    return Object.freeze({
      update(options={}){
        ensureLive();
        const nextSource=Object.hasOwn(options,"nodes")?options.nodes:Object.hasOwn(options,"rows")&&grid?.flat?options.rows:source;const next=nextSource===source&&!Object.hasOwn(options,"nodes")&&!Object.hasOwn(options,"rows")?model:readNodes(nextSource);
        const selection=Object.hasOwn(options,"selectedId")?options.selectedId:selected;
        if(selection!==null&&!idValid(selection))throw new TypeError("Invalid Tree selection");
        source=nextSource;model=next;selected=selection;render();
      },
      openActions(id=null,anchor){ensureLive();if(id!==null&&!visibleSet.has(id))return false;if(anchor!==undefined&&(!anchor?.isConnected||anchor.ownerDocument!==doc||typeof anchor.getBoundingClientRect!=="function"))throw new TypeError("Invalid menu anchor");return openMenu(id,null,anchor)},
      getExpandedIds(){ensureLive();return [...expanded]},
      setExpandedIds,
      ...(!grid?.flat?{
        expandAll(){setExpandedIds(model.order.filter(id=>model.map.get(id).children.length))},
        collapseAll(){setExpandedIds([...preservedRoots].filter(id=>model.map.get(id)?.parent===null))}
      }:{}),
      getState(){ensureLive();return getState()},
      ...(grid?{setSort,setColumnWidth:setWidth}:{}),
      reveal(id){
        ensureLive();if(!model.map.has(id))return false;
        for(let parent=model.map.get(id).parent;parent!==null;parent=model.map.get(parent).parent)expanded.add(parent);
        render();notify();return true;
      },
      destroy(){if(destroyed)return;destroyed=true;closeMenu(false);unsubscribe?.();target.removeEventListener("contextmenu",onBlankContext);root.removeEventListener("keydown",onRootKey);for(const [event,handler] of Object.entries(rowEvents))rowsHost.removeEventListener(event,handler);root.remove();rowsHost.replaceChildren();if(grid)header.replaceChildren();root.replaceChildren();records.clear();headers.clear();source=[];model={map:new Map(),order:[]};visible=[];visibleSet.clear();expanded.clear()}
    });
  }

  function mountTreeTable(options={}){
    return mountTree(options,{columns:options.columns??[],columnWidths:options.columnWidths,sort:options.sort,hierarchyLabel:options.hierarchyLabel,statusLabel:options.statusLabel});
  }
  function mountTable(options={}){
    return mountTree({...options,nodes:options.rows??options.nodes??[]},{flat:true,columns:options.columns??[],columnWidths:options.columnWidths,sort:options.sort,hierarchyLabel:options.hierarchyLabel,statusLabel:options.statusLabel});
  }
  // Native confirmation/dialog shell. Content and validation remain App-owned.
  function openDialog({title,content,locale,language="en",confirmLabel,cancelLabel,onConfirm,onCancel,destructive=false}={}) {
    const doc=document,t=translator(locale,language);
    if(typeof title!=="string"&&typeof title!=="function")throw new TypeError("Dialog title is required");
    if(typeof content!=="string"&&!(content?.nodeType===1&&content.ownerDocument===doc))throw new TypeError("Invalid dialog content");
    const make=(tag,cls)=>{const el=doc.createElement(tag);el.className=cls;return el};
    const d=make("dialog","dh-lib-ui-dialog"),h=make("h2",""),body=make("div","dh-lib-ui-dialog-content"),bar=make("div","dh-lib-ui-actions"),error=make("p","dh-lib-ui-field-error");
    error.setAttribute("role","alert");error.hidden=true;
    const cancel=make("button","dh-lib-ui-button"),confirm=make("button","dh-lib-ui-button dh-lib-ui-primary");
    cancel.type=confirm.type="button";if(destructive)confirm.classList.add("dh-lib-ui-danger");
    if(typeof content==="string")body.textContent=content;else body.append(content);
    bar.append(cancel,confirm);d.append(h,body,error,bar);
    let closed=false,unsub,busy=false,blocked=false,failed=false;
    const label=(v,fallback)=>typeof v==="function"?String(v()):v??t(fallback);
    function relabel(){h.textContent=label(title,"");d.setAttribute("aria-label",h.textContent);cancel.textContent=label(cancelLabel,"pickerCancel");confirm.textContent=label(confirmLabel,"confirm");if(failed)error.textContent=t("dialogFailed")}
    function finish(accepted){if(closed)return;closed=true;unsub?.();if(d.open)d.close();d.remove();if(!accepted)onCancel?.()}
    function setBusy(v){busy=v;cancel.disabled=v;confirm.disabled=v||blocked;d.setAttribute("aria-busy",String(v))}
    function fail(){if(closed)return;failed=true;error.hidden=false;error.textContent=t("dialogFailed")}
    cancel.addEventListener("click",()=>{if(!busy)finish(false)});
    confirm.addEventListener("click",async()=>{
      if(closed||busy||blocked)return;failed=false;error.hidden=true;setBusy(true);
      try{if(await onConfirm?.()!==false&&!closed)finish(true)}catch{fail()}finally{if(!closed)setBusy(false)}
    });
    d.addEventListener("cancel",e=>{e.preventDefault();if(!busy)finish(false)});d.addEventListener("close",()=>finish(false));
    try{relabel();doc.body.append(d);d.showModal();cancel.focus();unsub=locale?.subscribe(relabel)}catch(e){finish(false);throw e}
    return Object.freeze({close:()=>finish(false),setConfirmDisabled(v){if(!closed){blocked=Boolean(v);confirm.disabled=busy||blocked}}});
  }


  const iconPaths=Object.freeze({
    settings:"M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8Z M12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M5 19l2-2M17 7l2-2",
    keyboard:"M3 5h18v14H3Z M6 8h1m3 0h1m3 0h1m3 0h1M6 12h1m3 0h1m3 0h1m3 0h1M7 16h10",
    sensor:"M12 12m-2 0a2 2 0 1 0 4 0 2 2 0 1 0-4 0 M7 7a7 7 0 0 0 0 10m10-10a7 7 0 0 1 0 10M4 4a11 11 0 0 0 0 16m16-16a11 11 0 0 1 0 16",
    calendar:"M3 5h18v16H3ZM7 3v4m10-4v4M3 10h18M7 14h3m4 0h3m-10 3h3",
    light:"M9 18h6m-5 3h4M8 15a6 6 0 1 1 8 0l-1 2H9Z",
    package:"M3 7l9-4 9 4v10l-9 4-9-4ZM3 7l9 4 9-4M12 11v10M8 5l9 4",
    dashboard:"M3 3h8v8H3Zm10 0h8v5h-8ZM3 13h8v8H3Zm10-3h8v11h-8Z",
    changes:"M5 3h10l4 4v14H5ZM14 3v5h5M8 12h8m-4-3v6m-4 3h8",
    network:"M10 3h4v5h-4ZM3 16h5v5H3Zm13 0h5v5h-5ZM12 8v5M5.5 16v-3h13v3",
    flame:"M12 2c2 5 6 6 6 12a6 6 0 0 1-12 0c0-3 2-5 3-7 0 3 1 4 2 4 2-3 1-6 1-9Z",
    house:"M3 10l9-7 9 7M5 9v12h14V9M9 21v-7h6v7",
    factory:"M3 21V9l6 4V9l6 4V5h5v16ZM7 17h1m3 0h1m3 0h1",
    weather:"M6 15a4 4 0 0 1 1-8 6 6 0 0 1 11 2 3 3 0 0 1 0 6Z M7 19h1m4 0h1m4 0h1",
    github:"M12 2a10 10 0 0 0-3 19.5v-3c-2 .4-3-.7-3-1.6-.5-1-1.5-1.3-1.5-1.3m7.5 6v-3a3 3 0 0 0-.8-2c4-.5 5-2.4 5-5a4 4 0 0 0-1-2.8l.1-3s-2 .2-3 1a10 10 0 0 0-5 0c-1-.8-3-1-3-1l.1 3a4 4 0 0 0-1 2.8c0 2.6 1 4.5 5 5",
    refresh:"M20 8a8 8 0 0 0-14-2L3 9m0-5v5h5M4 16a8 8 0 0 0 14 2l3-3m0 5v-5h-5",
    plus:"M12 5v14M5 12h14",search:"M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14Zm5 12 6 6",
    collapse:"M4 4h16v16H4ZM8 12h8",expand:"M4 4h16v16H4ZM8 12h8m-4-4v8",close:"M6 6l12 12M18 6 6 18",
    copy:"M8 8h12v12H8ZM16 8V4H4v12h4",download:"M12 3v12m-5-5 5 5 5-5M4 17v4h16v-4",
    newFile:"M5 3h10l4 4v14H5ZM14 3v5h5M8 14h8m-4-4v8",newFolder:"M3 6h7l2 2h9v13H3ZM8 14h8m-4-4v8",more:"M5 12h1m5 0h2m5 0h1",chevronRight:"M9 5l7 7-7 7",chevronDown:"M5 9l7 7 7-7"
  });
  function createIcon(name,{document:doc=globalThis.document,size=20}={}){
    if(!Object.hasOwn(iconPaths,name)||!Number.isFinite(size)||size<8||size>128)throw new TypeError("Unknown or invalid UI icon");
    const svg=doc.createElementNS("http://www.w3.org/2000/svg","svg"),path=doc.createElementNS("http://www.w3.org/2000/svg","path");
    for(const [k,v] of Object.entries({viewBox:"0 0 24 24",width:size,height:size,fill:"none",stroke:"currentColor","stroke-width":"1.6","stroke-linecap":"round","stroke-linejoin":"round","aria-hidden":"true",focusable:"false"}))svg.setAttribute(k,String(v));
    path.setAttribute("d",iconPaths[name]);svg.append(path);return svg;
  }
  // Layout building blocks: own only their dedicated target and native DOM.
  function layoutTarget(target){
    if(!target||typeof target.replaceChildren!=="function"||!target.ownerDocument)throw new TypeError("Invalid UI target");
    return target.ownerDocument;
  }
  function layoutNode(doc,tag,cls,value){
    const el=doc.createElement(tag);if(cls)el.className="dh-lib-ui-"+cls;if(value!==undefined)el.textContent=String(value);return el;
  }
  function displayLabel(value){return String(typeof value==="function"?value():value??"")}
  function checkItems(items,kind,opaque=false){
    if(!Array.isArray(items))throw new TypeError("Invalid "+kind+" items");
    const ids=new Set();
    for(const item of items){if(!item||!(opaque?typeof item.id==="string"&&item.id.trim():validId(item.id))||ids.has(item.id)||!displayLabel(item.label))throw new TypeError("Invalid "+kind+" item");ids.add(item.id)}
  }
  function mountActivityBar({target,items,activeId=null,locale,language="en",onSelect}={}){
    const doc=layoutTarget(target),t=translator(locale,language);
    checkItems(items,"Activity");if(activeId!==null&&!items.some(x=>x.id===activeId))throw new TypeError("Unknown Activity section");
    const root=layoutNode(doc,"nav","activity-bar"),buttons=new Map(),top=layoutNode(doc,"div","activity-top"),bottom=layoutNode(doc,"div","activity-bottom");
    root.append(top,bottom);
    for(const x of items){
      const b=layoutNode(doc,"button","activity-item"),icon=layoutNode(doc,"span","activity-icon",x.icon??""),label=layoutNode(doc,"span","activity-label");
      b.type="button";b.disabled=!!x.disabled;if(x.iconName){icon.replaceChildren(createIcon(x.iconName,{document:doc,size:23}))}icon.setAttribute("aria-hidden","true");b.append(icon,label);
      b.addEventListener("click",()=>onSelect?.(x.id));buttons.set(x.id,{b,label});
      (x.placement==="bottom"||x.id==="settings"&&x.placement!=="top"?bottom:top).append(b);
    }
    function relabel(){root.setAttribute("aria-label",t("nav"));for(const x of items){const {b,label}=buttons.get(x.id);label.textContent=displayLabel(x.label);b.title=label.textContent}}
    function setActive(id){if(id!==null&&!buttons.has(id))throw new TypeError("Unknown Activity section");for(const [key,{b}] of buttons){if(key===id)b.setAttribute("aria-current","page");else b.removeAttribute("aria-current")}}
    relabel();setActive(activeId);target.replaceChildren(root);
    const unsub=locale?.subscribe(relabel);
    return Object.freeze({setActive,setDisabled(id,v){if(!buttons.has(id))throw new TypeError("Unknown Activity section");buttons.get(id).b.disabled=!!v},destroy(){unsub?.();root.remove();buttons.clear()}});
  }
  function mountSplitView({target,width=300,visible=true,minWidth=160,maxWidth=1200,locale,language="en",onChange}={}){
    const doc=layoutTarget(target),t=translator(locale,language);
    if(!Number.isFinite(minWidth)||!Number.isFinite(maxWidth)||minWidth<80||maxWidth<minWidth)throw new TypeError("Invalid split width bounds");
    const root=layoutNode(doc,"div","split-view"),left=layoutNode(doc,"div","split-left"),separator=layoutNode(doc,"div","split-separator"),right=layoutNode(doc,"div","split-right");
    separator.setAttribute("role","separator");separator.setAttribute("aria-orientation","vertical");separator.tabIndex=0;
    separator.setAttribute("aria-valuemin",String(minWidth));separator.setAttribute("aria-valuemax",String(maxWidth));
    root.append(left,separator,right);target.replaceChildren(root);
    let requested=300,shown=true,drag=null,destroyed=false;
    const getState=()=>({width:requested,visible:shown});
    function apply(){root.style.setProperty("--dh-split-width",requested+"px");root.dataset.explorer=String(shown);left.hidden=separator.hidden=!shown;separator.setAttribute("aria-valuenow",String(requested))}
    function setWidth(w){if(!Number.isFinite(w))throw new TypeError("Invalid split width");requested=Math.max(minWidth,Math.min(maxWidth,Math.round(w)));apply()}
    function setVisible(v){shown=Boolean(v);apply()}
    function notify(){onChange?.(getState())}
    function relabel(){separator.setAttribute("aria-label",t("resizeExplorer"))}
    separator.addEventListener("pointerdown",e=>{if(e.button!==0||!shown)return;e.preventDefault();drag={id:e.pointerId,x:e.clientX,w:left.getBoundingClientRect().width};separator.setPointerCapture(e.pointerId)});
    separator.addEventListener("pointermove",e=>{if(drag?.id===e.pointerId)setWidth(drag.w+e.clientX-drag.x)});
    const stop=e=>{if(drag?.id===e.pointerId){drag=null;notify()}};
    for(const event of ["pointerup","pointercancel","lostpointercapture"])separator.addEventListener(event,stop);
    separator.addEventListener("keydown",e=>{
      if(!["ArrowLeft","ArrowRight","Home","End"].includes(e.key))return;e.preventDefault();
      setWidth(e.key==="Home"?minWidth:e.key==="End"?maxWidth:requested+(e.key==="ArrowRight"?1:-1)*(e.shiftKey?50:10));notify()
    });
    separator.addEventListener("dblclick",()=>{setWidth(300);notify()});
    setWidth(width);setVisible(visible);relabel();const unsub=locale?.subscribe(relabel);
    return Object.freeze({left,right,setWidth,setVisible,getState,destroy(){if(destroyed)return;destroyed=true;unsub?.();root.remove()}});
  }
  function mountExplorer({target}={}){
    const doc=layoutTarget(target),root=layoutNode(doc,"section","explorer"),toolbar=layoutNode(doc,"div","explorer-toolbar"),content=layoutNode(doc,"div","explorer-content");
    const header=layoutNode(doc,"div","explorer-header"),heading=layoutNode(doc,"span","explorer-title"),tools=layoutNode(doc,"div","explorer-tools");
    header.hidden=true;header.append(heading,tools);
    root.append(header,toolbar,content);target.replaceChildren(root);
    let actions=null,unsub=null,destroyed=false;
    function setHeader({title,items=[],locale,language="en"}={}){
      if(destroyed)throw new Error("Explorer is destroyed");
      if(!displayLabel(title))throw new TypeError("Explorer title required");
      checkItems(items,"Explorer");
      if(items.some(x=>typeof x.onClick!=="function"||!x.iconName))throw new TypeError("Explorer action requires an icon and callback");
      actions?.destroy();unsub?.();header.hidden=false;
      const relabel=()=>{heading.textContent=displayLabel(title);heading.title=heading.textContent};
      relabel();unsub=locale?.subscribe(relabel);
      actions=mountToolbar({target:tools,items:items.map(x=>({...x,iconOnly:true})),locale,language,label:title});
      return actions;
    }
    return Object.freeze({root,toolbar,content,setHeader,destroy(){if(destroyed)return;destroyed=true;actions?.destroy();unsub?.();root.remove()}});
  }
  function mountEditorArea({target}={}){
    const doc=layoutTarget(target),root=layoutNode(doc,"section","editor-area"),breadcrumbs=layoutNode(doc,"div","editor-context"),content=layoutNode(doc,"div","editor-content"),actions=layoutNode(doc,"div","editor-actions");
    root.append(breadcrumbs,content,actions);target.replaceChildren(root);
    return Object.freeze({root,breadcrumbs,content,actions,destroy(){root.remove()}});
  }
  function mountToolbar({target,items=[],locale,language="en",label,kind="toolbar"}={}){
    const doc=layoutTarget(target),t=translator(locale,language);
    checkItems(items,"Toolbar");
    if(items.some(x=>typeof x.onClick!=="function"))throw new TypeError("Toolbar action needs a callback");
    const root=layoutNode(doc,"div",kind==="action"?"action-bar":"toolbar"),buttons=new Map();
    root.setAttribute("role","group");
    const ordered=kind==="action"?[...items.filter(x=>!["cancel","save"].includes(x.id)),...items.filter(x=>x.id==="cancel"),...items.filter(x=>x.id==="save")]:items;
    for(const item of ordered){
      const b=layoutNode(doc,"button","button");b.type="button";b.disabled=!!item.disabled;
      if(item.primary)b.classList.add("dh-lib-ui-primary");if(item.destructive)b.classList.add("dh-lib-ui-danger");
      if(item.iconOnly)b.classList.add("dh-lib-ui-icon-button");
      const symbol=item.iconName?createIcon(item.iconName,{document:doc,size:16}):layoutNode(doc,"span","toolbar-icon",item.icon??"");
      symbol.setAttribute("aria-hidden","true");const text=layoutNode(doc,"span","toolbar-label");text.hidden=!!item.iconOnly;
      if(item.iconName||item.icon)b.append(symbol);b.append(text);
      b.addEventListener("click",()=>item.onClick());root.append(b);buttons.set(item.id,{b,text});
    }
    function relabel(){root.setAttribute("aria-label",label?displayLabel(label):t(kind==="action"?"actions":"toolbar"));
      for(const item of ordered){const {b,text}=buttons.get(item.id),label=displayLabel(item.label);text.textContent=label;b.setAttribute("aria-label",label);b.title=label}}
    relabel();target.replaceChildren(root);const unsub=locale?.subscribe(relabel);
    return Object.freeze({setDisabled(id,v){if(!buttons.has(id))throw new TypeError("Unknown toolbar action");buttons.get(id).b.disabled=!!v},destroy(){unsub?.();root.remove();root.replaceChildren();buttons.clear()}});
  }
  function mountActionBar(options={}){return mountToolbar({...options,kind:"action"})}
  function createTreeExpansionActions(tree,{locale,language="en"}={}){
    const t=translator(locale,language);
    return [
      {id:"expand-all",iconName:"expand",iconOnly:true,label:()=>t("treeExpandAll"),onClick:()=>tree.expandAll()},
      {id:"collapse-all",iconName:"collapse",iconOnly:true,label:()=>t("treeCollapseAll"),onClick:()=>tree.collapseAll()}
    ];
  }
  function mountBreadcrumbs({target,items=[],locale,language="en",onSelect}={}){
    const doc=layoutTarget(target),t=translator(locale,language),root=layoutNode(doc,"nav","breadcrumbs");
    const list=layoutNode(doc,"ol","breadcrumb-list");root.append(list);target.replaceChildren(root);
    let current=items,entries=[];
    function relabel(){root.setAttribute("aria-label",t("breadcrumbs"));entries.forEach((el,i)=>{el.textContent=displayLabel(current[i].label)})}
    function render(){
      checkItems(current,"Breadcrumb",true);root.setAttribute("aria-label",t("breadcrumbs"));
      list.replaceChildren();entries=[];
      current.forEach((x,i)=>{
        const li=layoutNode(doc,"li","breadcrumb-item");
        if(i===current.length-1){const span=layoutNode(doc,"span","breadcrumb-current",displayLabel(x.label));span.setAttribute("aria-current","page");li.append(span);entries.push(span)}
        else{const b=layoutNode(doc,"button","breadcrumb-link",displayLabel(x.label));b.type="button";b.addEventListener("click",()=>onSelect?.(x.id));li.append(b);entries.push(b)}
        list.append(li);
      });
    }
    render();const unsub=locale?.subscribe(relabel);
    return Object.freeze({update(next){checkItems(next,"Breadcrumb",true);current=next;render()},destroy(){unsub?.();root.remove()}});
  }
  // A Workbench persists only small presentation preferences, never product drafts.
  function cleanViewState(value){
    const out=Object.create(null);if(!value||typeof value!=="object")return out;
    const id=v=>typeof v==="string"&&v.length>0&&v.length<=1024;
    if(value.selectedId===null||id(value.selectedId))out.selectedId=value.selectedId;
    if(Array.isArray(value.expandedIds))out.expandedIds=[...new Set(value.expandedIds.filter(id).slice(0,10000))];
    for(const k of ["scrollTop","scrollLeft","editorScrollTop","editorScrollLeft","editorInnerScrollTop","editorInnerScrollLeft"])if(Number.isFinite(value[k])&&value[k]>=0)out[k]=Math.min(1e8,value[k]);
    for(const k of ["search","editorSearch"])if(typeof value[k]==="string")out[k]=value[k].slice(0,1000);
    if(value.sort===null||value.sort&&id(value.sort.id)&&["asc","desc"].includes(value.sort.direction))out.sort=value.sort===null?null:{id:value.sort.id,direction:value.sort.direction};
    if(value.columnWidths&&typeof value.columnWidths==="object")out.columnWidths=Object.fromEntries(Object.entries(value.columnWidths).filter(([k,w])=>id(k)&&Number.isFinite(w)&&w>=40&&w<=2000).slice(0,100));
    return out;
  }
  function mountWorkbench({target,product,sections,initialSection,locale,language="en",storage,onBeforeNavigate,onNavigate,defaultWidth=300}={}){
    const doc=layoutTarget(target),win=doc.defaultView;
    if(typeof product!=="string"||!product.trim())throw new TypeError("Workbench product is required");
    checkItems(sections,"Workbench");
    if(!sections.length||sections.some(x=>typeof x.mount!=="function"))throw new TypeError("Workbench sections need mount callbacks");
    if(initialSection!==undefined&&!sections.some(x=>x.id===initialSection))throw new TypeError("Unknown initial section");
    if(onBeforeNavigate!==undefined&&typeof onBeforeNavigate!=="function")throw new TypeError("Invalid navigation guard");
    const byId=new Map(sections.map(x=>[x.id,x])),prefs=new Map(),key="dh-lib-ui-workbench:"+product;
    let saved;
    try{storage=storage??win.localStorage;saved=JSON.parse(storage?.getItem(key)??"null")}catch{}
    for(const section of sections){
      const v=saved?.sections&&Object.hasOwn(saved.sections,section.id)?saved.sections[section.id]:null;
      prefs.set(section.id,{width:Number.isFinite(v?.width)?Math.max(160,Math.min(1200,v.width)):defaultWidth,visible:v?.visible!==false,view:cleanViewState(v?.view)})
    }
    const root=layoutNode(doc,"div","workbench"),activityTarget=layoutNode(doc,"div","workbench-activity"),main=layoutNode(doc,"div","workbench-main"),summary=layoutNode(doc,"div","workbench-summary"),splitTarget=layoutNode(doc,"div","workbench-split");
    main.append(summary,splitTarget);root.append(activityTarget,main);target.replaceChildren(root);
    let active=null,view=null,destroyed=false;
    const activity=mountActivityBar({target:activityTarget,items:sections,locale,language,onSelect:id=>navigate(id)});
    const split=mountSplitView({target:splitTarget,width:defaultWidth,locale,language,onChange:()=>saveState()});
    function capture(){
      if(!active||!view)return;
      const p=prefs.get(active),s=split.getState();p.width=s.width;p.visible=byId.get(active).explorer===false?p.visible:s.visible;
      let v=cleanViewState(view.controller?.getState?.());
      if(view.controller?.getState===undefined)v=cleanViewState(p.view);
      if(view.editor?.content){v.editorScrollTop=view.editor.content.scrollTop;v.editorScrollLeft=view.editor.content.scrollLeft}
      p.view=v;
    }
    function persist(){try{storage?.setItem(key,JSON.stringify({active,sections:Object.fromEntries(prefs)}))}catch{}}
    function saveState(){if(destroyed)return;capture();persist()}
    function dispose(){
      if(!view)return;
      const old=view;view=null;
      let error;
      try{old.controller?.destroy?.()}catch(e){error=e}
      for(const cleanup of old.cleanups.reverse()){try{cleanup()}catch(e){error??=e}}
      old.explorer?.destroy();old.editor?.destroy();split.left.replaceChildren();split.right.replaceChildren();
      if(error)throw error;
    }
    function mountSection(id){
      const section=byId.get(id),p=prefs.get(id),cleanups=[];
      split.setWidth(p.width);split.setVisible(section.explorer!==false&&p.visible);
      const explorer=section.explorer===false?null:mountExplorer({target:split.left}),editor=mountEditorArea({target:split.right});
      view={explorer,editor,cleanups,controller:null};
      try{
        const controller=section.mount({explorer,editor,state:cleanViewState(p.view),onDispose(fn){if(typeof fn!=="function")throw new TypeError("Invalid cleanup");cleanups.push(fn)}})??null;
        if(controller?.then||controller&&typeof controller!=="object")throw new TypeError("Workbench mount must return a synchronous controller");
        view.controller=controller;
        editor.content.scrollTop=p.view.editorScrollTop??0;editor.content.scrollLeft=p.view.editorScrollLeft??0;
      }catch(e){dispose();throw e}
      active=id;activity.setActive(id);
    }
    function navigate(id){
      if(destroyed)throw new Error("Workbench is destroyed");
      const section=byId.get(id);if(!section)throw new TypeError("Unknown Workbench section");
      if(section.disabled)return false;
      if(active===id){
        if(section.explorer!==false){split.setVisible(!split.getState().visible);saveState()}
        return true;
      }
      if(active!==null&&onBeforeNavigate&&onBeforeNavigate(id,active)!==true)return false;
      const previous=active;capture();dispose();
      try{mountSection(id)}catch(e){if(previous!==null)mountSection(previous);throw e}
      persist();onNavigate?.(id,previous);return true;
    }
    const pageHide=()=>saveState();
    try{
      const first=byId.has(saved?.active)&&!byId.get(saved.active).disabled?saved.active:initialSection??sections.find(x=>!x.disabled)?.id;
      if(!first||byId.get(first).disabled)throw new TypeError("Workbench has no enabled initial section");
      mountSection(first);persist();win.addEventListener("pagehide",pageHide);
    }catch(e){activity.destroy();split.destroy();root.remove();throw e}
    return Object.freeze({summary,navigate,saveState,getActiveSection:()=>active,getSectionState(id){const p=prefs.get(id);if(!p)throw new TypeError("Unknown section");if(active===id)capture();return {width:p.width,visible:p.visible,view:cleanViewState(p.view)}},
      setExplorerVisible(v){if(byId.get(active)?.explorer!==false){split.setVisible(v);saveState()}},
      destroy(){if(destroyed)return;saveState();destroyed=true;win.removeEventListener("pagehide",pageHide);try{dispose()}finally{activity.destroy();split.destroy();root.remove()}}
    });
  }


  // Code Viewer: lexical highlighting only, never interprets source as markup or executes it.
  function copyWithSelection(text,doc){
    if(!doc?.body||typeof doc.execCommand!=="function")return false;
    const selection=doc.getSelection?.();
    const ranges=Array.from({length:selection?.rangeCount??0},(_,i)=>selection.getRangeAt(i).cloneRange());
    const direction=selection&&[selection.anchorNode,selection.anchorOffset,selection.focusNode,selection.focusOffset];
    const active=doc.activeElement;
    let focused=active;
    while(focused?.shadowRoot?.activeElement)focused=focused.shadowRoot.activeElement;
    const inputSelection=typeof focused?.selectionStart==="number"?
      [focused.selectionStart,focused.selectionEnd,focused.selectionDirection]:null;
    const scratch=doc.createElement("textarea");
    scratch.readOnly=true;
    scratch.tabIndex=-1;
    scratch.value=text||" ";
    Object.assign(scratch.style,{position:"fixed",top:"0",left:"0",width:"1px",height:"1px",opacity:"0",pointerEvents:"none"});
    let supplied=false;
    function onCopy(event){
      event.preventDefault();
      event.stopImmediatePropagation();
      // Textarea selections normalize line endings. Supply the original string.
      if(event.clipboardData){
        event.clipboardData.setData("text/plain",text);
        supplied=true;
      }
    }
    try{
      (active?.closest?.("dialog[open]")??doc.body).append(scratch);
      doc.addEventListener("copy",onCopy,true);
      scratch.focus({preventScroll:true});
      scratch.select();
      return doc.execCommand("copy")===true&&supplied;
    }catch{return false}
    finally{
      doc.removeEventListener("copy",onCopy,true);
      scratch.remove();
      if(focused?.isConnected)focused.focus({preventScroll:true});
      if(selection){
        selection.removeAllRanges();
        if(ranges.length===1&&selection.setBaseAndExtent)selection.setBaseAndExtent(...direction);
        else for(const range of ranges)selection.addRange(range);
      }
      if(focused?.isConnected&&inputSelection)focused.setSelectionRange(...inputSelection);
    }
  }
  async function copyText(text,{document:doc=globalThis.document,locale,language="en"}={}){
    if(typeof text!=="string")throw new TypeError("Clipboard text must be a string");
    const win=doc?.defaultView;
    try{
      const clipboard=win?.isSecureContext!==false?win?.navigator?.clipboard:null;
      if(typeof clipboard?.writeText==="function"){
        await clipboard.writeText(text);
        return {ok:true,method:"clipboard"};
      }
    }catch{
      // Activation may have expired by the time the browser rejects the write.
    }
    if(copyWithSelection(text,doc))return {ok:true,method:"legacy"};
    return {ok:false,method:null,message:translator(locale,language)("codeCopyFailed")};
  }
  function mountCodeViewer({target,text="",syntax="text",filename="source.txt",bytes,sourcePath="",commit="",sourceUrl,
      locale,language="en",search="",scrollTop=0,scrollLeft=0}={}){
    const doc=layoutTarget(target),win=doc.defaultView,t=translator(locale,language);
    const make=(tag,cls,v)=>layoutNode(doc,tag,cls,v);
    const root=make("section","code-viewer"),head=make("div","code-header"),name=make("strong","code-name"),meta=make("div","code-meta");
    const bar=make("div","code-toolbar"),copy=make("button","button"),download=make("button","button"),link=make("a","button");
    const searchInput=make("input","input"),prev=make("button","button","↑"),next=make("button","button","↓"),result=make("output","code-result"),feedback=make("output","code-feedback");
    const scroll=make("div","code-scroll"),gutter=make("pre","code-gutter"),code=make("pre","code-text");
    copy.type=download.type=prev.type=next.type="button";searchInput.type="search";searchInput.value=String(search).slice(0,1000);
    result.setAttribute("aria-live","polite");feedback.setAttribute("role","status");gutter.setAttribute("aria-hidden","true");
    code.setAttribute("tabindex","0");link.target="_blank";link.rel="noopener noreferrer";
    head.append(name,meta);bar.append(searchInput,prev,next,result,copy,download,link);scroll.append(gutter,code);root.append(head,bar,feedback,scroll);
    let current=null,lines=[],lineNodes=[],match=-1,destroyed=false,copyRequest=0,copyFeedback=null;
    const urls=new Map();
    function validate(v){
      if(typeof v.text!=="string"||typeof v.filename!=="string"||!v.filename.trim()||/[\\/\u0000-\u001f]/.test(v.filename))throw new TypeError("Invalid code file");
      if(v.bytes!==undefined&&!(v.bytes instanceof win.Blob)&&!(v.bytes instanceof win.ArrayBuffer)&&!win.ArrayBuffer.isView(v.bytes))throw new TypeError("Invalid original file bytes");
      if(!["yaml","json","text"].includes(v.syntax))throw new TypeError("Unsupported code syntax");
      if(typeof v.sourcePath!=="string"||typeof v.commit!=="string")throw new TypeError("Invalid source metadata");
      if(v.sourceUrl!==undefined&&v.sourceUrl!==null){
        let u;try{u=new URL(v.sourceUrl)}catch{throw new TypeError("Invalid source URL")}
        if(u.protocol!=="https:"||u.hostname!=="github.com"||u.username||u.password||u.port)throw new TypeError("Invalid GitHub source URL");
      }
      return {...v};
    }
    function relabel(){
      searchInput.placeholder=t("codeSearch");searchInput.setAttribute("aria-label",t("codeSearch"));
      prev.title=t("codePrevious");prev.setAttribute("aria-label",prev.title);next.title=t("codeNext");next.setAttribute("aria-label",next.title);
      copy.textContent=t("codeCopy");download.textContent=t("codeDownload");link.textContent=t("codeOpenSource");
      feedback.textContent=copyFeedback?t(copyFeedback):"";
      code.setAttribute("aria-label",t("codeSource"));showResult();
    }
    function token(parent,value,kind){const span=make("span","code-token-"+kind,value);parent.append(span)}
    function highlightLine(parent,line){
      if(current.syntax==="text"||line.length>10000){parent.textContent=line;return}
      if(current.syntax==="yaml"&&/^\s*#/.test(line)){token(parent,line,"comment");return}
      // Bounded line-level lexer; not a YAML/JSON validator.
      const pattern=current.syntax==="json"?/"(?:\\.|[^"\\])*"|\b(?:true|false|null)\b|-?\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/g:/"(?:\\.|[^"\\])*"|'(?:''|[^'])*'|(?:^|\s)#[^\n]*|^\s*[\w.-]+(?=\s*:)|\b(?:true|false|null|on|off)\b|-?\b\d+(?:\.\d+)?/gi;
      let at=0;
      for(const m of line.matchAll(pattern)){
        if(m.index>at)parent.append(doc.createTextNode(line.slice(at,m.index)));
        const s=m[0],trimmed=s.trim(),kind=trimmed.startsWith("#")?"comment":/^["']/.test(trimmed)?(current.syntax==="json"&&/^\s*:/.test(line.slice(m.index+s.length))?"key":"string"):/^-?\d/.test(trimmed)?"number":/^(true|false|null|on|off)$/i.test(trimmed)?"literal":"key";
        token(parent,s,kind);at=m.index+s.length;
      }
      if(at<line.length)parent.append(doc.createTextNode(line.slice(at)));
    }
    function render(){
      name.textContent=current.filename;meta.textContent=[current.sourcePath,current.commit].filter(Boolean).join(" · ");
      link.hidden=!current.sourceUrl;if(current.sourceUrl)link.href=current.sourceUrl;else link.removeAttribute("href");
      lines=current.text.split(/\r\n|\n|\r/);lineNodes=[];
      gutter.textContent=lines.map((_,i)=>String(i+1)).join("\n");
      code.replaceChildren();
      if(lines.length<=5000&&current.text.length<=250000){
        const frag=doc.createDocumentFragment();
        lines.forEach((line,i)=>{const row=make("span","code-line");row.dataset.line=String(i+1);highlightLine(row,line);frag.append(row);lineNodes.push(row)});
        code.append(frag);
      }else{
        // Avoid a DOM node per line/token for large files. Still display all source text.
        code.textContent=lines.join("\n");
      }
      match=-1;find(1,false);copyRequest++;copyFeedback=null;feedback.textContent="";
    }
    function showResult(){
      const query=searchInput.value;prev.disabled=next.disabled=!query||match<0;
      result.textContent=!query?"":match<0?t("codeNotFound"):t("codeLine")+" "+(match+1);
    }
    function find(direction,advance=true){
      if(destroyed)return;
      lineNodes[match]?.classList.remove("dh-lib-ui-code-match");
      const query=searchInput.value.toLocaleLowerCase();if(!query){match=-1;showResult();return}
      const base=advance&&match>=0?match:direction===1?-1:0;
      match=-1;
      for(let step=1;step<=lines.length;step++){
        const i=(base+direction*step+lines.length)%lines.length;
        if(lines[i].toLocaleLowerCase().includes(query)){match=i;break}
      }
      if(match>=0){
        lineNodes[match]?.classList.add("dh-lib-ui-code-match");
        const height=parseFloat(win.getComputedStyle(code).lineHeight)||20;
        scroll.scrollTop=Math.max(0,match*height-scroll.clientHeight/3);
      }
      showResult();
    }
    searchInput.addEventListener("input",()=>find(1,false));
    searchInput.addEventListener("keydown",e=>{if(e.key==="Enter"){e.preventDefault();find(e.shiftKey?-1:1)}});
    prev.addEventListener("click",()=>find(-1));next.addEventListener("click",()=>find(1));
    copy.addEventListener("click",async()=>{
      const request=++copyRequest;
      copyFeedback=null;feedback.textContent="";
      const result=await copyText(current.text,{document:doc,locale,language});
      if(destroyed||request!==copyRequest)return;
      copyFeedback=result.ok?"codeCopied":"codeCopyFailed";
      feedback.textContent=t(copyFeedback);
    });
    download.addEventListener("click",()=>{
      const blob=current.bytes instanceof win.Blob?current.bytes:new win.Blob([current.bytes??current.text],{type:"application/octet-stream"});
      const url=win.URL.createObjectURL(blob),a=doc.createElement("a");a.href=url;a.download=current.filename;doc.body.append(a);a.click();a.remove();
      const timer=win.setTimeout(()=>{win.URL.revokeObjectURL(url);urls.delete(url)},1000);urls.set(url,timer);
    });
    current=validate({text,syntax,filename,bytes,sourcePath,commit,sourceUrl});target.replaceChildren(root);
    render();relabel();if(!search){scroll.scrollTop=Math.max(0,scrollTop||0);scroll.scrollLeft=Math.max(0,scrollLeft||0)}
    const unsub=locale?.subscribe(relabel);
    return Object.freeze({update(options={}){
      if(destroyed)throw new Error("Code Viewer is destroyed");
      const nextValue=validate({...current,...options});
      const identityChanged=["filename","sourcePath","commit"].some(k=>nextValue[k]!==current[k]);
      if(!Object.hasOwn(options,"bytes")&&(identityChanged||nextValue.text!==current.text))nextValue.bytes=undefined;
      if(identityChanged&&!Object.hasOwn(options,"sourceUrl"))nextValue.sourceUrl=undefined;
      if(Object.keys(nextValue).every(k=>nextValue[k]===current[k]))return;
      const sameFile=nextValue.filename===current.filename&&nextValue.sourcePath===current.sourcePath,top=scroll.scrollTop,left=scroll.scrollLeft;
      current=nextValue;render();if(sameFile){scroll.scrollTop=top;scroll.scrollLeft=left}else{scroll.scrollTop=0;scroll.scrollLeft=0}
    },getState(){return {search:searchInput.value,scrollTop:scroll.scrollTop,scrollLeft:scroll.scrollLeft}},
    destroy(){if(destroyed)return;destroyed=true;unsub?.();for(const [url,timer] of urls){win.clearTimeout(timer);win.URL.revokeObjectURL(url)}urls.clear();root.remove();code.replaceChildren();gutter.replaceChildren();lines=[];lineNodes=[];current=null}});
  }


  // Shared App Management presentation. Native installation is a user-authorized
  // HA frontend handoff, never a self-update API or a privileged service proxy.
  function mountAppManagement({target,product,locale,language="en",state={},onCheck,onRestart,embedded=false,timeZone}={}){
    const doc=layoutTarget(target),t=translator(locale,language);
    if(typeof product!=="string"||!/^digitalhouses_[a-z0-9_]+_app$/.test(product)||
       (onCheck!==undefined&&typeof onCheck!=="function")||(onRestart!==undefined&&typeof onRestart!=="function"))throw new TypeError("Invalid App Management options");
    const make=(tag,cls,value)=>layoutNode(doc,tag,cls,value);
    const legacy=typeof onCheck==="function";
    const root=make("section",embedded?"app-management":"panel dh-lib-ui-app-management");
    const title=make("h2","settings-title");
    if(!embedded)root.append(title);
    const labels=new Map(),values=new Map();
    for(const key of (legacy?["version","latest","managementNativeVersion","managementCheckedAt"]:["version","timezone"])){
      const line=make("div","settings-row"),label=make("span","settings-label"),value=make("span","settings-value","—");
      line.append(label,value);root.append(line);labels.set(key,label);values.set(key,value);
    }
    const status=make("div","app-management-status"),indicator=make("span","indicator");
    indicator.setAttribute("role","status");status.append(indicator);root.append(status);
    const detail=legacy?make("p","app-management-detail"):null;
    if(detail){detail.setAttribute("role","status");root.append(detail)}
    const actions=make("div","actions dh-lib-ui-app-management-actions"),check=legacy?make("button","button"):null,restart=make("button","button"),install=legacy?make("a","button dh-lib-ui-primary"):null,open=legacy?make("a","app-management-native-link"):null;
    restart.type="button";
    if(legacy){check.type="button";install.target=open.target="_blank";install.rel=open.rel="noopener noreferrer";actions.append(check)}
    if(onRestart)actions.append(restart);
    if(legacy){actions.append(install);root.append(actions,open)}else if(onRestart)root.append(actions);
    let current={},busy=null,closed=false,dialog=null,localError=null,restartLatch=null;
    let zone=null;
    function validZone(value){if(typeof value!=="string"||!value)return null;try{return new Intl.DateTimeFormat("en",{timeZone:value}).resolvedOptions().timeZone}catch{return null}}
    zone=validZone(timeZone);
    const version=v=>typeof v==="string"&&/^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$/.test(v)&&v.length<=128?v:null;
    const displayVersion=v=>{
      if(version(v))return v;
      if(typeof v!=="string"||v.length>128)return null;
      const m=/^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$/.exec(v);
      return m&&m[4].split(".").every(x=>!/^0[0-9]+$/.test(x))?v:null;
    };
    const tri=v=>typeof v==="boolean"?v:null;
    const operations=new Set(["idle","checking","restarting","restart_requested","restart_unconfirmed"]);
    const errorKeys={supervisor_state_inconsistent:"managementInconsistent",supervisor_check_failed:"managementSupervisorFailed",release_check_failed:"managementReleaseFailed",restart_unconfirmed:"managementRestartUnconfirmed"};
    function read(snapshot){
      if(!snapshot||typeof snapshot!=="object"||Array.isArray(snapshot))throw new TypeError("Invalid App Management snapshot");
      if(!legacy)return {installed_version:displayVersion(snapshot.installed_version),operation:operations.has(snapshot.operation)?snapshot.operation:"idle"};
      const slug=snapshot.app_slug;
      return {installed_version:version(snapshot.installed_version),latest_version:version(snapshot.latest_version),
        supervisor_latest_version:version(snapshot.supervisor_latest_version),update_available:tri(snapshot.update_available),install_available:tri(snapshot.install_available),
        app_slug:typeof slug==="string"&&/^[a-z0-9_-]{1,160}$/.test(slug)&&(slug===product||slug.endsWith("_"+product))?slug:null,
        checked_at:typeof snapshot.checked_at==="string"&&snapshot.checked_at.length<=64?snapshot.checked_at:null,
        supervisor_error:Object.hasOwn(errorKeys,snapshot.supervisor_error)?snapshot.supervisor_error:null,
        release_error:Object.hasOwn(errorKeys,snapshot.release_error)?snapshot.release_error:null,
        operation:operations.has(snapshot.operation)?snapshot.operation:"idle"};
    }
    function update(snapshot){if(closed)throw new Error("App Management is destroyed");current=read(snapshot);render()}
    function render(){
      if(closed)return;
      title.textContent=t("app");for(const [key,label] of labels)label.textContent=t(key)+(key==="managementCheckedAt"?" · "+(zone??t("managementUtcFallback")):"");
      if(!legacy){
        values.get("version").textContent=current.installed_version??"—";
        values.get("timezone").textContent=zone??t("managementUtcFallback");
        restart.textContent=t("restart");
        const operation=restartLatch??current.operation;
        restart.disabled=!!busy||operation!=="idle";
        status.hidden=operation==="idle"&&!busy;
        indicator.dataset.tone=operation==="restart_unconfirmed"?"warning":"info";
        indicator.textContent=status.hidden?"":t(operation==="restart_unconfirmed"?"managementRestartUnconfirmed":operation==="restart_requested"?"managementRestartRequested":operation==="checking"?"managementChecking":"managementRestarting");
        return;
      }
      const fields={version:current.installed_version,latest:current.latest_version,managementNativeVersion:current.supervisor_latest_version,managementCheckedAt:null};
      if(current.checked_at){const d=new Date(current.checked_at);if(Number.isFinite(d.getTime()))fields.managementCheckedAt=new Intl.DateTimeFormat(locale?.language??language,{dateStyle:"short",timeStyle:"medium",timeZone:zone??"UTC"}).format(d)}
      for(const [key,value] of values)value.textContent=fields[key]??"—";
      check.textContent=t("check");restart.textContent=t("restart");install.textContent=t("managementInstallInHA");open.textContent=t("managementOpenInHA");
      const operation=restartLatch??current.operation;
      const pending=!!busy||operation!=="idle",path=current.app_slug?"/config/app/"+current.app_slug+"/info":null;
      const ready=!pending&&current.install_available===true&&!!path;
      let tone="unknown",message="managementUnchecked";
      if(busy==="check"||operation==="checking"){tone="info";message="managementChecking"}
      else if(busy==="restart"||operation==="restarting"){tone="info";message="managementRestarting"}
      else if(operation==="restart_requested"){tone="info";message="managementRestartRequested"}
      else if(operation==="restart_unconfirmed"){tone="warning";message="managementRestartUnconfirmed"}
      else if(localError){tone="error";message=localError}
      else if(current.install_available===true&&path){tone="changed";message="managementAvailable"}
      else if(current.install_available===false&&current.update_available===true){tone="warning";message="managementWaiting"}
      else if(current.install_available===false&&current.update_available===false){tone="ok";message="managementCurrent"}
      else if(current.install_available===false){tone="unknown";message="managementNativeCurrent"}
      else if(current.update_available===true){tone="warning";message="managementNativeUnknown"}
      else if(current.supervisor_error||current.release_error){tone="error";message="managementCheckFailed"}
      indicator.dataset.tone=tone;indicator.textContent=t(message);
      const errors=[current.supervisor_error,current.release_error].filter(Boolean).map(key=>t(errorKeys[key]));
      if(ready)errors.push(t("managementNativeHint"));
      detail.textContent=errors.join(" · ");detail.hidden=errors.length===0;
      check.disabled=restart.disabled=pending;
      install.setAttribute("aria-disabled",String(!ready));install.tabIndex=ready?0:-1;
      if(ready)install.href=path;else install.removeAttribute("href");
      // The native page may also refresh the App Store if its cached version lags.
      open.hidden=!path||ready||pending;
      if(path&&!pending)open.href=path;else open.removeAttribute("href");
    }
    install?.addEventListener("click",event=>{if(!install.hasAttribute("href"))event.preventDefault()});
    async function runCheck(){
      if(closed||busy||restartLatch||current.operation!=="idle")return;
      busy="check";localError=null;render();
      try{const result=await onCheck();if(!closed&&result&&typeof result==="object")update(result)}
      catch{if(!closed){localError="managementCheckFailed";current=read({installed_version:current.installed_version,app_slug:current.app_slug})}}
      finally{busy=null;render()}
    }
    check?.addEventListener("click",runCheck);
    restart.addEventListener("click",()=>{
      if(closed||busy||restartLatch||current.operation!=="idle"||dialog)return;
      dialog=openDialog({title:()=>t("restart"),content:t("managementRestartConfirm"),locale,language,
        onCancel(){dialog=null},onConfirm:async()=>{
          if(closed||busy||restartLatch||current.operation!=="idle")return false;
          busy="restart";localError=null;render();
          try{
            const result=await onRestart();
            if(result===false)return false;
            if(!closed){
              if(result&&typeof result==="object")update(result);
              restartLatch=current.operation==="restart_unconfirmed"?"restart_unconfirmed":"restart_requested";
            }
          }catch{
            if(!closed)restartLatch="restart_unconfirmed";
          }finally{busy=null;render()}
          dialog=null;return true;
        }});
    });
    target.replaceChildren(root);update(state);
    const unsub=locale?.subscribe(render);
    return Object.freeze({update,setTimeZone(value){if(closed)throw new Error("App Management is destroyed");zone=validZone(value);render()},destroy(){if(closed)return;closed=true;dialog?.close();dialog=null;unsub?.();root.remove();root.replaceChildren()}});
  }

  globalThis.DHLibUI = Object.freeze({VERSION, mount, mountSettings, setTheme, createLocale, createTheme, openEntityPicker, openDevicePicker, openAreaPicker, mountTree, mountTreeTable, mountTable, openDialog, mountActivityBar, mountSplitView, mountExplorer, mountEditorArea, mountToolbar, createTreeExpansionActions, mountActionBar, mountBreadcrumbs, mountWorkbench, copyText, mountCodeViewer, createIcon, mountAppManagement, mountHAFieldStatus});
})();
