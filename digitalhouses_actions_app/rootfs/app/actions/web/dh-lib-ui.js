"use strict";
(() => {
  const VERSION = "0.2.0";
  const themes = new Set(["auto", "light", "dark"]);
  // BEGIN GENERATED LOCALES
  const words = {"en":{"settings":"Settings","refresh":"Refresh data","available":"Available","statuses":"Service status","ok":"OK","error":"Error","warning":"Warning","unknown":"Unknown","disabled":"Disabled","app":"Application","interface":"Interface","config":"Configuration","diagnostics":"Diagnostics","version":"Installed version","latest":"Available version","timezone":"HA timezone","check":"Check version","update":"Install update","restart":"Restart","language":"Language","theme":"Theme","toast":"Notifications","import":"Import JSON","export":"Export JSON","telemetry":"Telemetry","debug":"DEBUG","name":"English","nav":"App sections","home":"Home","overview":"Overview","status":"Status","log":"LOG","ha":"Home Assistant","mqtt":"MQTT","sync":"DH Sync","overall":"Overall status","noServices":"No service data","system":"System","light":"Light","dark":"Dark","pickerTitle":"Select entities","pickerClose":"Close","pickerSearch":"Search name, entity_id or device","pickerArea":"Area","pickerDomain":"Domain","pickerIntegration":"Integration","pickerAvailability":"Availability","pickerAllAreas":"All areas","pickerNoArea":"No area","pickerAllDomains":"All domains","pickerAllIntegrations":"All integrations","pickerNoIntegration":"No integration","pickerAllStates":"All states","pickerAvailable":"Available","pickerUnavailable":"Unavailable","pickerMissing":"Not found","pickerOutside":"Outside filters","pickerUsed":"Assigned to","pickerFound":"Found","pickerNarrow":"Refine filters","pickerEmpty":"No matching entities","pickerSelected":"Selected","pickerCancel":"Cancel","pickerApply":"Apply selection"},"ru":{"settings":"Настройки","refresh":"Обновить данные","available":"Доступна","statuses":"Состояние сервисов","ok":"OK","error":"Ошибка","warning":"Внимание","unknown":"Неизвестно","disabled":"Отключено","app":"Приложение","interface":"Интерфейс","config":"Конфигурация","diagnostics":"Диагностика","version":"Установленная версия","latest":"Доступная версия","timezone":"Часовой пояс HA","check":"Проверить версию","update":"Установить обновление","restart":"Перезапустить","language":"Язык","theme":"Тема","toast":"Уведомления","import":"Импорт JSON","export":"Экспорт JSON","telemetry":"Telemetry","debug":"DEBUG","name":"Русский","nav":"Разделы приложения","home":"Главная","overview":"Обзор","status":"Статус","log":"LOG","ha":"Home Assistant","mqtt":"MQTT","sync":"DH Sync","overall":"Общее состояние","noServices":"Нет данных о сервисах","system":"Системная","light":"Светлая","dark":"Тёмная","pickerTitle":"Выбор сущностей","pickerClose":"Закрыть","pickerSearch":"Имя, entity_id или устройство","pickerArea":"Помещение","pickerDomain":"Домен","pickerIntegration":"Интеграция","pickerAvailability":"Доступность","pickerAllAreas":"Все помещения","pickerNoArea":"Без помещения","pickerAllDomains":"Все домены","pickerAllIntegrations":"Все интеграции","pickerNoIntegration":"Без интеграции","pickerAllStates":"Все состояния","pickerAvailable":"Доступные","pickerUnavailable":"Недоступно","pickerMissing":"Не найдено","pickerOutside":"Вне фильтра","pickerUsed":"Назначено","pickerFound":"Найдено","pickerNarrow":"Уточните фильтры","pickerEmpty":"Нет подходящих сущностей","pickerSelected":"Выбрано","pickerCancel":"Отмена","pickerApply":"Применить выбор"}};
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
  function openEntityPicker({items, values=[], domains, maxSelections=Infinity, areaId,
      locale, language="en", onConfirm, usage={}, renderAction}={}) {
    if (!Array.isArray(items) || !Array.isArray(values) || typeof onConfirm!=="function" ||
        (domains!==undefined && !Array.isArray(domains)) ||
        !(maxSelections===Infinity || Number.isSafeInteger(maxSelections)&&maxSelections>0))
      throw new TypeError("Invalid entity picker options");
    const validEntity=id=>typeof id==="string" && /^[a-z0-9_]+\.[a-z0-9_]+$/.test(id);
    if (values.some(id=>!validEntity(id))) throw new TypeError("Invalid selected entity ID");
    const byId=new Map();
    for (const item of items) {
      if (!validEntity(item?.entity_id) || byId.has(item.entity_id)) throw new TypeError("Invalid or duplicate entity ID");
      byId.set(item.entity_id,{...item,domain:item.entity_id.split(".")[0]});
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
    const d=create("dialog","entity-picker"), head=create("div","picker-head");
    const title=create("h2"), exit=create("button","button","×");
    exit.type="button"; head.append(title,exit);
    const filterRow=create("div","picker-filters"), search=create("input");
    search.type="search";
    const area=create("select"), domain=create("select"), integration=create("select"), availability=create("select");
    filterRow.append(search,area,domain,integration,availability);
    const count=create("div","picker-meta"), rows=create("div","picker-rows");
    count.setAttribute("role","status");
    const footer=create("div","actions"), summary=create("span","picker-meta"), cancel=create("button","button"), confirm=create("button","button dh-lib-ui-primary");
    cancel.type=confirm.type="button"; footer.append(summary,cancel,confirm);
    d.append(head,filterRow,count,rows,footer);
    // Sentinels cannot collide with catalog values: real values are prefixed.
    const all="*", none="-", key=v=>v?"v:"+v:none;
    const initialArea=eligible.some(x=>x.area_id===areaId)&&areaId?key(areaId):all;
    const filters={area:initialArea,domain:all,integration:all,availability:all};
    const names=new Map(eligible.filter(x=>x.area_id).map(x=>[x.area_id,x.area||x.area_id]));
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
      return (filters.area===all||filters.area===key(x.area_id)) &&
        (filters.domain===all||filters.domain===key(x.domain)) &&
        (filters.integration===all||filters.integration===key(x.integration)) &&
        (filters.availability===all||available(x)===(filters.availability==="yes")) &&
        [x.name,x.friendly_name,x.entity_id,x.area,x.device_name,x.integration].filter(Boolean)
          .join(" ").toLocaleLowerCase(lang()).includes(search.value.trim().toLocaleLowerCase(lang()));
    }
    function refresh(){
      const focused=document.activeElement, focusId=focused?.getAttribute?.("data-dh-lib-ui-entity");
      const scroll=rows.scrollTop;
      const found=eligible.filter(matches), ids=new Set(found.map(x=>x.entity_id));
      const visible=[...chosen].map(id=>byId.get(id)||{entity_id:id,missing:true});
      const rest=found.filter(x=>!chosen.has(x.entity_id)).sort((a,b)=>sort(a.name||a.friendly_name||a.entity_id,b.name||b.friendly_name||b.entity_id)||sort(a.entity_id,b.entity_id));
      visible.push(...rest.slice(0,150));
      rows.replaceChildren();count.textContent=t("pickerFound")+": "+found.length+(rest.length>150?" · "+t("pickerNarrow"):"");
      let restore;
      for(const x of visible){
        const id=x.entity_id, selected=chosen.has(id);
        const line=create("div","picker-line"), button=create("button","picker-result");
        button.type="button";button.setAttribute("aria-pressed",String(selected));button.setAttribute("data-dh-lib-ui-entity",id);
        button.disabled=!selected&&(x.missing||chosen.size>=maxSelections&&maxSelections!==1);
        const info=create("span","picker-info");
        info.append(create("strong",null,x.name||x.friendly_name||id),create("small",null,id));
        const details=[x.area,x.device_name,x.integration].filter(Boolean).join(" · ");
        if(details)info.append(create("small",null,details));
        if(Array.isArray(usage[id])&&usage[id].length)info.append(create("small",null,t("pickerUsed")+": "+usage[id].join(", ")));
        if(selected&&!ids.has(id)&&!x.missing)info.append(create("small",null,t("pickerOutside")));
        button.append(create("span",null,selected?"☑":"☐"),info,create("small","picker-state",x.missing?t("pickerMissing"):available(x)?x.state:t("pickerUnavailable")));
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
      if(!visible.length)rows.append(create("p","picker-meta",t("pickerEmpty")));
      summary.textContent=t("pickerSelected")+": "+chosen.size+(maxSelections===Infinity?"":" / "+maxSelections);
      confirm.disabled=chosen.size>maxSelections;
      if(restore&&!restore.disabled)restore.focus({preventScroll:true});
      rows.scrollTop=scroll;
    }
    function relabel(){
      d.setAttribute("aria-label",t("pickerTitle")); title.textContent=t("pickerTitle");
      exit.setAttribute("aria-label",t("pickerClose")); search.placeholder=t("pickerSearch");search.setAttribute("aria-label",t("pickerSearch"));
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
    exit.addEventListener("click",close);cancel.addEventListener("click",close);
    confirm.addEventListener("click",()=>{if(chosen.size>maxSelections)return;const result=[...chosen];close();onConfirm(result)});
    d.addEventListener("cancel",e=>{e.preventDefault();close()});
    d.addEventListener("close",close);
    try {
      relabel();document.body.append(d);d.showModal();search.focus();
      unsubscribe=locale?.subscribe(relabel);
    } catch(e){close();throw e}
    return Object.freeze({close});
  }
  globalThis.DHLibUI = Object.freeze({VERSION, mount, mountSettings, setTheme, createLocale, createTheme, openEntityPicker});
})();
