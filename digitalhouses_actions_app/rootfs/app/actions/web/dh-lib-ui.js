"use strict";
(() => {
  const VERSION = "0.4.0";
  const themes = new Set(["auto", "light", "dark"]);
  // BEGIN GENERATED LOCALES
  const words = {"en":{"settings":"Settings","refresh":"Refresh data","available":"Available","statuses":"Service status","ok":"OK","error":"Error","warning":"Warning","unknown":"Unknown","disabled":"Disabled","app":"Application","interface":"Interface","config":"Configuration","diagnostics":"Diagnostics","version":"Installed version","latest":"Available version","timezone":"HA timezone","check":"Check version","update":"Install update","restart":"Restart","language":"Language","theme":"Theme","toast":"Notifications","import":"Import JSON","export":"Export JSON","telemetry":"Telemetry","debug":"DEBUG","name":"English","nav":"App sections","home":"Home","overview":"Overview","status":"Status","log":"LOG","ha":"Home Assistant","mqtt":"MQTT","sync":"DH Sync","overall":"Overall status","noServices":"No service data","system":"System","light":"Light","dark":"Dark","pickerTitle":"Select entities","pickerClose":"Close","pickerSearch":"Search name, entity_id or device","pickerArea":"Area","pickerDomain":"Domain","pickerIntegration":"Integration","pickerAvailability":"Availability","pickerAllAreas":"All areas","pickerNoArea":"No area","pickerAllDomains":"All domains","pickerAllIntegrations":"All integrations","pickerNoIntegration":"No integration","pickerAllStates":"All states","pickerAvailable":"Available","pickerUnavailable":"Unavailable","pickerMissing":"Not found","pickerOutside":"Outside filters","pickerUsed":"Assigned to","pickerFound":"Found","pickerNarrow":"Refine filters","pickerEmpty":"No matching entities","pickerSelected":"Selected","pickerCancel":"Cancel","pickerApply":"Apply selection","pickerDeviceTitle":"Select devices","pickerAreaTitle":"Select areas","pickerDeviceSearch":"Search name, device ID, manufacturer or model","pickerAreaSearch":"Search area name or ID","pickerDeviceEmpty":"No matching devices","pickerAreaEmpty":"No matching areas","pickerShowOther":"Show other entities","pickerInvalidSelection":"Invalid selection","treeLabel":"Tree","treeExpand":"Expand","treeCollapse":"Collapse","treeActions":"Actions"},"ru":{"settings":"Настройки","refresh":"Обновить данные","available":"Доступна","statuses":"Состояние сервисов","ok":"OK","error":"Ошибка","warning":"Внимание","unknown":"Неизвестно","disabled":"Отключено","app":"Приложение","interface":"Интерфейс","config":"Конфигурация","diagnostics":"Диагностика","version":"Установленная версия","latest":"Доступная версия","timezone":"Часовой пояс HA","check":"Проверить версию","update":"Установить обновление","restart":"Перезапустить","language":"Язык","theme":"Тема","toast":"Уведомления","import":"Импорт JSON","export":"Экспорт JSON","telemetry":"Telemetry","debug":"DEBUG","name":"Русский","nav":"Разделы приложения","home":"Главная","overview":"Обзор","status":"Статус","log":"LOG","ha":"Home Assistant","mqtt":"MQTT","sync":"DH Sync","overall":"Общее состояние","noServices":"Нет данных о сервисах","system":"Системная","light":"Светлая","dark":"Тёмная","pickerTitle":"Выбор сущностей","pickerClose":"Закрыть","pickerSearch":"Имя, entity_id или устройство","pickerArea":"Помещение","pickerDomain":"Домен","pickerIntegration":"Интеграция","pickerAvailability":"Доступность","pickerAllAreas":"Все помещения","pickerNoArea":"Без помещения","pickerAllDomains":"Все домены","pickerAllIntegrations":"Все интеграции","pickerNoIntegration":"Без интеграции","pickerAllStates":"Все состояния","pickerAvailable":"Доступные","pickerUnavailable":"Недоступно","pickerMissing":"Не найдено","pickerOutside":"Вне фильтра","pickerUsed":"Назначено","pickerFound":"Найдено","pickerNarrow":"Уточните фильтры","pickerEmpty":"Нет подходящих сущностей","pickerSelected":"Выбрано","pickerCancel":"Отмена","pickerApply":"Применить выбор","pickerDeviceTitle":"Выбор устройств","pickerAreaTitle":"Выбор помещений","pickerDeviceSearch":"Имя, ID устройства, производитель или модель","pickerAreaSearch":"Название или ID помещения","pickerDeviceEmpty":"Нет подходящих устройств","pickerAreaEmpty":"Нет подходящих помещений","pickerShowOther":"Показать другие сущности","pickerInvalidSelection":"Недопустимый выбор","treeLabel":"Дерево","treeExpand":"Раскрыть","treeCollapse":"Свернуть","treeActions":"Действия"}};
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
  function mount({target, title, version, availableVersion, iconHref, items, active, language = "en", locale, theme, onNavigate, statuses = {}, statusTarget, onRefresh}) {
    if (!target || typeof target.replaceChildren !== "function" || !Array.isArray(items) ||
        typeof title !== "string" || !title.trim()) throw new TypeError("Invalid shell options");
    const doc = target.ownerDocument;
    const t = translator(locale,language);
    if (onRefresh !== undefined && typeof onRefresh !== "function") throw new TypeError("Invalid refresh callback");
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
    header.append(heading,nav);
    const statusEntry=entries.get("status");
    const dot=create("span","dh-lib-ui-status-dot");
    statusEntry.append(dot);
    const panel=create("section","dh-lib-ui-status-panel");
    const statusList=create("div","dh-lib-ui-settings");
    const empty=create("p","dh-lib-ui-status-empty");
    panel.append(statusList,empty);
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
    const refresh=onRefresh && create("button","dh-lib-ui-nav-item dh-lib-ui-refresh","⟳");
    if(refresh){refresh.type="button";refresh.addEventListener("click",onRefresh);nav.append(refresh)}
    let snapshot={};
    function setStatuses(values){
      validateStatuses(values);snapshot={...values};
      for(const id of serviceOrder){
        const {node,name,state,details}=statusNodes.get(id),value=values[id],kind=statusState(value);
        node.hidden=value===undefined;name.textContent=t(id);
        if(value===undefined)continue;
        node.setAttribute("data-dh-lib-ui-state",kind);state.textContent=t(kind);
        details.replaceChildren(...(value.details??[]).map(detail=>{
          const row=create("div","dh-lib-ui-settings-row");
          row.append(create("span","dh-lib-ui-settings-label",detail.label),create("span","dh-lib-ui-settings-value",detail.value));return row;
        }));
      }
      const kind=overall(values);
      dot.setAttribute("data-dh-lib-ui-state",kind);
      statusEntry.setAttribute("aria-label",t("status")+" · "+t(kind));statusEntry.title=t("overall")+": "+t(kind);
      statusEntry.hidden=!statusTarget && Object.keys(values).length===0;
      empty.hidden=Object.keys(values).length!==0;empty.textContent=t("noServices");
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
      setVersion(installed,availableValue);setStatuses(snapshot);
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
      setRefreshDisabled(value) { if (refresh) refresh.disabled = Boolean(value); },
      destroy() { unsubscribe?.();unsubscribeTheme?.();panel.remove();header.remove(); }
    });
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
  function mountTree({target,nodes,locale,language="en",selectedId=null,expandedIds=[],
      onSelect,getActions,renderIcon}={}) {
    if(!target||typeof target.replaceChildren!=="function"||
       [onSelect,getActions,renderIcon].some(fn=>fn!==undefined&&typeof fn!=="function"))
      throw new TypeError("Invalid Tree options");
    const t=translator(locale,language), doc=target.ownerDocument;
    const make=(tag,cls)=>{const el=doc.createElement(tag);el.className="dh-lib-ui-tree"+(cls?"-"+cls:"");return el};
    const put=(el,value)=>{value=value??"";if(el.textContent!==value)el.textContent=value};
    const idValid=id=>typeof id==="string"&&id.trim().length>0;
    function idsOf(ids){
      if(!Array.isArray(ids)||ids.some(id=>!idValid(id)))throw new TypeError("Invalid Tree IDs");
      return new Set(ids);
    }
    const tones=new Set(["ok","success","warning","error","unknown","disabled"]);
    function readNodes(list){
      const map=new Map(), order=[];
      function visit(items,parent,depth){
        if(!Array.isArray(items))throw new TypeError("Tree nodes must be arrays");
        items.forEach((node,i)=>{
          if(!node||!idValid(node.id)||map.has(node.id)||typeof node.label!=="string"||
             ["icon","description","value","tooltip"].some(k=>node[k]!==undefined&&typeof node[k]!=="string")||
             ["selectable","highlight"].some(k=>node[k]!==undefined&&typeof node[k]!=="boolean")||
             (node.status!==undefined&&(!node.status||!tones.has(node.status.tone)||typeof node.status.label!=="string")))
            throw new TypeError("Invalid or duplicate Tree node");
          const children=node.children===undefined?[]:node.children;
          if(!Array.isArray(children))throw new TypeError("Invalid Tree children");
          const n={node,parent,depth,pos:i+1,size:items.length,children:children.map(x=>x?.id)};
          map.set(node.id,n);order.push(node.id);visit(children,node.id,depth+1);
        });
      }
      visit(list,null,1);return {map,order};
    }
    let model=readNodes(nodes), expanded=idsOf(expandedIds), selected=selectedId, focusId=null;
    if(selected!==null&&!idValid(selected))throw new TypeError("Invalid Tree selection");
    const root=make("div");root.setAttribute("role","tree");
    root.tabIndex=-1;
    const records=new Map();let visible=[],menu=null,destroyed=false;
    const relabel=()=>root.setAttribute("aria-label",t("treeLabel"));
    function actionsFor(id){
      const actions=getActions?.(id)??[];
      if(!Array.isArray(actions)||actions.some(a=>!a||(!a.separator&&
          (typeof a.label!=="string"||typeof a.run!=="function"))))
        throw new TypeError("Invalid Tree actions");
      return actions;
    }
    function focus(id){
      if(!visible.includes(id))return false;
      focusId=id;
      for(const key of visible)records.get(key).row.tabIndex=key===id?0:-1;
      records.get(id).row.focus({preventScroll:true});
      return true;
    }
    function closeMenu(restore=true){
      if(!menu)return;
      const old=menu;menu=null;old.el.remove();
      doc.removeEventListener("pointerdown",old.outside,true);
      doc.defaultView.removeEventListener("resize",old.resize);
      if(restore)focus(old.id);
    }
    function openMenu(id,event){
      const actions=actionsFor(id);
      if(!actions.some(a=>!a.separator))return;
      closeMenu(false);
      const el=make("div","menu");el.setAttribute("role","menu");el.setAttribute("aria-label",t("treeActions"));
      const buttons=[];
      actions.forEach((a,index)=>{
        if(a.separator){const sep=make("div","separator");sep.setAttribute("role","separator");el.append(sep);return}
        const b=make("button","action");b.type="button";b.setAttribute("role","menuitem");b.tabIndex=-1;
        put(b,a.label);b.disabled=!!a.disabled;
        if(a.destructive)b.setAttribute("data-destructive","true");
        b.addEventListener("click",()=>{
          // Re-evaluate current App permissions/actions; do not run stale closures.
          const current=actionsFor(id)[index];closeMenu();
          if(current&&!current.separator&&!current.disabled&&current.label===a.label&&model.map.has(id))current.run();
        });
        buttons.push(b);el.append(b);
      });
      const enabled=buttons.filter(b=>!b.disabled);
      el.addEventListener("keydown",e=>{
        const i=enabled.indexOf(doc.activeElement);
        if(e.key==="Escape"||e.key==="Tab"){closeMenu();if(e.key==="Escape")e.preventDefault();return}
        let next;
        if(e.key==="ArrowDown")next=enabled[(i+1)%enabled.length];
        if(e.key==="ArrowUp")next=enabled[(i-1+enabled.length)%enabled.length];
        if(e.key==="Home")next=enabled[0];
        if(e.key==="End")next=enabled.at(-1);
        if(next){e.preventDefault();next.focus()}
      });
      doc.body.append(el);
      const rect=records.get(id).row.getBoundingClientRect(), win=doc.defaultView;
      const x=event?.type==="contextmenu"&&event.clientX?event.clientX:rect.right;
      const y=event?.type==="contextmenu"&&event.clientY?event.clientY:rect.bottom;
      el.style.left=Math.max(4,Math.min(x,win.innerWidth-el.offsetWidth-4))+"px";
      el.style.top=Math.max(4,Math.min(y,win.innerHeight-el.offsetHeight-4))+"px";
      const outside=e=>{if(!el.contains(e.target))closeMenu(false)};
      const resize=()=>closeMenu();
      menu={el,id,outside,resize};
      doc.addEventListener("pointerdown",outside,true);win.addEventListener("resize",resize);
      if(enabled.length)enabled[0].focus();else{el.tabIndex=-1;el.focus()}
    }
    function toggle(id){
      if(!model.map.get(id)?.children.length)return;
      if(expanded.has(id))expanded.delete(id);else expanded.add(id);
      render();
    }
    function select(id){
      if(model.map.get(id)?.node.selectable!==false)onSelect?.(id);
    }
    function createRow(id){
      const row=make("div","row"), disclosure=make("button","toggle"), icon=make("span","icon"),
            info=make("span","info"), label=make("span","label"), description=make("span","description"),
            value=make("span","value"), status=make("span","status"), more=make("button","more");
      row.setAttribute("role","treeitem");row.setAttribute("data-dh-lib-ui-tree-id",id);
      disclosure.type=more.type="button";disclosure.tabIndex=more.tabIndex=-1;
      put(more,"⋯");icon.setAttribute("aria-hidden","true");
      info.append(label,description);row.append(disclosure,icon,info,value,status,more);
      row.addEventListener("focus",()=>{focusId=id;for(const key of visible)records.get(key).row.tabIndex=key===id?0:-1});
      row.addEventListener("click",e=>{if(e.target===disclosure||e.target===more)return;focus(id);select(id)});
      disclosure.addEventListener("click",e=>{e.stopPropagation();focus(id);toggle(id)});
      more.addEventListener("click",e=>{e.stopPropagation();focus(id);openMenu(id,e)});
      row.addEventListener("contextmenu",e=>{if(!actionsFor(id).some(a=>!a.separator))return;e.preventDefault();focus(id);openMenu(id,e)});
      row.addEventListener("keydown",e=>{
        if(e.target!==row)return;
        const i=visible.indexOf(id), n=model.map.get(id);let next;
        switch(e.key){
          case "ArrowDown":next=visible[i+1];break;
          case "ArrowUp":next=visible[i-1];break;
          case "Home":next=visible[0];break;
          case "End":next=visible.at(-1);break;
          case "ArrowRight":
            if(n.children.length&&!expanded.has(id))toggle(id);else next=n.children[0];break;
          case "ArrowLeft":
            if(n.children.length&&expanded.has(id))toggle(id);else next=n.parent;break;
          case "Enter":case " ":select(id);break;
          case "ContextMenu":openMenu(id,e);break;
          case "F10":if(!e.shiftKey)return;openMenu(id,e);break;
          default:return;
        }
        e.preventDefault();if(next&&focus(next))records.get(next).row.scrollIntoView({block:"nearest",inline:"nearest"});
      });
      return {row,disclosure,icon,info,label,description,value,status,more};
    }
    function render(){
      const before=doc.activeElement, hadFocus=root.contains(before);
      const menuHadFocus=!!menu&&menu.el.contains(before);
      const oldFocus=focusId, priorVisible=visible;
      // Keep every row by occurrence ID; no remount on telemetry snapshots.
      expanded=new Set([...expanded].filter(id=>model.map.get(id)?.children.length));
      if(!model.map.has(selected))selected=null;
      if(menu&&(!model.map.has(menu.id)))closeMenu(false);
      const shown=new Set();visible=[];
      for(const id of model.order){
        const n=model.map.get(id), isVisible=n.parent===null||(shown.has(n.parent)&&expanded.has(n.parent));
        if(isVisible){shown.add(id);visible.push(id)}
      }
      if(menu&&!shown.has(menu.id))closeMenu(false);
      for(const [id,r] of records)if(!model.map.has(id)){r.row.remove();records.delete(id)}
      let cursor=root.firstChild;
      for(const id of model.order){
        const n=model.map.get(id), x=n.node;
        let r=records.get(id);if(!r){r=createRow(id);records.set(id,r)}
        if(r.row!==cursor)root.insertBefore(r.row,cursor);else cursor=cursor.nextSibling;
        r.row.hidden=!shown.has(id);
        r.row.style.setProperty("--dh-tree-indent",Math.min(n.depth-1,8)*12+"px");
        r.row.setAttribute("aria-level",String(n.depth));r.row.setAttribute("aria-posinset",String(n.pos));r.row.setAttribute("aria-setsize",String(n.size));
        if(x.selectable===false)r.row.removeAttribute("aria-selected");else r.row.setAttribute("aria-selected",String(selected===id));
        r.row.setAttribute("data-highlight",String(x.highlight===true));
        r.row.setAttribute("data-selectable",String(x.selectable!==false));
        if(n.children.length)r.row.setAttribute("aria-expanded",String(expanded.has(id)));else r.row.removeAttribute("aria-expanded");
        r.disclosure.style.visibility=n.children.length?"visible":"hidden";
        r.disclosure.disabled=!n.children.length;
        put(r.disclosure,expanded.has(id)?"⌄":"›");
        r.disclosure.setAttribute("aria-label",t(expanded.has(id)?"treeCollapse":"treeExpand"));
        put(r.label,x.label);put(r.description,x.description);r.description.hidden=!x.description;
        put(r.value,x.value);r.value.hidden=x.value===undefined||x.value==="";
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
      if((hadFocus||(menuHadFocus&&!menu))&&(!root.contains(doc.activeElement)||!shown.has(oldFocus))){if(focusId!==null)focus(focusId);else root.focus({preventScroll:true})}
    }
    function ensureLive(){if(destroyed)throw new Error("Tree is destroyed")}
    relabel();render();target.replaceChildren(root);
    const unsubscribe=locale?.subscribe(()=>{closeMenu();relabel();render()});
    return Object.freeze({
      update(options={}){
        ensureLive();
        const next=Object.hasOwn(options,"nodes")?readNodes(options.nodes):model;
        const selection=Object.hasOwn(options,"selectedId")?options.selectedId:selected;
        if(selection!==null&&!idValid(selection))throw new TypeError("Invalid Tree selection");
        model=next;selected=selection;render();
      },
      getExpandedIds(){ensureLive();return [...expanded]},
      setExpandedIds(ids){ensureLive();expanded=idsOf(ids);render()},
      reveal(id){
        ensureLive();if(!model.map.has(id))return false;
        for(let parent=model.map.get(id).parent;parent!==null;parent=model.map.get(parent).parent)expanded.add(parent);
        render();return true;
      },
      destroy(){if(destroyed)return;destroyed=true;closeMenu(false);unsubscribe?.();root.remove();records.clear()}
    });
  }
  globalThis.DHLibUI = Object.freeze({VERSION, mount, mountSettings, setTheme, createLocale, createTheme, openEntityPicker, openDevicePicker, openAreaPicker, mountTree});
})();
