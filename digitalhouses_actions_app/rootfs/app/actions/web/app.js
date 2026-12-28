"use strict";
let model, editing=null, draft=null, dirty=false, busy=false, section="keys";
let keyEditorView=null,sensorEditorTarget=null;
let parametersBusy=false, parametersError="",intervalDraft=null,cctStepDraft=null;
let lightsDraft=null,lightsRevision=null,lightsBusy=false,lightsError="",lightingView=null;
const main=document.querySelector("#main"), notice=document.querySelector("#notice"), scan=document.querySelector("#scan");
function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n}
const pickerLocale=DHLibUI.createLocale({product:"digitalhouses_actions_app",haLanguage:document.documentElement.lang,languages:["ru","en"]});
const pickerTheme=DHLibUI.createTheme({product:"digitalhouses_actions_app"});
function pickerText(ru,en){return pickerLocale.language==="ru"?ru:en}
let workbench=null, shell=null, editorArea=null, explorerArea=null, editorActions=null, breadcrumbs=null, management=null, saving=false, refreshBusy=false;
const sectionLabels={keys:["Клавиши","Keys"],sensors:["Датчики","Sensors"],schedules:["Расписания","Schedules"],lights:["Освещение","Lighting"],parameters:["Настройки","Settings"]};
const sectionLabel=id=>pickerText(...sectionLabels[id]);
function draftProtected(){return saving||lightsBusy||parametersBusy||busy}
function allowDiscard(){
  return !draftProtected()&&(!(dirty||(intervalDraft!==null||cctStepDraft!==null))||confirm(pickerText("Отменить несохранённые изменения?","Discard unsaved changes?")));
}
function clearDraft(){
  closeAssignmentPicker();editing=null;draft=null;keyEditorView=null;sensorEditorTarget=null;dirty=false;lightsDraft=null;lightsError="";lightingView=null;intervalDraft=null;cctStepDraft=null;
}
function clearEditorChrome(){
  editorActions?.destroy();editorActions=null;
  breadcrumbs?.update([{id:"section",label:()=>sectionLabel(section)}]);
}
function editorChrome(title,extra=[],path=[],objectId="object"){
  editorActions?.destroy();
  breadcrumbs?.update([{id:"section",label:()=>sectionLabel(section)},{id:objectId,label:title},...path]);
  editorActions=DHLibUI.mountActionBar({target:editorArea.actions,locale:pickerLocale,items:[
    ...extra,{id:"cancel",label:()=>pickerText("Отменить","Cancel"),onClick:goBack},
    {id:"save",label:()=>pickerText("Сохранить","Save"),primary:true,disabled:saving,onClick:save}]});
}
function updateShell(){
  if(!model||!shell)return;
  shell.setVersion(model.version);
  shell.setStatuses({mqtt:model.mqtt_status==="connected"?"ok":model.mqtt_status==="disconnected"||model.mqtt_status==="failed"?"error":"unknown",
    ha:model.sensor_runtime_ready?"ok":"unknown",telemetry:model.telemetry_status==="ok"?"ok":model.telemetry_status==="warning"?"warning":model.telemetry_status==="disabled"?"disabled":"unknown"});
  shell.setRefreshDisabled(refreshBusy||model.refresh_state==="updating");
  if(management){
    management.update(model.app_management??{installed_version:model.version,operation:"idle"});
    management.setTimeZone(model.ha_timezone);
  }
}
let assignmentPicker=null;
function closeAssignmentPicker(){assignmentPicker?.close();assignmentPicker=null}
const assignmentDomains=["light","switch","cover","climate","media_player"];
function openAssignmentPicker({items,values=[],domains=assignmentDomains,areaId,areaHint,usage={},onConfirm,renderAction}){
  closeAssignmentPicker();
  const eligible=items.filter(t=>domains.includes(t.entity_id.split(".")[0])&&(!/^(cover|climate|media_player)\./.test(t.entity_id)||t.operations?.length));
  const areaOf=t=>t.area_id||(t.area&&t.area!=="Без комнаты"?t.area:null);
  const catalog=eligible.map(t=>({entity_id:t.entity_id,name:t.name,area_id:areaOf(t),area:areaOf(t)?t.area:undefined,device_name:t.device_name,integration:t.integration,state:liveStates[t.entity_id]??t.state}));
  const resolvedArea=areaId||(areaHint?catalog.find(t=>t.area_id&&t.area?.toLocaleLowerCase()===areaHint.toLocaleLowerCase())?.area_id:undefined);
  assignmentPicker=DHLibUI.openEntityPicker({items:catalog,values,domains,areaId:resolvedArea,usage,maxSelections:16,locale:pickerLocale,renderAction,
    onConfirm:ids=>{assignmentPicker=null;onConfirm(ids)}});
}
function pickerTestAction(item){
  if(item.missing)return null;
  const id=item.entity_id,t=model.targets.find(t=>t.entity_id===id);
  if(!t)return null;
  const wrap=el("span",undefined,"assignment-picker-action"),ico=targetIcon(t,id);
  ico.title=pickerText(ico.title,id.split(".")[0]);ico.setAttribute("aria-label",ico.title);
  markIcon(ico,liveStates[id]??t.state);wrap.append(ico);
  const test=lightTestControl(t,id);if(test){wrap.append(test);updateTestControl(test,true)}
  return wrap;
}
function button(text,fn,cls){const n=el("button",text,cls);n.onclick=fn;return n}
function icon(t,id){
  if(id.startsWith("media_player."))return ["media","plain","Медиаплеер"];
  if(id.startsWith("climate."))return ["climate","plain","Климат"];
  if(id.startsWith("cover."))return ["cover","plain","Шторы"];
  if(id.startsWith("binary_sensor."))return ["window","plain","Датчик окна"];
  if(id.startsWith("switch."))return ["switch","plain","Реле"];
  if(t?.group)return ["group","cct","Группа Zigbee2MQTT"];
  if(t?.rgb)return ["rgb","rgb",t.cct?"RGB + CCT":"RGB"];
  if(t?.cct)return ["cct","cct","CCT"];
  if(t?.brightness)return ["dimmer","cct","Диммируемый"];
  return ["bulb","plain","ON/OFF"];
}
function targetIcon(t,id){
  const [kind,cls,title]=icon(t,id),n=el("span",undefined,"target-icon "+cls);
  n.title=title;n.setAttribute("aria-label",title);
  const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg");
  svg.setAttribute("viewBox","0 0 24 24");svg.setAttribute("aria-hidden","true");
  const path=d=>{const p=document.createElementNS(ns,"path");p.setAttribute("d",d);svg.append(p)};
  const circle=(cx,cy,r,fill)=>{const c=document.createElementNS(ns,"circle");c.setAttribute("cx",cx);c.setAttribute("cy",cy);c.setAttribute("r",r);if(fill){c.setAttribute("fill",fill);c.setAttribute("stroke","none")}svg.append(c)};
  if(id.startsWith("light.")){
    // A single familiar bulb silhouette for all light capabilities.
    // RGB/CCT/dimmer/group metadata remains available in the tooltip.
    n.classList.add("standard-bulb");
    path("M12 2a7 7 0 0 0-7 7c0 2.38 1.19 4.47 3 5.74V17a1 1 0 0 0 1 1h6a1 1 0 0 0 1-1v-2.26A7 7 0 0 0 12 2zm0 2a5 5 0 0 1 5 5c0 2-1.17 3.72-2.86 4.5L14 13.56V16h-4v-2.44l-.14-.06A5 5 0 0 1 12 4zM9 20v1a1 1 0 0 0 1 1h4a1 1 0 0 0 1-1v-1z");
  }
  else if(kind==="media"){path("M6 3h12v18H6Z");circle(12,8,1.5);circle(12,15,3)}
  else if(kind==="climate"){path("M10 14V5a2 2 0 0 1 4 0v9a4 4 0 1 1-4 0ZM12 9v8");circle(12,18,1.5)}
  else if(kind==="cover"){path("M3 3h18M5 4v16h14V4M9 4v16M15 4v16")}
  else if(kind==="window"){path("M4 3h16v18H4ZM12 3v18M4 12h16")}
  else if(kind==="switch"){path("M7 7h10a5 5 0 0 1 0 10H7A5 5 0 0 1 7 7Z");circle(7,12,2.5)}
  else{path("M9 18h6m-5 3h4M9 15c0-2-4-4-4-8a7 7 0 0 1 14 0c0 4-4 6-4 8Z")}
  n.append(svg);return n;
}

function knownState(state){return typeof state==="string"&&!["unknown","unavailable",""].includes(state)}
function targetLabel(id,t){return t?.name&&t.name!==id?id+" - "+t.name:id}

async function api(path,data,raw=false){const r=await fetch("api/"+path,data===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:raw?data:JSON.stringify(data)});const v=await r.json();if(!r.ok)throw Error(v.error||"Ошибка");return v}
async function load(){try{model=await api("state");updateShell();document.querySelector("#summary").textContent=section==="lights"?document.querySelector("#summary").textContent:section==="parameters"?"Параметры":section==="schedules"?"Расписания ("+(model.schedules||[]).length+")":section==="sensors"?"Датчики ("+(model.sensors||[]).length+")":"Клавиши · устройства ("+model.devices.length+") · Сети Z2M ("+new Set(model.devices.map(d=>d.network).filter(n=>n!=="—")).size+")";notice.classList.toggle("error",!!model.scan.error);scan.disabled=model.scan.state==="updating"||busy;scan.textContent=model.scan.state==="updating"?"Сканирование…":"⟳ Сканировать";if(!editing)renderList();else {updateTree();refreshSensitivityPanel();}if(!editing&&!busy){if(model.scan.error)notice.textContent=model.scan.error;else if(model.scan.state==="updating")notice.textContent="Сканирование…";else if(model.report){const p=model.report.problems||[];notice.textContent="Последний Scan: "+(model.report.scanned??0)+" устройств · "+p.length+" проблем";notice.title=p.map(x=>x.name+": "+x.reason).join("\n")}}}catch(e){notice.textContent=e.message}}
const keyNames={main:"Основная",left:"Левая",right:"Правая",center:"Центральная"};
const modeNames={"":"Не настроена",control_relay:"Физическая",decoupled:"Логическая","decoupled/ON":"Логическая · ON","decoupled/OFF":"Логическая · OFF"};
const logicalPolicy=p=>["decoupled","decoupled/ON","decoupled/OFF"].includes(p);
function actionAllowed(d,action){
  if(!Object.keys(d.key_modes||{}).length)return d.actions.includes(action);
  const keys=d.key_actions?.[action]||[];
  return keys.length>0&&keys.every(k=>logicalPolicy(d.keep_mode?.[k]));
}
function physicalAction(d,action){
  return (d.key_actions?.[action]||[]).some(k=>d.keep_mode?.[k]==="control_relay");
}
function selectOptions(choices,value,label){
  const select=el("select");
  select.setAttribute("aria-label",label);
  for(const [v,name] of choices){const option=el("option",name);option.value=v;option.disabled=v==="";select.append(option)}
  select.value=value;return select;
}
function formatDuration(seconds){
  return String(Math.floor(seconds/60)).padStart(2,"0")+":"+String(seconds%60).padStart(2,"0");
}
function parseDuration(value,minimum){
  if(value==="")return undefined;
  const match=/^\d{1,4}:\d{2}$/.exec(value);
  if(!match)throw Error("Введите минуты и секунды в формате MM:SS");
  const [m,s]=value.split(":").map(Number),total=m*60+s;
  if(s>59||total<minimum||total>86400)throw Error("Допустимо от "+formatDuration(minimum)+" до 1440:00");
  return total;
}
function durationControl(title,value,minimum,onChange){
  const box=el("div",undefined,"duration-control"),caption=el("label",title,"duration-caption");
  const field=el("input");field.type="text";field.placeholder="00:00";field.value=value==null?"":formatDuration(value);
  field.maxLength=7;field.autocomplete="off";field.spellcheck=false;
  field.setAttribute("aria-label",title+" (MM:SS)");
  const error=el("span","","duration-error problem");
  const status=el("span",value==null?"Отключён":"","duration-status muted");
  caption.append(field);
  function changed(){
    update();
    try{
      const total=parseDuration(field.value,minimum);
      field.setCustomValidity("");error.textContent="";
      status.textContent=total===undefined?"Отключён":"";
      onChange(total);
    }catch(e){
      status.textContent="";error.textContent=e.message;field.setCustomValidity(e.message);
    }
  }
  field.oninput=changed;
  field.onblur=()=>{try{const total=parseDuration(field.value,minimum);if(total!==undefined)field.value=formatDuration(total)}catch(_){}};
  const clear=button("×",()=>{field.value="";changed()},"duration-clear");
  clear.type="button";clear.title="Отключить таймер";clear.setAttribute("aria-label","Отключить таймер");
  box.append(caption,clear,status,error);
  return box;
}
function modeControls(onlyKey=null){
  const panel=el("div",undefined,"key-modes");
  for(const key of Object.keys(draft.key_modes||{})){
    if(onlyKey!==null&&key!==onlyKey)continue;
    const row=el("div",undefined,"key-mode");
    const policy=draft.keep_mode?.[key]||"";
    const select=selectOptions([["","Выберите тип"],["control_relay","Физическая"],["decoupled","Логическая"]],
      logicalPolicy(policy)?"decoupled":policy,"Тип клавиши "+(keyNames[key]||key));
    select.onchange=()=>{
      draft.keep_mode??={};
      draft.keep_mode[key]=select.value;
      if(select.value!=="control_relay"&&draft.relay_timers)delete draft.relay_timers[key];
      draft.enabled=true;update();renderEdit();
    };
    row.append(el("strong",keyNames[key]||key),select);
    if(logicalPolicy(policy)){
      const hold=selectOptions([["","Выберите ON/OFF"],["ON","ON"],["OFF","OFF"]],
        policy.includes("/")?policy.split("/")[1]:"","Удерживать реле "+(keyNames[key]||key));
      hold.onchange=()=>{draft.keep_mode[key]="decoupled/"+hold.value;update();renderEdit()};
      const label=el("label");label.append(document.createTextNode("Удерживать"),hold);row.append(label);
    }
    if(policy==="control_relay"){
      row.append(durationControl("Авто-OFF после включения",draft.relay_timers?.[key],1,total=>{
        draft.relay_timers??={};
        if(total===undefined)delete draft.relay_timers[key];else draft.relay_timers[key]=total;
      }));
    }
    panel.append(row);
  }
  return panel;
}
function deviceTitle(d){return d.ha_name&&d.ha_name!==d.name?d.name+" - "+d.ha_name:d.name}
const lightingFields={brightness:["Яркость","Brightness"],cct:["Температура","Temperature"],rgb:["Цвет","Color"]};
const lightingModes={day_night:["День / Ночь","Day / Night"],adaptive:["Солнце","Sun"],fixed:["Фиксированное","Fixed"]};
const fieldLabel=f=>pickerText(...lightingFields[f]), modeLabel=m=>pickerText(...lightingModes[m]);
const fieldModes=f=>f==="cct"?["day_night","adaptive","fixed"]:["day_night","fixed"];
const lightTarget=id=>model.targets.find(t=>t.entity_id===id);
const lightArea=t=>t?.area_id||t?.area||"";
const lightAreaName=t=>t?.area||pickerText("Без комнаты","No area");
function lightingPolicy(row,t){
  if(!row)return {};
  if(!Object.hasOwn(row,"day_night"))return structuredClone(row);
  const result={};
  if(row.day_night&&(!t||t.brightness))result.brightness={mode:"day_night"};
  if(row.adaptive)result.cct={mode:"adaptive"};
  else if(row.day_night&&row.color_source)result[row.color_source]={mode:"day_night"};
  return result;
}
function lightingValue(f,value){
  if(value==null)return "—";
  if(f==="brightness")return value+"%";
  if(f==="cct")return value+" K";
  return "#"+value.map(v=>Number(v).toString(16).padStart(2,"0")).join("").toUpperCase();
}
function lightingEligible(t,f){
  return t.entity_id.startsWith("light.")&&t[f]&&!(t.integration==="group"&&!t.group)&&
    (f!=="cct"||(Number.isInteger(t.min_kelvin)&&Number.isInteger(t.max_kelvin)&&t.min_kelvin>0&&t.min_kelvin<=t.max_kelvin));
}
function defaultLightingValue(f,t){
  return f==="brightness"?100:f==="cct"?Math.max(t.min_kelvin,Math.min(t.max_kelvin,4000)):[255,255,255];
}
function startLightingDraft(){
  if(!lightsDraft){lightsDraft=structuredClone(model.lights||{});lightsRevision=model.lights_revision}
}
function changeLightingPolicy(id,f,item){
  startLightingDraft();
  const row=lightingPolicy(lightsDraft[id],lightTarget(id));
  if(item)row[f]=item;else delete row[f];
  if(Object.keys(row).length)lightsDraft[id]=row;else delete lightsDraft[id];
  dirty=true;
}
function lightingAdd(f,m,area){
  const list=model.targets.filter(t=>lightingEligible(t,f)&&
    (area===undefined||lightArea(t)===area)&&
    lightingPolicy(model.lights?.[t.entity_id],t)[f]?.mode!==m&&
    !(f==="cct"&&lightingPolicy(model.lights?.[t.entity_id],t).rgb)&&
    !(f==="rgb"&&lightingPolicy(model.lights?.[t.entity_id],t).cct));
  if(!list.length){notice.textContent=pickerText("Нет доступных светильников. Для смены типа цвета сначала удалите прежнюю политику.","No eligible lights. Remove the previous color policy before changing color type.");return}
  beginTreeDraft(treeId("lights",f,m),()=>{
    lightingView={f,m,area,ids:[],adding:true};
    renderLightingEditor();
    openAssignmentPicker({items:list,domains:["light"],onConfirm:ids=>{
      if(!ids.length)return;
      lightingView.ids=ids;
      for(const id of ids){
        const t=lightTarget(id);
        const item=m==="fixed"?{mode:m,value:defaultLightingValue(f,t)}:{mode:m};
        changeLightingPolicy(id,f,item);
      }
      renderLightingEditor();
    }});
  });
}
function openLightingView(f,m=null,area=undefined,id=null){
  lightingView={f,m,area,ids:id?[id]:[],adding:false};
  renderLightingEditor();
}
function lightingCommands(f,m,area){
  return [{id:"add",label:pickerText("Добавить светильники","Add lights"),run:()=>lightingAdd(f,m,area)}];
}
function lightingRootCommands(){
  return Object.keys(lightingFields).map(f=>({id:f,label:fieldLabel(f),children:fieldModes(f).map(m=>({id:m,label:modeLabel(m),run:()=>lightingAdd(f,m)}))}));
}
const lightingColumns=[
  {id:"state",label:()=>pickerText("Статус","State"),width:62,minWidth:48,maxWidth:160,align:"center"},
  {id:"actual",label:()=>pickerText("Факт","Actual"),width:83,minWidth:55,maxWidth:250,align:"end",format:v=>v},
  {id:"desired",label:()=>pickerText("Цель","Target"),width:83,minWidth:55,maxWidth:250,align:"end",format:v=>v}
];
function lightingCell(f,value){
  // Cells carry units; library numeric-aware string sort stays within siblings.
  return value==null?null:lightingValue(f,value);
}
function lightingCells(f,id,t){
  const state=liveStates[id]??t?.state??"unknown",reading=model.light_readings?.[id];
  return {state,actual:state==="on"?lightingCell(f,reading?.actual?.[f]):null,
    desired:lightingCell(f,reading?.desired?.[f])};
}
function lightingModeCells(f,m){
  const profiles=model.home_profiles||{},mode=model.home_mode;
  const field={brightness:"brightness",cct:"color_temp_kelvin",rgb:"rgb_color"}[f];
  if(m==="day_night"){
    return {state:mode==="day"?pickerText("День","Day"):mode==="night"?pickerText("Ночь","Night"):"—",
      desired:lightingCell(f,profiles[mode]?.[field])};
  }
  if(m==="adaptive"){
    const solar=model.solar||{};
    return {state:solarPhase(solar.phase),desired:lightingCell(f,solar.target)};
  }
  return {};
}
function lightingRoomCells(items){
  const states=items.map(({id,t})=>t?(liveStates[id]??t.state):null);
  return {state:states.filter(s=>s==="on").length+"/"+states.length+" ON"};
}
function lightingDeviation(f,id,t){
  const reading=model.light_readings?.[id];
  const actual=reading?.actual?.[f],target=reading?.desired?.[f];
  if(!t||(liveStates[id]??t.state)!=="on"||!Number.isFinite(actual)||!Number.isFinite(target))return false;
  return (f==="brightness"&&Math.abs(actual-target)>5)||(f==="cct"&&Math.abs(actual-target)>100);
}
function lightingTree(){
  const configured=Object.entries(model.lights||{}).map(([id,row])=>({id,t:lightTarget(id),row:lightingPolicy(row,lightTarget(id))}));
  return Object.keys(lightingFields).map(f=>{
    const fid=treeId("lights",f);
    treeObjects.set(fid,()=>openLightingView(f));
    treeActions.set(fid,fieldModes(f).map(m=>({id:m,label:modeLabel(m),run:()=>lightingAdd(f,m)})));
    const modes=fieldModes(f).map(m=>{
      const mid=treeId("lights",f,m),areas=new Map();
      treeObjects.set(mid,()=>openLightingView(f,m));treeActions.set(mid,lightingCommands(f,m));
      for(const item of configured.filter(x=>x.row[f]?.mode===m)){
        const area=lightArea(item.t);
        if(!areas.has(area))areas.set(area,{name:lightAreaName(item.t),items:[]});
        areas.get(area).items.push(item);
      }
      const children=[...areas].sort((a,b)=>a[1].name.localeCompare(b[1].name)).map(([area,group])=>{
        const aid=treeId("lights",f,m,area);
        treeObjects.set(aid,()=>openLightingView(f,m,area));treeActions.set(aid,lightingCommands(f,m,area));
        return {id:aid,label:group.name,icon:"lighting-room",cells:lightingRoomCells(group.items),tooltip:pickerText("Включено / назначено; недоступные входят в общее количество","On / assigned; unavailable lights count toward total"),children:group.items.sort((a,b)=>(a.t?.name||a.id).localeCompare(b.t?.name||b.id)).map(({id,t,row})=>{
          const node=assignmentNode(["lights",f,m,area],{entity_id:id});
          node.selectable=true;node.cells=lightingCells(f,id,t);node.value="";
          if(lightingDeviation(f,id,t)){
            node.status=treeStatus("changed","Отклонение от цели политики","Deviation from policy target");
            node.tooltip+=" · "+pickerText("Факт: ","Actual: ")+node.cells.actual+" · "+pickerText("Цель: ","Target: ")+node.cells.desired;
          }
          treeObjects.set(node.id,()=>openLightingView(f,m,area,id));
          treeActions.set(node.id,[editMenu(node.id),{id:"remove",label:pickerText("Удалить назначение","Remove assignment"),destructive:true,run:()=>{
            beginTreeDraft(node.id,()=>{lightingView={f,m,area,ids:[id],adding:false};changeLightingPolicy(id,f,null);renderLightingEditor()});
          }}]);
          return node;
        })};
      });
      const cells=lightingModeCells(f,m);
      const tooltip=m==="adaptive"?pickerText("Солнечная фаза: 0% — ночь, 100% — солнечный полдень; цель до ограничения диапазоном светильника","Solar phase: 0% at night, 100% at solar noon; target before device range clamping"):
        m==="day_night"?pickerText("Текущий профиль System Globals; цель до ограничения диапазоном светильника","Current System Globals profile; target before device range clamping"):"";
      return {id:mid,label:modeLabel(m),cells,tooltip,children,value:String(children.reduce((sum,room)=>sum+room.children.length,0))};
    });
    return {id:fid,label:fieldLabel(f),icon:"lighting-"+f,children:modes};
  });
}
function solarPhase(value){
  return Number.isFinite(value)?Math.round(100*value)+"%":"—";
}
function solarChart(solar){
  const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg");
  svg.setAttribute("viewBox","0 0 640 240");svg.setAttribute("role","img");
  svg.setAttribute("aria-label",pickerText("Расчётная температура за сутки","Daily target temperature"));
  svg.classList.add("solar-chart");
  const node=(tag,attrs,text)=>{const n=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);if(text!==undefined)n.textContent=text;svg.append(n);return n};
  const points=(solar.points||[]).filter(p=>Array.isArray(p)&&p.length===2&&Number.isFinite(p[0])&&Number.isFinite(p[1]));
  if(!points.length)return el("p",pickerText("Солнечная кривая недоступна","Solar curve unavailable"),"muted");
  const values=points.map(p=>p[1]),min=Math.floor(Math.min(...values)/500)*500,max=Math.max(min+500,Math.ceil(Math.max(...values)/500)*500);
  const left=53,right=621,top=24,bottom=197,x=f=>left+Math.max(0,Math.min(1,f))*(right-left),y=v=>bottom-(v-min)/(max-min)*(bottom-top);
  for(let i=0;i<=4;i++){
    const v=min+(max-min)*i/4,yy=y(v);
    node("line",{x1:left,x2:right,y1:yy,y2:yy,class:"solar-grid"});
    node("text",{x:left-8,y:yy+4,"text-anchor":"end",class:"solar-axis"},String(Math.round(v)));
  }
  node("text",{x:left,y:12,class:"solar-axis"},"K");
  for(const tick of solar.ticks||[])if(Number.isFinite(tick.x))node("text",{x:x(tick.x),y:219,"text-anchor":"middle",class:"solar-axis"},tick.label);
  for(const f of Object.values(solar.anchors||{}))if(Number.isFinite(f))node("line",{x1:x(f),x2:x(f),y1:top,y2:bottom,class:"solar-anchor"});
  let d="M"+x(points[0][0])+" "+y(points[0][1]);
  for(const [f,v] of points.slice(1))d+=" H"+x(f)+" V"+y(v);
  node("path",{d:d+" V"+bottom+" H"+x(points[0][0])+" Z",class:"solar-area"});
  node("path",{d,class:"solar-line"});
  if(Number.isFinite(solar.now)&&Number.isFinite(solar.target)){
    const xx=x(solar.now),yy=y(solar.target),bx=Math.min(right-76,Math.max(left,xx-38)),by=Math.max(top,yy-30);
    node("line",{x1:xx,x2:xx,y1:top,y2:bottom,class:"solar-now"});
    node("circle",{cx:xx,cy:yy,r:4,class:"solar-marker"});
    node("rect",{x:bx,y:by,width:76,height:21,rx:4,class:"solar-callout"});
    node("text",{x:bx+38,y:by+14,"text-anchor":"middle",class:"solar-callout-text"},solar.target+" K");
    node("text",{x:Math.min(right-18,Math.max(left+18,xx)),y:236,"text-anchor":"middle",class:"solar-axis"},solar.time||"");
  }
  return svg;
}
function renderSunEditor(){
  const solar=model.solar||{},profiles=model.home_profiles||{};
  const panel=el("article",undefined,"solar-editor");
  const title=el("h2",undefined,"solar-heading");title.append(el("span","☀","solar-icon"),el("span",modeLabel("adaptive")));panel.append(title);
  const metrics=el("div",undefined,"solar-metrics");
  for(const [label,value] of [[pickerText("Солнечная фаза","Solar phase"),solarPhase(solar.phase)],[pickerText("Целевая температура","Target temperature"),lightingValue("cct",solar.target)]]){
    const box=el("div");box.append(el("div",label,"muted"),el("strong",value));metrics.append(box);
  }
  panel.append(metrics,solarChart(solar));
  const events=el("div",undefined,"solar-events");
  for(const [field,icon,label] of [["next_rising","↗",pickerText("Восход","Sunrise")],["next_noon","☀",pickerText("Полдень","Solar noon")],["next_setting","↘",pickerText("Закат","Sunset")]]){
    const box=el("div"),estimated=(solar.estimated||[]).includes(field);
    box.append(el("span",icon,"solar-icon"),el("strong",(estimated?"≈ ":"")+(solar.events?.[field]??"—")),el("span",label,"muted"));events.append(box);
  }
  panel.append(events);
  const detail=(label,value,icon)=>{const row=el("div",undefined,"solar-detail");if(icon)row.append(el("span",icon,"solar-icon"));row.append(el("span",label),el("strong",value));return row};
  const group=el("div",undefined,"solar-detail-group");
  group.append(detail(pickerText("День","Day"),lightingValue("cct",profiles.day?.color_temp_kelvin),"☀"),detail(pickerText("Ночь","Night"),lightingValue("cct",profiles.night?.color_temp_kelvin),"☾"));
  const settings=el("div",undefined,"solar-detail-group");
  settings.append(detail(pickerText("Шаг температуры","Temperature step"),(model.adaptive_cct_step_k??50)+" K"),detail(pickerText("Интервал коррекции","Correction interval"),(model.adaptive_interval_minutes??30)+" "+pickerText("мин","min")));
  panel.append(group,settings,el("p",[solar.timezone,"DH System Globals"].filter(Boolean).join(" · "),"muted"));
  if((solar.estimated||[]).length)panel.append(el("small",pickerText("≈ — оценка до получения точного солнечного события.","≈ — estimated until the exact solar event is observed."),"muted"));
  if(model.lighting_fallback)panel.append(el("p",pickerText("HA: резервный снимок, только отображение","HA: cached snapshot, display only"),"muted"));
  main.replaceChildren(panel);
  clearEditorChrome();
  breadcrumbs?.update([{id:"section",label:()=>sectionLabel(section)},{id:treeId("lights","cct"),label:()=>fieldLabel("cct")},{id:treeId("lights","cct","adaptive"),label:()=>modeLabel("adaptive")}]);
}
function renderLightingEditor(){
  if(!lightingView)return;
  const {f,m,ids,adding,area}=lightingView;
  if(m==="adaptive"&&!ids.length&&!adding&&area===undefined){renderSunEditor();return}
  const panel=el("article"),title=m?fieldLabel(f)+" · "+modeLabel(m):fieldLabel(f);
  panel.append(el("h2",title));
  if(!m){
    panel.append(el("p",pickerText("Выберите способ управления в проводнике.","Choose a policy in Explorer."),"muted"));
  }else if(m!=="fixed"){
    const field={brightness:"brightness",cct:"color_temp_kelvin",rgb:"rgb_color"}[f];
    const profiles=model.home_profiles||{};
    for(const mode of ["day","night"]){
      const label=mode==="day"?pickerText("День","Day"):pickerText("Ночь","Night");
      const line=el("p",label+" · "+lightingValue(f,profiles[mode]?.[field]));
      panel.append(line);
    }
    panel.append(el("p",pickerText("Значения из System Globals · только чтение","Values from System Globals · read only"),"muted"));
    if(m==="adaptive"){
      panel.append(el("p",pickerText("Расчётная температура: ","Calculated temperature: ")+lightingValue("cct",model.solar?.target)));
      panel.append(el("p",pickerText("Коррекция по солнцу независимо от режима дома.","Solar correction independent of home mode."),"muted"));
    }
  }else{
    panel.append(el("p",pickerText("Применяется при включении через Actions, если в самом действии не задано другое значение.","Applied on turn-on through Actions unless an explicit action value is set."),"muted"));
  }
  if(m&&ids.length){
    for(const id of ids){
      const t=lightTarget(id),item=lightingPolicy((lightsDraft||model.lights||{})[id],t)[f];
      const block=el("div",undefined,"params");
      block.append(el("strong",t?.name||id),el("small",id,"muted"));
      if(!adding){
        const cells=lightingCells(f,id,t);
        block.append(el("p",pickerText("Факт (HA): ","Actual (HA): ")+(cells.actual??"—")+" · "+pickerText("Цель политики: ","Policy target: ")+(cells.desired??"—"),"muted"));
      }
      if(!item){block.append(el("p",pickerText("Назначение будет удалено после сохранения.","Assignment will be removed after Save."),"muted"))}
      else if(item.mode==="fixed"){
        const input=el("input");input.setAttribute("aria-label",fieldLabel(f)+" "+id);
        if(f==="rgb"){input.type="color";input.value=lightingValue(f,item.value)}
        else{input.type="number";input.required=true;input.step=1;input.min=f==="brightness"?0:t?.min_kelvin??1000;input.max=f==="brightness"?100:t?.max_kelvin??20000;input.value=item.value}
        input.oninput=()=>{
          if(!input.checkValidity()){startLightingDraft();dirty=true;editorActions?.setDisabled("save",true);return}
          const value=f==="rgb"?input.value.match(/[0-9a-f]{2}/gi).map(v=>parseInt(v,16)):Number(input.value);
          changeLightingPolicy(id,f,{mode:"fixed",value});editorActions?.setDisabled("save",!!main.querySelector("input:invalid"));
        };
        block.append(input);
      }
      if(adding){
        const previous=lightingPolicy(model.lights?.[id],t)[f];
        if(previous&&previous.mode!==m)block.append(el("p",pickerText("Будет заменён режим: ","Will replace policy: ")+modeLabel(previous.mode),"muted"));
      }else if(item){
        block.append(button(pickerText("Удалить назначение","Remove assignment"),()=>{changeLightingPolicy(id,f,null);renderLightingEditor()}));
      }
      panel.append(block);
    }
  }else if(m){
    panel.append(button(pickerText("Добавить светильники","Add lights"),()=>lightingAdd(f,m,area)));
  }
  if(model.lights_error)panel.append(el("p",model.lights_error,"problem"));
  if(lightsError)panel.append(el("p",lightsError,"problem"));
  main.replaceChildren(panel);
  editorChrome(title,[],[],treeId("lights",f,m));
  editorActions?.setDisabled("save",!dirty||!!model.lights_error);
}
function renderParameters(){
  const panel=el("article"),label=el("label",undefined,"live-parameter"),description=el("div");
  const title="Применять параметры при переходе День/Ночь";
  description.append(el("strong",title),el("div","Общий выключатель День/Ночь. Политики выбираются в разделе «Освещение»; цветовая температура по солнцу работает независимо. Управление присутствием и медиаплеерами сохраняется.","muted"));
  const check=el("input");check.type="checkbox";check.setAttribute("role","switch");check.setAttribute("aria-label",title);
  check.checked=model.auto_day_night===true;check.disabled=parametersBusy;
  check.onchange=async()=>{
    const requested=check.checked;
    parametersBusy=true;parametersError="";check.disabled=true;
    try{
      const result=await api("parameters",{auto_day_night:requested});
      model.auto_day_night=result.auto_day_night;
    }catch(e){parametersError=e.message}
    finally{parametersBusy=false;await load();if(section==="parameters")renderParameters()}
  };
  label.append(description,check);panel.append(label);
  const intervalRow=el("div",undefined,"live-parameter adaptive-interval-row"),intervalDescription=el("div"),controls=el("div",undefined,"adaptive-interval-controls");
  intervalDescription.append(el("strong",pickerText("Интервал коррекции по солнцу","Solar correction interval")),el("div","Минуты между коррекциями (1–1440). Изменяется без перезапуска.","muted"));
  const interval=el("input");interval.type="number";interval.min="1";interval.max="1440";interval.step="1";
  interval.setAttribute("aria-label",pickerText("Интервал коррекции по солнцу, мин","Solar correction interval, min"));
  interval.value=intervalDraft??model.adaptive_interval_minutes??30;interval.disabled=parametersBusy;
  const apply=button("Применить",async()=>{
    const minutes=Number(interval.value);
    if(!interval.checkValidity()||!Number.isInteger(minutes)||minutes<1||minutes>1440)return;
    parametersBusy=true;parametersError="";renderParameters();
    try{
      const result=await api("parameters",{adaptive_interval_minutes:minutes});
      model.adaptive_interval_minutes=result.adaptive_interval_minutes;intervalDraft=null;
    }catch(e){parametersError=e.message}
    finally{parametersBusy=false;await load();if(section==="parameters")renderParameters()}
  },"save");
  const refreshApply=()=>{apply.disabled=parametersBusy||!interval.checkValidity()||interval.value===""||Number(interval.value)===(model.adaptive_interval_minutes??30)};
  interval.oninput=()=>{intervalDraft=interval.value;refreshApply()};
  refreshApply();
  controls.append(interval,el("span","мин","muted"),apply);intervalRow.append(intervalDescription,controls);panel.append(intervalRow);
  const stepRow=el("div",undefined,"live-parameter adaptive-interval-row"),stepDescription=el("div"),stepControls=el("div",undefined,"adaptive-interval-controls");
  stepDescription.append(el("strong",pickerText("Минимальный шаг температуры","Minimum temperature step")),el("div",pickerText("Шаг расчётной температуры по солнцу, 10–500 K. Одинаковая цель при коррекции и включении.","Solar target temperature step, 10–500 K. Same target for correction and turn-on."),"muted"));
  const step=el("input");step.type="number";step.min="10";step.max="500";step.step="1";
  step.setAttribute("aria-label",pickerText("Минимальный шаг температуры, K","Minimum temperature step, K"));
  step.value=cctStepDraft??model.adaptive_cct_step_k??50;step.disabled=parametersBusy;
  const applyStep=button(pickerText("Применить","Apply"),async()=>{
    const kelvin=Number(step.value);
    if(!step.checkValidity()||!Number.isInteger(kelvin)||kelvin<10||kelvin>500)return;
    parametersBusy=true;parametersError="";renderParameters();
    try{
      const result=await api("parameters",{adaptive_cct_step_k:kelvin});
      model.adaptive_cct_step_k=result.adaptive_cct_step_k;cctStepDraft=null;
    }catch(e){parametersError=e.message}
    finally{parametersBusy=false;await load();if(section==="parameters")renderParameters()}
  },"save");
  const refreshStep=()=>{applyStep.disabled=parametersBusy||!step.checkValidity()||step.value===""||Number(step.value)===(model.adaptive_cct_step_k??50)};
  step.oninput=()=>{cctStepDraft=step.value;refreshStep()};refreshStep();
  stepControls.append(step,el("span","K","muted"),applyStep);stepRow.append(stepDescription,stepControls);panel.append(stepRow);
  if(parametersBusy)panel.append(el("div","Сохранение…","muted"));
  if(parametersError)panel.append(el("div",parametersError,"problem"));
  main.replaceChildren(panel);
}
let activeTree=null, treeSection=null, treeHost=null, treeHeader=null, treeEmpty=null, treeSignature=null;
const treeMemory=new Map(),treeObjects=new Map(),treeActions=new Map();
const treeId=(...parts)=>JSON.stringify(parts);
const treeText=pickerText;
function treeStatus(tone,ru,en){return {tone,label:treeText(ru,en)}}
function assignmentNode(path,a,description=""){
  const id=a.entity_id,t=model.targets.find(x=>x.entity_id===id),state=t?(liveStates[id]??t.state):undefined;
  return {id:treeId(...path,"target",id),label:t?.name||id,entity:id,tooltip:[id,description].filter(Boolean).join(" · "),description,selectable:false,
    value:state??"—",status:!t?treeStatus("error","Сущность не найдена","Entity missing"):!knownState(state)?treeStatus("warning","Сущность недоступна","Entity unavailable"):undefined};
}
function treeIcon(node){
  if(node.icon==="sensor-motion")return motionIcon(node.sensorState);
  const lightingIcons={
    "lighting-brightness":["M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5","M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z"],
    "lighting-cct":["M10 14V5a2 2 0 0 1 4 0v9a4 4 0 1 1-4 0ZM12 9v8"],
    "lighting-rgb":["M12 3a9 9 0 1 0 0 18h1.5a1.5 1.5 0 0 0 1-2.6 1.5 1.5 0 0 1 1-2.6H17a4 4 0 0 0 4-4C21 6.9 17 3 12 3Z","M7 10h.1M10 7h.1M14 7h.1M17 10h.1"],
    "lighting-room":["M3 10l9-7 9 7M5 9v12h14V9M10 21v-7h4v7"],
    "operational-common":["M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM3 12h18M12 3a15 15 0 0 1 0 18 15 15 0 0 1 0-18Z"]
  };
  if(Object.hasOwn(lightingIcons,node.icon)){
    const n=el("span",undefined,"target-icon lighting-node-icon");
    n.dataset.lightingIcon=node.icon;
    const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg");
    svg.setAttribute("viewBox","0 0 24 24");svg.setAttribute("aria-hidden","true");
    for(const d of lightingIcons[node.icon]){
      const path=document.createElementNS(ns,"path");path.setAttribute("d",d);svg.append(path);
    }
    n.append(svg);return n;
  }
  if(!node.entity)return null;
  const t=model.targets.find(x=>x.entity_id===node.entity),ico=targetIcon(t,node.entity);
  markIcon(ico,t?(liveStates[node.entity]??t.state):undefined);
  return ico;
}
function delayLabel(seconds,due){
  return (seconds!=null?"Auto-OFF "+formatDuration(seconds):"")+
    (due!=null?" · "+treeText("Осталось ","Remaining ")+formatDuration(Math.max(0,Math.ceil(due-Date.now()/1000))):"");
}
function beginTreeDraft(id,openEditor){
  if(!allowDiscard())return;
  clearDraft();
  activeTree.update({selectedId:id});
  treeMemory.set(section,{...treeMemory.get(section),selectedId:id});
  openEditor();workbench?.saveState();
}
function newSchedule(){
  const id="schedule."+Array.from(crypto.getRandomValues(new Uint8Array(12)),b=>b.toString(16).padStart(2,"0")).join("");
  beginTreeDraft(null,()=>openSchedule({entity_id:id,name:"",enabled:false,trigger:{kind:"time",time:"08:00"},assignments:[]},true));
}
function openKeyAction(d,action,selection){
  beginTreeDraft(selection,()=>open(d,action));
}
function availableActionMenu(d,selection,group){
  const children=orderedActions(d).filter(action=>actionAllowed(d,action)&&!(d.bindings[action]||[]).length&&(group===undefined||actionGroup(action,d)===group)).map(action=>({
    id:action,label:action,run:()=>openKeyAction(d,action,selection)
  }));
  return children.length?[{id:"add",label:treeText("Добавить назначение","Add assignment"),children}]:[];
}
function editMenu(id){
  return {id:"edit",label:treeText("Открыть","Open"),run:()=>selectTreeNode(id)};
}
function configuredDevice(d){
  return d.enabled||Object.values(d.bindings||{}).some(items=>items.length)||Object.values(d.keep_mode||{}).some(Boolean)||Object.keys(d.relay_timers||{}).length>0;
}
function configuredSensor(sensor){
  const c=sensor.config;
  return c.enabled||c.assignments.length>0||!!c.lux_entity_id||c.lux_threshold!=null||Object.keys(c.sensitivity||{}).length>0;
}
function rootTreeActions(){
  if(section==="lights")return lightingRootCommands();
  if(section==="schedules")return [{id:"new",label:treeText("Новое расписание","New schedule"),run:newSchedule}];
  const keys=section==="keys";
  const items=keys?model.devices.filter(d=>!configuredDevice(d)):model.sensors.filter(s=>!configuredSensor(s));
  const areas=new Map();
  for(const item of items){
    const room=haRoom(item.area_id,keys?item.room:item.area),id=treeId("add-area",room.kind,room.id);
    if(!areas.has(id))areas.set(id,{id,label:room.label,kind:room.kind,children:[]});
    areas.get(id).children.push({id:keys?item.id:item.entity_id,label:(keys?(item.ha_name||item.name):(item.name||item.entity_id)),run:()=>beginTreeDraft(null,()=>keys?open(item):openSensor(item))});
  }
  const children=[...areas.values()].sort((a,b)=>(a.kind==="none")-(b.kind==="none")||a.label.localeCompare(b.label)||a.id.localeCompare(b.id)).map(({kind,...area})=>({...area,children:area.children.sort((a,b)=>a.label.localeCompare(b.label)||a.id.localeCompare(b.id))}));
  return [{id:"new",label:keys?treeText("Добавить устройство","Add device"):treeText("Добавить датчик","Add sensor"),disabled:!children.length,children}];
}
const gridColumn=(id,ru,en,width,align="center")=>({id,label:()=>treeText(ru,en),width,minWidth:44,maxWidth:260,align});
const keysColumns=[
  gridColumn("state","Статус","Status",83),gridColumn("actual","Факт","Actual",62),
  gridColumn("mode","Режим","Mode",104),gridColumn("power","Мощн.","Power",68,"end"),
  gridColumn("timer","Таймер","Timer",72,"end"),gridColumn("last","Последнее","Last event",88,"end")
];
const sensorColumns=[
  gridColumn("state","Статус","Status",83),gridColumn("actual","Факт","Actual",62),
  gridColumn("day","День","Day",116),gridColumn("night","Ночь","Night",116),
  gridColumn("timer","Таймер","Timer",72,"end"),gridColumn("sensitivity","Чувствительность","Sensitivity",112)
];
const scheduleColumns=[
  gridColumn("state","Статус","Status",83),gridColumn("trigger","Триггер","Trigger",100),
  gridColumn("next","Следующее","Next",90),gridColumn("last","Последнее","Last event",88),
  gridColumn("actual","Факт","Actual",62)
];
const eventFormatters=new Map();
function eventTime(at,withDate=false){
  if(!at||!Number.isFinite(Date.parse(at)))return null;
  try{
    const tz=model.ha_timezone||logTimezone||"UTC",d=new Date(at);
    const options={timeZone:tz,hourCycle:"h23",hour:"2-digit",minute:"2-digit",...(withDate?{day:"2-digit",month:"2-digit"}:{second:"2-digit"})};
    const key=tz+"|"+withDate;
    if(!eventFormatters.has(key)){if(eventFormatters.size>8)eventFormatters.clear();eventFormatters.set(key,new Intl.DateTimeFormat("en-GB",options))}
    const parts=Object.fromEntries(eventFormatters.get(key).formatToParts(d).map(x=>[x.type,x.value]));
    return withDate?parts.day+"/"+parts.month+" "+parts.hour+":"+parts.minute:parts.hour+":"+parts.minute+":"+parts.second;
  }catch(_){return null}
}
function latestEvents(){
  const index=new Map();
  for(const row of journal.values()){
    const k=JSON.stringify([row.network,row.device,row.action]);
    if(!index.has(k)||row.id>index.get(k).id)index.set(k,row);
  }
  return index;
}
function actionResult(row,eid){
  if(!row)return null;
  const targets=eid?[row.targets?.[eid]].filter(Boolean):Object.values(row.targets||{});
  if(!targets.length)return null;
  if(targets.some(t=>["skipped","timeout","superseded"].includes(t.status)))return "⚠";
  if(targets.every(t=>t.status==="confirmed"))return "✓✓";
  if(targets.every(t=>["accepted","sent","confirmed"].includes(t.status)))return "✓";
  return "…";
}
const timerValue=due=>Number.isFinite(due)?formatDuration(Math.max(0,Math.ceil(due-Date.now()/1000))):null;
const targetFact=id=>{const t=model.targets.find(t=>t.entity_id===id);return t?(liveStates[id]??t.state??null):null};
// HA area identity, not a display name, owns the grouping. Device and
// assignment occurrence IDs deliberately remain unchanged across area moves.
const noRoom=()=>({kind:"none",id:null,label:treeText("Без комнаты","No area")});
const commonRoom=()=>({kind:"common",id:null,label:treeText("Общие","General")});
function haRoom(id,name){
  return typeof id==="string"&&id?{kind:"area",id,label:name&&name!=="—"?name:id}:noRoom();
}
function scheduleRoom(schedule){
  const rooms=new Map();
  for(const assignment of schedule.assignments||[]){
    const t=model.targets.find(t=>t.entity_id===assignment.entity_id);
    const room=haRoom(t?.area_id,t?.area);
    rooms.set(JSON.stringify([room.kind,room.id]),room);
  }
  return rooms.size>1?commonRoom():rooms.values().next().value??noRoom();
}
function groupByRoom(sectionId,items,roomOf,build){
  const groups=new Map();
  for(const item of items){
    const room=roomOf(item),id=treeId(sectionId,"area",room.kind,room.id);
    if(!groups.has(id))groups.set(id,{id,label:room.label,icon:room.kind==="common"?"operational-common":"lighting-room",selectable:false,children:[],roomKind:room.kind});
    groups.get(id).children.push(build(item));
  }
  const order={area:0,none:1,common:2};
  return [...groups.values()].sort((a,b)=>order[a.roomKind]-order[b.roomKind]||a.label.localeCompare(b.label,pickerLocale.language,{numeric:true})||a.id.localeCompare(b.id)).map(({roomKind,...node})=>({...node,children:node.children.sort((a,b)=>a.label.localeCompare(b.label,pickerLocale.language,{numeric:true})||a.id.localeCompare(b.id))}));
}
function deviceTree(){
  const events=latestEvents();
  return groupByRoom("keys",model.devices.filter(configuredDevice),d=>haRoom(d.area_id,d.room),d=>{
    const path=["keys",d.id], id=treeId(...path);
    treeObjects.set(id,()=>open(d));
    const groups=new Map();
    for(const action of orderedActions(d)){
      if(!(d.bindings[action]||[]).length)continue;
      const group=actionGroup(action,d);
      if(!groups.has(group))groups.set(group,[]);
      const ap=[...path,"key",group,"action",action],aid=treeId(...ap),allowed=actionAllowed(d,action);
      treeObjects.set(aid,()=>open(d,action));
      treeActions.set(aid,[editMenu(aid)]);
      const last=events.get(JSON.stringify([d.network,d.name,action]));
      const enabled=d.enabled&&allowed&&!d.disabled_actions?.includes(action);
      groups.get(group).push({id:aid,label:action,
        cells:{state:!enabled?treeText("Откл.","Disabled"):actionResult(last)||treeText("Активно","Enabled"),last:eventTime(last?.at)},
        highlight:(recent.get(JSON.stringify([d.network,d.name,action]))||0)>Date.now(),
        status:!allowed?treeStatus("warning","Сохранённое недоступное назначение","Saved unavailable assignment"):d.disabled_actions?.includes(action)?treeStatus("disabled","Назначение отключено","Assignment disabled"):undefined,
        children:(d.bindings[action]||[]).map(t=>{
          const node=assignmentNode(ap,t,delayLabel(t.off_delay_seconds,d.key_deadlines?.[action]?.[t.entity_id]));
          node.value="";node.description="";
          node.cells={actual:targetFact(t.entity_id),state:enabled?actionResult(last,t.entity_id):treeText("Откл.","Disabled"),
            timer:timerValue(d.key_deadlines?.[action]?.[t.entity_id])};
          node.selectable=true;treeObjects.set(node.id,()=>open(d,action,t.entity_id));treeActions.set(node.id,[editMenu(node.id)]);return node;
        })});
    }
    for(const key of Object.keys(d.key_modes||{}))if(!groups.has(key)&&(d.keep_mode?.[key]||d.relay_timers?.[key]!=null))groups.set(key,[]);
    treeActions.set(id,[editMenu(id),...availableActionMenu(d,id)]);
    const children=[...groups].sort(([a],[b])=>a.localeCompare(b,undefined,{numeric:true})).flatMap(([key,actions])=>{
      if(key==="Нажатия"&&!Object.hasOwn(d.key_modes||{},key))return actions;
      const mode=d.key_modes?.[key],seconds=d.relay_timers?.[key],remaining=d.relay_remaining?.[key];
      const labels={main:["Основная","Main"],left:["Левая","Left"],right:["Правая","Right"],center:["Центральная","Center"],plus:["+","+"],minus:["−","−"],both:["Обе","Both"]};
      const label=key==="Нажатия"?treeText("Нажатия","Presses"):treeText("Клавиша ","Key ")+(labels[key]?treeText(...labels[key]):key);
      const modes={"":["Не настроена","Not configured"],control_relay:["Физическая","Physical"],decoupled:["Логическая","Logical"],"decoupled/ON":["Логическая · ON","Logical · ON"],"decoupled/OFF":["Логическая · OFF","Logical · OFF"]};
      const keyId=treeId(...path,"key",key);
      treeObjects.set(keyId,()=>open(d,null,null,key));
      treeActions.set(keyId,[editMenu(keyId),...availableActionMenu(d,keyId,key)]);
      const observed=d.key_observations?.[key],modeText=mode!==undefined&&modes[mode]?treeText(...modes[mode]):null;
      const actualMode=observed?.mode==="control_relay"?treeText("Физическая","Physical"):observed?.mode==="decoupled"?treeText("Логическая","Logical"):null;
      return [{id:keyId,label,icon:"⌨",tooltip:[modeText,actualMode?treeText("Факт: ","Actual: ")+actualMode:null,seconds? "Auto-OFF "+formatDuration(seconds):null].filter(Boolean).join(" · "),
        cells:{actual:observed?.relay??null,mode:actualMode??null,timer:Number.isFinite(remaining)?formatDuration(remaining):null},children:actions}];
    });
    const statuses={same:["ok","Доступно","Available"],disabled:["disabled","Отключено","Disabled"],missing:["error","Не найдено","Missing"],offline:["warning","Недоступно","Offline"],unknown:["unknown","Неизвестно","Unknown"]};
    const [tone,ru,en]=statuses[d.status]||statuses.unknown;
    return {id,label:d.ha_name||d.name,icon:"⌨",tooltip:[d.name,d.model,d.room,d.network,d.reason||d.status].filter(Boolean).join(" · "),
      cells:{state:!d.enabled?treeText("Откл.","Disabled"):treeText(ru,en),power:d.power_meter&&Number.isFinite(d.power_w)?d.power_w+" W":null},
      status:treeStatus(tone,ru,en),children};
  });
}
function scheduleTree(){
  const events=latestEvents();
  return groupByRoom("schedules",model.schedules||[],scheduleRoom,schedule=>{
    const path=["schedules",schedule.entity_id],id=treeId(...path);
    treeObjects.set(id,()=>openSchedule(schedule));treeActions.set(id,[editMenu(id)]);
    const unique=(model.schedules||[]).filter(s=>s.name===schedule.name).length===1;
    const last=unique?[events.get(JSON.stringify(["ha",schedule.name,"Расписание"])),events.get(JSON.stringify(["ha",schedule.name,"Восстановление расписания"]))].filter(Boolean).sort((a,b)=>b.id-a.id)[0]:null;
    const next=model.schedule_next?.[schedule.entity_id];
    return {id,label:schedule.name,icon:"◷",tooltip:treeText("Ежедневно","Daily")+" · "+triggerLabel(schedule.trigger)+(schedule.catch_up?" · "+treeText("С учётом перезапуска","Catch up after restart"):""),
      cells:{state:schedule.enabled?treeText("Активно","Enabled"):treeText("Откл.","Disabled"),trigger:triggerLabel(schedule.trigger),next:eventTime(next,true),last:eventTime(last?.at,true)},
      status:schedule.enabled?treeStatus("ok","Включено","Enabled"):treeStatus("disabled","Отключено","Disabled"),
      children:schedule.assignments.map(a=>{
        const op=pickerLocale.language==="en"?a.operation:scheduleOperations(a,model.targets.find(t=>t.entity_id===a.entity_id)).find(([op])=>op===a.operation)?.[1]||a.operation;
        const node=assignmentNode(path,a,op);
        node.description="";node.value="";node.cells={state:actionResult(last,a.entity_id),trigger:op,actual:targetFact(a.entity_id)};return node;
      })};
  });
}
function sensorScheduleCells(){
  const c=model.home_schedule;
  if(!c)return {};
  if(c.auto_switch===false)return {day:treeText("Вручную","Manual"),night:treeText("Вручную","Manual")};
  if(c.auto_switch!==true)return {};
  return {day:c.night_end+"–"+c.night_start,night:c.night_start+"–"+c.night_end};
}
function sensitivityCell(sensor){
  const fields=sensor.sensitivity||[];
  if(!fields.length)return null;
  return fields.map(f=>{const fmt=v=>v==null?"—":String(v)+(f.unit||"");return fmt(f.actual)+" / "+fmt(f.target)}).join(" · ");
}
function motionIcon(state){
  const n=el("span",undefined,"target-icon standard-motion");
  n.title="mdi:motion-sensor";n.setAttribute("aria-label",treeText("Датчик движения","Motion sensor"));
  const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg"),p=document.createElementNS(ns,"path");
  svg.setAttribute("viewBox","0 0 24 24");svg.setAttribute("aria-hidden","true");
  p.setAttribute("d","M10,0.2C9,0.2 8.2,1 8.2,2C8.2,3 9,3.8 10,3.8C11,3.8 11.8,3 11.8,2C11.8,1 11,0.2 10,0.2M15.67,1A7.33,7.33 0 0,0 23,8.33V7A6,6 0 0,1 17,1H15.67M18.33,1C18.33,3.58 20.42,5.67 23,5.67V4.33C21.16,4.33 19.67,2.84 19.67,1H18.33M21,1A2,2 0 0,0 23,3V1H21M7.92,4.03C7.75,4.03 7.58,4.06 7.42,4.11L2,5.8V11H3.8V7.33L5.91,6.67L2,22H3.8L6.67,13.89L9,17V22H10.8V15.59L8.31,11.05L9.04,8.18L10.12,10H15V8.2H11.38L9.38,4.87C9.08,4.37 8.54,4.03 7.92,4.03Z");
  svg.append(p);n.append(svg);markIcon(n,state);return n;
}
function sensorTree(){
  return groupByRoom("sensors",(model.sensors||[]).filter(configuredSensor),sensor=>haRoom(sensor.area_id,sensor.area),sensor=>{
    const path=["sensors",sensor.entity_id],id=treeId(...path);
    treeObjects.set(id,()=>openSensor(sensor));treeActions.set(id,[editMenu(id),{id:"delete",label:treeText("Удалить","Delete"),destructive:true,run:()=>deleteSensor(sensor)}]);
    const state=model.sensor_runtime_ready?sensor.state:"unavailable";
    return {id,label:sensor.name||sensor.entity_id,icon:"sensor-motion",sensorState:state,tooltip:[sensor.entity_id,sensor.area,sensor.device_class].filter(Boolean).join(" · "),
      cells:{state:!sensor.config.enabled?treeText("Откл.","Disabled"):knownState(state)?treeText("Активно","Enabled"):treeText("Недоступно","Unavailable"),actual:knownState(state)?state:null,...sensorScheduleCells(),sensitivity:sensitivityCell(sensor)},
      status:state==="on"?treeStatus("ok","Присутствие","Presence"):state==="off"?treeStatus("unknown","Нет присутствия","No presence"):treeStatus("warning","Недоступно","Unavailable"),
      children:(sensor.config.assignments||[]).map(a=>{
        const desc=Object.entries(sensorModeBlocks(a)).map(([mode,b])=>(mode==="day"?treeText("День","Day"):treeText("Ночь","Night"))+": "+(b.enabled?"ON":"OFF")+(b.enabled&&b.off_delay_seconds!=null?" · Auto-OFF "+formatDuration(b.off_delay_seconds):""));
        const due=model.sensor_deadline_sources?.[a.entity_id]===sensor.entity_id?model.sensor_deadlines?.[a.entity_id]:null;
        if(due!=null)desc.push(treeText("До OFF: ","Until OFF: ")+formatDuration(Math.max(0,Math.ceil(due-Date.now()/1000))));
        const t=model.targets.find(x=>x.entity_id===a.entity_id);
        const node=assignmentNode(path,a,desc.join(" · "));
        const blocks=sensorModeBlocks(a);
        const modeCell=b=>b?.enabled?"✓":"—";
        node.description="";node.value="";node.cells={actual:targetFact(a.entity_id),day:modeCell(blocks.day),night:modeCell(blocks.night),timer:Number.isFinite(due)&&due>Date.now()/1000?timerValue(due):null};
        node.selectable=true;treeObjects.set(node.id,()=>openSensor(sensor,a.entity_id));treeActions.set(node.id,[editMenu(node.id)]);
        if((t?.group||t?.integration==="group")&&!t.sensor_group_supported)node.status=treeStatus("warning","Состав группы не подтверждён","Group membership unverified");
        return node;
      })};
  });
}
function closeTree(){
  if(!activeTree)return;
  const old=treeMemory.get(treeSection)||{};
  treeMemory.set(treeSection,{...old,...activeTree.getState()});
  activeTree.destroy();activeTree=null;treeSection=null;treeSignature=null;
}
function selectTreeNode(id){
  const callback=treeObjects.get(id);
  if(!callback||!allowDiscard())return;
  clearDraft();
  treeMemory.set(section,{...treeMemory.get(section),selectedId:id});
  activeTree.update({selectedId:id});
  callback();
  workbench?.saveState();
}
function updateTree(){
  if(!model||!explorerArea||!["keys","sensors","schedules","lights"].includes(section))return;
  if(activeTree&&treeSection!==section)closeTree();
  treeObjects.clear();treeActions.clear();
  const nodes=section==="keys"?deviceTree():section==="sensors"?sensorTree():section==="lights"?lightingTree():scheduleTree();
  const memory=treeMemory.get(section)||{};
  const objectCount=section==="lights"?nodes.length:nodes.reduce((sum,n)=>sum+n.children.length,0);
  const header=section==="schedules"?(model.schedule_timezone?treeText("Время HA: ","HA time: ")+model.schedule_timezone:treeText("Время HA не подтверждено","HA time unverified")):section==="sensors"?(model.sensor_runtime_ready?treeText("HA события: подключены","HA events: connected"):treeText("HA события: ожидание подключения","HA events: connecting")):"";
  const empty=section==="schedules"?treeText("Нет расписаний","No schedules"):section==="sensors"?treeText("Нет настроенных датчиков","No configured sensors"):treeText("Нет настроенных устройств","No configured devices");
  if(!activeTree){
    treeSection=section;treeHost=el("div",undefined,"actions-tree");
    treeHeader=el("div",undefined,"head");treeEmpty=el("p",undefined,"muted");
    explorerArea.toolbar.replaceChildren(treeHeader);explorerArea.content.replaceChildren(treeHost,treeEmpty);
    treeHeader.append(el("span",header,"muted"));
    const toolbarItems=[
      {id:"new",label:()=>section==="lights"?treeText("Добавить светильники","Add lights"):section==="schedules"?treeText("Новое расписание","New schedule"):section==="keys"?treeText("Добавить устройство","Add device"):treeText("Добавить датчик","Add sensor"),iconName:"newFile",onClick:()=>section==="schedules"?newSchedule():activeTree.openActions(null,explorerArea.root.querySelector(".dh-lib-ui-explorer-tools button"))},
      {id:"collapse",label:()=>treeText("Свернуть всё","Collapse all"),iconName:"collapse",onClick:()=>{activeTree.setExpandedIds([]);workbench?.saveState()}}
    ];
    explorerArea.setHeader({title:()=>sectionLabel(section),locale:pickerLocale,items:toolbarItems});
    const expandedIds=[];
    const walk=items=>{for(const item of items)if(item.children?.length){expandedIds.push(item.id);walk(item.children)}};
    walk(nodes);
    let restoredExpanded=memory.expandedIds??expandedIds;
    if(section!=="lights"){
      // Migrate each old flat view only once. On subsequent visits an
      // explicitly collapsed room must remain collapsed even if its
      // descendants retain expanded state.
      const migrationKey="dh-actions:room-layout:v1:"+section;
      try{
        if(localStorage.getItem(migrationKey)!=="1"){
          if(Array.isArray(memory.expandedIds)){
            const hasArea=memory.expandedIds.some(id=>{try{const p=JSON.parse(id);return p[0]===section&&p[1]==="area"}catch(_){return false}});
            if(!hasArea)restoredExpanded=[...new Set([...memory.expandedIds,...nodes.map(n=>n.id)])];
          }
          localStorage.setItem(migrationKey,"1");
        }
      }catch(_){/* Unavailable storage: retain existing view state. */}
    }
    const options={target:treeHost,locale:pickerLocale,nodes,selectedId:memory.selectedId??null,expandedIds:restoredExpanded,scrollTop:memory.scrollTop??0,onSelect:selectTreeNode,renderIcon:treeIcon,getActions:id=>treeActions.get(id)||[],getRootActions:rootTreeActions};
    const sectionId=section,columns={keys:keysColumns,sensors:sensorColumns,schedules:scheduleColumns,lights:lightingColumns}[sectionId];
    treeHost.classList.add(sectionId==="lights"?"lighting-table":"operational-table");
    const sort=memory.sort&&columns.some(c=>c.id===memory.sort.id)&&["asc","desc"].includes(memory.sort.direction)?memory.sort:null;
    activeTree=DHLibUI.mountTreeTable({...options,columns,
      hierarchyLabel:()=>pickerText("Объект","Object"),statusLabel:"",
      columnWidths:{"$hierarchy":230,...memory.columnWidths},sort,scrollLeft:memory.scrollLeft??0,
      onStateChange:state=>{treeMemory.set(sectionId,state);if(activeTree&&treeSection===sectionId)workbench?.saveState()}});
  }
  treeHeader.firstChild.textContent=header;
  treeHeader.hidden=section==="keys"||section==="lights";
  treeEmpty.textContent=empty;treeEmpty.hidden=nodes.length>0;
  const summary=section==="lights"?treeText("Освещение","Lighting")+" ("+Object.keys(model.lights||{}).length+")"+(model.lighting_fallback?treeText(" · HA: резервный снимок"," · HA: cached snapshot"):""):section==="keys"?treeText("Клавиши · устройства (","Keys · devices (")+objectCount+treeText(") · Сети Z2M (",") · Z2M networks (")+new Set(model.devices.map(d=>d.network).filter(n=>n!=="—")).size+")":(section==="sensors"?treeText("Датчики","Sensors"):treeText("Расписания","Schedules"))+" ("+objectCount+")";
  document.querySelector("#summary").textContent=summary;
  const signature=JSON.stringify([nodes,model.targets.map(t=>[t.entity_id,liveStates[t.entity_id]??t.state,t.rgb,t.cct,t.brightness,t.group]),pickerLocale.language]);
  if(signature!==treeSignature){activeTree.update({nodes});treeSignature=signature}
}
function renderList(){
  if(section==="lights"){
    updateTree();
    if(lightingView){if(!dirty&&!saving&&!main.contains(document.activeElement))renderLightingEditor();return}
    clearEditorChrome();
    if(!main.querySelector(".editor-placeholder"))main.replaceChildren(el("p",pickerText("Выберите политику освещения в проводнике.","Select a lighting policy in Explorer."),"muted editor-placeholder"));
    return
  }
  if(section==="parameters"){closeTree();if(!parametersBusy&&intervalDraft===null&&cctStepDraft===null&&!main.contains(document.activeElement))renderParameters();else if(!main.querySelector(".adaptive-interval-row"))renderParameters();return}
  updateTree();
  if(!editing){clearEditorChrome();if(!main.querySelector(".editor-placeholder"))main.replaceChildren(el("p",pickerText("Выберите объект в проводнике","Select an object in Explorer"),"muted editor-placeholder"));}
}

function open(d,action=null,entity=null,key=null){editing=d;draft=structuredClone(d);draft.disabled_actions??=[];draft.revision=model.revision;dirty=false;keyEditorView={action,entity,key};renderEdit()}
function goBack(){if(!allowDiscard())return;clearDraft();clearEditorChrome();renderList();load()}
function update(){dirty=true}
function addParam(parent,t,a,key,label,min,max,step){const wrap=el("label"),check=el("input");check.type="checkbox";check.checked=Object.hasOwn(a.data,key);const input=el("input");input.type="number";input.min=min;input.max=max;input.step=step;input.value=a.data[key]??min;input.disabled=!check.checked;check.onchange=()=>{if(check.checked)a.data[key]=Number(input.value);else delete a.data[key];input.disabled=!check.checked;update();if(key==="color_temp_kelvin")renderEdit()};input.onchange=()=>{a.data[key]=Number(input.value);update()};wrap.append(check,document.createTextNode(label),input);parent.append(wrap)}
const testRequests=new Map(),testErrors=new Map();
function lightTestControl(t,id){
  if(!id.startsWith("light."))return null;
  const wrap=el("span",undefined,"light-test");wrap.dataset.testEntity=id;
  const state=el("span","—","light-test-state");
  const test=button("Тест",()=>requestLightTest(id),"light-test-button");
  test.type="button";test.setAttribute("aria-label","Тест "+id);
  const result=el("span","","light-test-result muted");
  wrap.append(state,test,result);updateTestControl(wrap);return wrap;
}
function latestTest(id){
  let latest=null;
  for(const row of journal.values())if(row.action==="TEST"&&row.targets[id]&&(!latest||row.id>latest.id))latest=row;
  return latest?.targets[id];
}
function updateTestControl(wrap,forcePicker=false){
  const id=wrap.dataset.testEntity,t=model?.targets.find(x=>x.entity_id===id);
  const state=liveStates[id]??t?.state;
  const result=latestTest(id),pending=testRequests.has(id)||["queued","sent"].includes(result?.status);
  const label=wrap.querySelector(".light-test-state"),b=wrap.querySelector("button"),note=wrap.querySelector(".light-test-result");
  label.textContent=["on","off"].includes(state)?state.toUpperCase():"—";
  const inPicker=forcePicker||!!wrap.closest(".assignment-picker-action"),tr=(ru,en)=>inPicker?pickerText(ru,en):ru;
  label.title=!t?tr("Не найдено","Not found"):["on","off"].includes(state)?tr("Наблюдаемое состояние","Observed state"):tr("Недоступно или состояние неизвестно","Unavailable or unknown state");
  const row=wrap.closest(".assignment-picker-action")||wrap.closest(".assigned");
  markIcon(row?.querySelector(".target-icon"),state);
  label.classList.toggle("is-on",state==="on");b.disabled=!!model?.maintenance_mode||!t||!["on","off"].includes(state)||pending;
  b.textContent=inPicker?tr("Тест","Test"):pending?"…":tr("Тест","Test");b.setAttribute("aria-label",tr("Тест ","Test ")+id);
  const message=testErrors.get(id)||({queued:tr("В очереди","Queued"),sent:tr("Ожидается состояние","Awaiting state"),confirmed:"✓✓",skipped:tr("Не выполнено","Skipped"),timeout:tr("Нет подтверждения","No confirmation"),superseded:tr("Заменено","Superseded")}[result?.status]||"");
  note.textContent=inPicker?(pending?"":testErrors.has(id)||["skipped","timeout","superseded"].includes(result?.status)?"⚠":result?.status==="confirmed"?"✓✓":""):message;
  note.title=testErrors.get(id)||result?.reason||message;
  if(inPicker){
    b.title=pending?tr("Ожидается состояние","Awaiting state"):tr("Тест ","Test ")+id;
    note.setAttribute("aria-label",pending?b.title:message);
    note.setAttribute("role","status");
  }
}
async function requestLightTest(id){
  if(testRequests.has(id))return;
  testErrors.delete(id);testRequests.set(id,null);applyLiveState();
  try{
    const response=await api("test-light",{entity_id:id});
    testRequests.set(id,response.id);
    // If the journal already received this row while HTTP was in flight,
    // hand the state back to that authoritative journal immediately.
    if(journal.has(response.id))testRequests.delete(id);
    await pollLog();
  }catch(e){testRequests.delete(id);testErrors.set(id,e.message)}
  applyLiveState();
}
const coverLabels={toggle:"Toggle",open:"Открыть",close:"Закрыть",stop:"Стоп",position:"Положение"};
function coverControls(action,a,t,row){
  const p=el("div",undefined,"params");
  const state=liveStates[a.entity_id]??t?.state;
  p.append(el("span","Состояние: "+(state||"—"),"muted"));
  if(a.operation==="position"){
    const n=el("input");n.type="number";n.min=0;n.max=100;n.step=1;n.value=a.data.position;
    n.onchange=()=>{a.data.position=Number(n.value);update()};
    const l=el("label","Положение %");l.append(n);p.append(l);
  }
  const sensors=a.data.window_sensors||[];
  p.append(button(sensors.length?"Окна ("+sensors.length+")":"+ Защита окна",()=>{
    openAssignmentPicker({items:model.targets,values:sensors,domains:["binary_sensor"],
      areaId:draft.area_id,areaHint:draft.room,renderAction:pickerTestAction,
      onConfirm:ids=>{
        if(ids.length)a.data.window_sensors=ids;else delete a.data.window_sensors;
        update();renderEdit(action);
      }});
  }));
  for(const id of sensors){
    const sensor=model.targets.find(x=>x.entity_id===id);
    const label=sensor?.name&&sensor.name!==id?sensor.name+" · "+id:id;
    p.append(el("span",label,"window-guard-name"+(sensor?" muted":" problem")));
  }
  if(sensors.length)p.append(el("span","Защита действует на все назначения этой шторы","muted"));
  row.append(p);
}
const climateLabels={toggle:"Toggle",on:"ON",off:"OFF",hvac_mode:"Режим HVAC",temperature:"Температура"};
const hvacLabels={off:"OFF",heat:"Отопление",cool:"Охлаждение",heat_cool:"Отопление / охлаждение",auto:"Авто",dry:"Осушение",fan_only:"Вентиляция"};
function assignmentOperations(a,t){
  if(/^(climate|cover|media_player)\./.test(a.entity_id)){
    const labels=a.entity_id.startsWith("media_player.")?mediaLabels:a.entity_id.startsWith("climate.")?climateLabels:coverLabels;
    return [...new Set([...(t?.operations||[]),a.operation])].map(v=>[v,labels[v]||v]);
  }
  return [["toggle","Toggle"],["on","ON"],["off","OFF"]];
}
function climateControls(a,t,row){
  const p=el("div",undefined,"params");
  const state=liveStates[a.entity_id]??t.state;
  p.append(el("span","Режим: "+(hvacLabels[state]||state||"—"),"muted"));
  if(Number.isFinite(t.temperature))p.append(el("span","Задано: "+t.temperature+" "+(t.temperature_unit||""),"muted"));
  if(a.operation==="hvac_mode"){
    const select=selectOptions([["","Выберите режим"],...[...new Set([...(t.hvac_modes||[]),a.data.hvac_mode].filter(Boolean))].map(v=>[v,hvacLabels[v]||v])],a.data.hvac_mode||"","Режим HVAC");
    select.onchange=()=>{a.data.hvac_mode=select.value;update()};
    const label=el("label","Режим HVAC");label.append(select);p.append(label);
  }else if(a.operation==="temperature"){
    const n=el("input");n.type="number";n.min=t.min_temp??"";n.max=t.max_temp??"";n.step=t.target_temp_step??"any";
    n.value=a.data.temperature??"";n.onchange=()=>{a.data.temperature=n.value===""?null:Number(n.value);update()};
    const label=el("label","Температура "+(a.data.temperature_unit||""));label.append(n);p.append(label);
    if(a.data.temperature_unit!==t.temperature_unit)p.append(el("span","Единица температуры HA изменилась — выберите операцию заново","problem"));
    else if(Number.isFinite(t.min_temp)&&Number.isFinite(t.max_temp))p.append(el("span",t.min_temp+"–"+t.max_temp+" "+t.temperature_unit+(t.target_temp_step?" · шаг "+t.target_temp_step:""),"muted"));
  }
  row.append(p);
}
const mediaLabels={play_pause:"Play / Pause",play:"Play",pause:"Pause",stop:"Stop",next:"Следующий трек",previous:"Предыдущий трек",volume:"Громкость",play_media:"Воспроизвести медиа"};
function chooseMedia(a,action){
  const dialog=el("dialog",undefined,"media-dialog");
  const head=el("div",undefined,"head"),list=el("div",undefined,"media-results"),trail=[];
  const close=()=>{dialog.close();dialog.remove()};
  const back=button("← Назад",()=>{trail.pop();loadMedia(trail.at(-1))});
  head.append(el("h2","Выбор медиа"),back,button("Закрыть",close));dialog.append(head,list);
  dialog.addEventListener("cancel",e=>{e.preventDefault();close()});
  let request=0;
  async function loadMedia(ref){
    const seq=++request;back.disabled=!trail.length;list.replaceChildren(el("span","Загрузка…","muted"));
    try{
      const result=await api("browse-media",{entity_id:a.entity_id,...(ref?{ref}:{})});
      if(seq!==request||!dialog.isConnected)return;
      list.replaceChildren();
      for(const item of result.children){
        const line=el("div",undefined,"media-line");
        line.append(el("span",item.title,"media-info"));
        if(item.can_expand)line.append(button("Открыть",()=>{trail.push({media_content_id:item.media_content_id,media_content_type:item.media_content_type});loadMedia(trail.at(-1))}));
        if(item.can_play)line.append(button("Выбрать",()=>{
          a.data={media_content_id:item.media_content_id,media_content_type:item.media_content_type,title:item.title};
          close();update();renderEdit(action);
        }));
        list.append(line);
      }
      if(!result.children.length)list.append(el("span","Нет доступных медиа","muted"));
      if(result.truncated)list.append(el("span","Показаны первые 500 элементов","muted"));
    }catch(e){if(seq===request&&dialog.isConnected)list.replaceChildren(el("span",e.message,"problem"))}
  }
  document.body.append(dialog);dialog.showModal();loadMedia();
}
function mediaControls(a,t,row,action){
  const p=el("div",undefined,"params");
  p.append(el("span","Состояние: "+(liveStates[a.entity_id]??t.state??"—"),"muted"));
  if(a.operation==="volume"&&profileSelect(a,t,p,action,true)){
    const n=el("input");n.type="number";n.min=0;n.max=100;n.step=1;n.value=a.data.volume_pct??"";
    n.onchange=()=>{a.data.volume_pct=n.value===""?null:Number(n.value);update()};
    const label=el("label","Громкость %");label.append(n);p.append(label);
  }else if(a.operation==="play_media"){
    p.append(button(a.data.title?"Изменить медиа":"Выбрать медиа",()=>chooseMedia(a,action)));
    if(a.data.title)p.append(el("span",a.data.title,"muted"));
  }
  row.append(p);
}
const customDrafts=new WeakSet();
function profileSelect(a,t,p,action,volume=false){
  const saved=a.data.profile;
  if(a.sensorMode){
    const mode=a.sensorMode,title=mode==="day"?"дня":"ночи";
    const legacy=saved&&saved!=="current"&&saved!==mode;
    const kind=saved?(legacy?"legacy":"global"):(Object.keys(a.data).length||customDrafts.has(a)?"custom":"simple");
    const selector=selectOptions([["simple","ON/OFF"],["global","Глобальные параметры "+title],["custom","Свои параметры"],
      ...(legacy?[["legacy","Сохранённый профиль: "+(saved==="day"?"День":"Ночь")]]:[])],kind,"Источник параметров");
    selector.onchange=()=>{
      const color=a.data.color_source;
      customDrafts.delete(a);
      if(selector.value==="custom")customDrafts.add(a);
      a.data=selector.value==="global"?{profile:mode,...(color?{color_source:color}:{})}:{};
      update();renderEdit(action);
    };
    p.append(selector);
    if(!saved)return kind==="custom";
    if(t.cct&&t.rgb){
      const label=el("label","Источник цвета"),color=selectOptions([["","Выберите CCT или RGB"],["cct","CCT — температура"],["rgb","RGB — цвет"]],a.data.color_source||"","Источник цвета");
      color.required=true;
      color.onchange=()=>{if(color.value)a.data.color_source=color.value;else delete a.data.color_source;update();renderEdit(action)};
      label.append(color);p.append(label);
    }
    if(!model.home_profiles_ready)p.append(el("span","Глобальные параметры недоступны","problem"));
    return false;
  }
  const kind=saved==="current"?"current":saved||Object.keys(a.data).length||customDrafts.has(a)?"fixed":"simple";
  const mode=el("select");
  for(const [value,title] of [...(volume?[]:[["simple","ON/OFF"]]),["fixed","Фиксированные"],["current","День/Ночь"]]){
    const option=el("option",title);option.value=value;mode.append(option);
  }
  mode.value=volume&&kind==="simple"?"fixed":kind;
  mode.onchange=()=>{
    customDrafts.delete(a);
    const color=a.data.color_source;
    a.data=mode.value==="current"?{profile:"current"}:mode.value==="fixed"?{profile:"day"}:{};
    if(a.data.profile&&color&&!volume)a.data.color_source=color;
    update();renderEdit(action);
  };
  p.append(mode);
  if(mode.value==="fixed"){
    const select=el("select");
    for(const [value,title] of [["day","День"],["night","Ночь"],["custom","Свои"]]){
      const o=el("option",title);o.value=value;select.append(o);
    }
    select.value=saved==="day"||saved==="night"?saved:"custom";
    select.onchange=()=>{
      if(select.value==="custom")customDrafts.add(a);else customDrafts.delete(a);
      const color=a.data.color_source;
      a.data=select.value==="custom"?(volume?{volume_pct:t.volume_pct??null}:{}):{profile:select.value};
      if(a.data.profile&&color&&!volume)a.data.color_source=color;
      update();renderEdit(action);
    };
    p.append(select);
    if(select.value==="custom")return true;
  }
  if(a.data.profile){
    if(!volume&&t.cct&&t.rgb){
      const label=el("label","Источник цвета"),color=el("select");
      for(const [value,title] of [["","Выберите CCT или RGB"],["cct","CCT — температура"],["rgb","RGB — цвет"]]){
        const o=el("option",title);o.value=value;color.append(o);
      }
      color.value=a.data.color_source||"";
      color.required=true;
      color.onchange=()=>{if(color.value)a.data.color_source=color.value;else delete a.data.color_source;update();renderEdit(action)};
      label.append(color);p.append(label);
      if(!a.data.color_source)p.append(el("span","⚠ Укажите источник цвета для глобального профиля","problem"));
    }
    p.append(el("span",model.home_profiles_ready&&(a.data.profile!=="current"||model.home_mode)?"Глобальные параметры дома":"Глобальные параметры недоступны","muted"));
  }
  return false;
}
function lightProfileControls(a,t,row,action){
  const p=el("div",undefined,"params");
  if(a.operation==="off"){
    if(t.transition&&Object.hasOwn(a.data,"transition"))addParam(p,t,a,"transition","Transition, сек",0,60,.1);
    row.append(p);return;
  }
  if(!(t.brightness||t.cct||t.rgb)&&!Object.keys(a.data).length)return;
  if(profileSelect(a,t,p,action)){
if(a.operation!=="off"){if(t.brightness)addParam(p,t,a,"brightness_pct","Яркость %",0,100,1);if(t.cct&&Number.isInteger(t.min_kelvin)&&Number.isInteger(t.max_kelvin)&&!Object.hasOwn(a.data,"rgb_color"))addParam(p,t,a,"color_temp_kelvin","Kelvin",t.min_kelvin,t.max_kelvin,1);if(t.rgb&&!Object.hasOwn(a.data,"color_temp_kelvin")){const l=el("label"),c=el("input"),picker=el("input");c.type="checkbox";c.checked=Object.hasOwn(a.data,"rgb_color");picker.type="color";picker.value="#"+(a.data.rgb_color||[255,255,255]).map(v=>v.toString(16).padStart(2,"0")).join("");picker.disabled=!c.checked;c.onchange=()=>{if(c.checked)a.data.rgb_color=[1,3,5].map(i=>parseInt(picker.value.slice(i,i+2),16));else delete a.data.rgb_color;update();renderEdit(action)};picker.oninput=()=>{a.data.rgb_color=[1,3,5].map(i=>parseInt(picker.value.slice(i,i+2),16));update()};l.append(c,document.createTextNode("RGB"),picker);p.append(l)}}if(t.transition)addParam(p,t,a,"transition","Transition, сек",0,60,.1);
  }
  row.append(p);
}
function scheduleOperations(a,t){
  return assignmentOperations(a,t).filter(([op])=>!["toggle","play_pause","next","previous"].includes(op));
}
function sensorModeBlocks(a){
  if(a.modes)return a.modes;
  const when=a.when||"always";
  return Object.fromEntries(["day","night"].map(mode=>[mode,{
    enabled:when==="always"||when===mode,
    data:structuredClone(mode==="night"&&Object.hasOwn(a,"night_data")?a.night_data:a.data||{}),
    ...(a.off_delay_seconds!=null?{off_delay_seconds:a.off_delay_seconds}:{})
  }]));
}
function sensorAssignment(a){
  return {entity_id:a.entity_id,operation:"on",modes:sensorModeBlocks(a),...(a.off_policy&&a.off_policy!=="owned_only"?{off_policy:a.off_policy}:{})};
}
const modeEditors=new WeakMap();
function sensorModeIcon(mode){
  if(mode==="day"){
    const icon=treeIcon({icon:"lighting-brightness"});icon.classList.add("sensor-day-icon");return icon;
  }
  const icon=el("span",undefined,"target-icon sensor-night-icon");
  const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg"),path=document.createElementNS(ns,"path");
  svg.setAttribute("viewBox","0 0 24 24");svg.setAttribute("aria-hidden","true");
  path.setAttribute("d","M20.9 13.35A9 9 0 0 1 10.65 3.1 9 9 0 1 0 20.9 13.35Z");
  svg.append(path);icon.append(svg);return icon;
}
function sensorModeControls(action,a,t,row){
  if(!a.modes)Object.assign(a,sensorAssignment(a));
  const layout=el("div",undefined,"sensor-profile-layout"),grid=el("div",undefined,"sensor-profiles");
  for(const mode of ["day","night"]){
    const block=a.modes[mode],name=mode==="day"?pickerText("День","Day"):pickerText("Ночь","Night");
    const panel=el("div",undefined,"sensor-profile"),heading=el("div",undefined,"sensor-profile-heading");
    panel.dataset.mode=mode;
    const enabled=el("input");enabled.type="checkbox";enabled.checked=block.enabled;enabled.setAttribute("aria-label",name+" · "+pickerText("Активно","Active"));
    const label=el("label");label.append(enabled,document.createTextNode(pickerText("Активно","Active")));
    enabled.onchange=()=>{block.enabled=enabled.checked;update();renderEdit(action)};
    heading.append(sensorModeIcon(mode),el("strong",name),label);panel.append(heading);
    const settings=el("div",undefined,"sensor-profile-settings");
    settings.append(el("div",pickerText("Режим управления","Control mode"),"sensor-field-caption"));
    if(a.entity_id.startsWith("light.")){
      let editor=modeEditors.get(block);
      if(!editor){
        editor={entity_id:a.entity_id,operation:"on",sensorMode:mode,get data(){return block.data},set data(value){block.data=value}};
        modeEditors.set(block,editor);
      }
      lightProfileControls(editor,t,settings,action);
    }
    if(!settings.querySelector(".params")){
      const p=el("div",undefined,"params"),select=selectOptions([["simple","ON/OFF"]],"simple",pickerText("Режим управления","Control mode"));
      select.disabled=true;p.append(select);settings.append(p);
    }
    const timer=durationControl("Авто-OFF после отсутствия",block.off_delay_seconds,0,total=>{
      if(total===undefined)delete block.off_delay_seconds;else block.off_delay_seconds=total;
    });
    const timerBox=el("div",undefined,"sensor-profile-timer");timerBox.append(timer);
    if(!block.enabled){
      for(const control of [...settings.querySelectorAll("input,select,button"),...timerBox.querySelectorAll("input,select,button")])control.disabled=true;
      settings.classList.add("sensor-mode-inactive");timerBox.classList.add("sensor-mode-inactive");
    }
    panel.append(settings,timerBox);grid.append(panel);
  }
  const policy=selectOptions([["owned_only",pickerText("Только автоматически включённый","Only automatically switched on")],["any_on",pickerText("Независимо от способа включения","Regardless of how switched on")]],a.off_policy||"owned_only",pickerText("Выключать при отсутствии","Switch off on absence"));
  policy.onchange=()=>{if(policy.value==="owned_only")delete a.off_policy;else a.off_policy=policy.value;update()};
  const policyLabel=el("label",pickerText("Выключать при отсутствии","Switch off on absence"));policyLabel.append(policy);
  layout.append(policyLabel,grid);row.append(layout);
}
function assignmentRemoveButton(action,a){
  const remove=button("Удалить",()=>{draft.bindings[action]=draft.bindings[action].filter(x=>x.entity_id!==a.entity_id);if(!draft.bindings[action].length){delete draft.bindings[action];draft.disabled_actions=draft.disabled_actions.filter(x=>x!==action)}update();renderEdit(action)});
  if(editing?.sensor){
    remove.classList.add("sensor-remove");remove.type="button";
    remove.title=pickerText("Удалить назначение","Remove assignment");remove.setAttribute("aria-label",remove.title);
    const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg"),path=document.createElementNS(ns,"path");
    svg.setAttribute("viewBox","0 0 24 24");svg.setAttribute("aria-hidden","true");
    path.setAttribute("d","M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14M10 10v6m4-6v6");
    svg.append(path);remove.replaceChildren(svg);
  }
  return remove;
}
function assignedRow(action,a,container){const t=model.targets.find(t=>t.entity_id===a.entity_id),row=el("div",undefined,"assigned");row.append(targetIcon(t,a.entity_id),el("strong",(t?.name||a.entity_id)+" · "+a.entity_id));const op=el("select");for(const [v,n] of (editing?.sensor?[["on","ON"]]:editing?.schedule?scheduleOperations(a,t):assignmentOperations(a,t))){const o=el("option",n);o.value=v;op.append(o)}op.value=a.operation;op.onchange=()=>{a.operation=op.value;
if(a.entity_id.startsWith("cover.")){if(op.value==="position")a.data.position=50;else delete a.data.position}
else if(/^(climate|media_player)\./.test(a.entity_id))a.data=DHActionsAssignments.initialData(op.value,t);
if(op.value==="off"){delete a.off_delay_seconds;for(const k of Object.keys(a.data))if(k!=="transition")delete a.data[k];}update();renderEdit(action)};const test=lightTestControl(t,a.entity_id);if(test)row.append(test);if(!editing?.sensor)row.append(op);row.append(assignmentRemoveButton(action,a));if(!t){row.append(el("span","⚠ Сущность отсутствует","problem"));container.append(row);return}if(a.entity_id.startsWith("cover."))coverControls(action,a,t,row);if(a.entity_id.startsWith("climate."))climateControls(a,t,row);if(a.entity_id.startsWith("media_player."))mediaControls(a,t,row,action);if(editing?.sensor)sensorModeControls(action,a,t,row);
else if(a.entity_id.startsWith("light."))lightProfileControls(a,t,row,action);
if(!editing?.sensor&&!editing?.schedule&&/^(light|switch)\./.test(a.entity_id)&&["on","toggle"].includes(a.operation)){
  const p=el("div",undefined,"params");
  p.append(durationControl("Авто-OFF после включения",a.off_delay_seconds,1,total=>{
    if(total===undefined)delete a.off_delay_seconds;else a.off_delay_seconds=total;
  }));
  row.append(p);
}
container.append(row)}
function actionGroup(action,d){
  const keys=d?.key_actions?.[action];
  if(keys?.length===1)return keys[0];
  if(keys?.length>1)return [...keys].sort().join("+");
  if(/^(?:clicks?|press(?:es)?|taps?)_?\d+$/.test(action))return "Нажатия";
  const p=action.match(/^(button_[0-9]+)_/)||action.match(/_(button_[0-9]+)$/)||action.match(/^(s[0-9]+|[0-9]+)_(?:single|double|triple|tripple|quadruple|quintuple|hold|long)(?:_|$)/)||action.match(/_(left|right|center|plus|minus|both|s[0-9]+|[0-9]+)$/);
  return p?p[1]:"Нажатия";
}
function pressRank(action){
  if(/^\d+$/.test(action))return Number(action);
  const tokens=action.toLowerCase().split(/[_-]/);
  const names={single:1,double:2,triple:3,tripple:3,quadruple:4,quadrupel:4,quad:4,quintuple:5,quint:5,sextuple:6,septuple:7,octuple:8,nonuple:9,decuple:10};
  if(tokens.some(t=>["hold","long","longpress","long_press"].includes(t)))return Infinity;
  for(const t of tokens)if(Object.hasOwn(names,t))return names[t];
  const m=action.toLowerCase().replace(/^button_\d+_/,"").match(/(?:^|_)(\d+)(?:_?(?:clicks?|press(?:es)?|taps?|x))(?=_|$)|(?:^|_)(?:clicks?|press(?:es)?|taps?)_?(\d+)(?=_|$)/);
  if(m)return Number(m[1]||m[2]);
  if(tokens.includes("click")||tokens.includes("press")||tokens.includes("toggle"))return 1;
  return Number.MAX_SAFE_INTEGER;
}
function compareActions(a,b,d){
  return actionGroup(a,d).localeCompare(actionGroup(b,d),undefined,{numeric:true})||
    (pressRank(a)===pressRank(b)?0:pressRank(a)<pressRank(b)?-1:1)||a.localeCompare(b,undefined,{numeric:true});
}
function orderedActions(d){
  const possible=Object.keys(d.key_modes||{}).length?Object.keys(d.key_actions||{}):d.actions||[];
  return [...new Set([...possible.filter(a=>actionAllowed(d,a)),...Object.keys(d.bindings||{})])].sort((a,b)=>compareActions(a,b,d));
}

function keyAssignmentPicker(action,container){
  const existing=draft.bindings[action]||[];
  container.append(button(existing.length?"Изменить выбор сущностей":"+ Выбрать сущности",()=>{
    const usage={};
    for(const device of model.devices)for(const [press,assignments] of Object.entries(device.bindings))
      for(const item of assignments)(usage[item.entity_id]??=[]).push(device.name+" / "+press);
    openAssignmentPicker({items:model.targets,values:existing.map(a=>a.entity_id),
      areaId:draft.area_id,areaHint:draft.room,usage,renderAction:pickerTestAction,
      onConfirm:ids=>{
        if(JSON.stringify(ids)===JSON.stringify(existing.map(a=>a.entity_id)))return;
        if(ids.length){draft.bindings[action]=DHActionsAssignments.mergeAssignments(existing,ids,model.targets);draft.enabled=true}
        else{delete draft.bindings[action];draft.disabled_actions=draft.disabled_actions.filter(a=>a!==action)}
        update();renderEdit(action);
      }});
  }));

}
function keyEditorCommand(container,actions){
  if(!actions.length)return;
  const choose=selectOptions([["",pickerText("Добавить назначение","Add assignment")],...actions.map(a=>[a,a])],"",pickerText("Добавить назначение","Add assignment"));
  choose.onchange=()=>{
    if(!choose.value)return;
    const invalid=main.querySelector("input:invalid,select:invalid");if(invalid){invalid.reportValidity();choose.value="";return}
    keyEditorView={action:choose.value,entity:null,key:null};renderEdit();
  };
  container.append(choose);
}
function renderEdit(){
  if(editing?.schedule){renderScheduleEdit();return}
  if(editing?.sensor){renderSensorEdit();return}
  const view=keyEditorView??{action:null,entity:null,key:null};
  const {action,entity,key}=view;
  const target=entity?model.targets.find(t=>t.entity_id===entity):null;
  const keyTitle=key===null?null:pickerText("Клавиша ","Key ")+(keyNames[key]||key);
  const base=["keys",draft.id],group=action===null?key:actionGroup(action,draft),groupId=group===null?null:treeId(...base,"key",group),actionId=action===null?null:treeId(...base,"key",group,"action",action);
  const path=[];
  if(keyTitle)path.push({id:groupId,label:keyTitle});
  else if(groupId&&treeObjects.has(groupId))path.push({id:groupId,label:pickerText("Клавиша ","Key ")+(keyNames[group]||group)});
  if(actionId)path.push({id:actionId,label:action});
  if(entity)path.push({id:treeId(...base,"key",group,"action",action,"target",entity),label:target?.name||entity});
  main.replaceChildren();editorChrome(deviceTitle(draft),[],path,treeId(...base));
  const title=entity?(target?.name||entity):action||keyTitle||deviceTitle(draft);
  main.append(el("h2",title+(path.length?"":" · "+draft.room)));
  if(entity)main.append(el("p",entity,"muted"));
  if(action===null){
    if(key===null){
      const enabled=el("input");enabled.type="checkbox";enabled.checked=draft.enabled;
      enabled.onchange=()=>{draft.enabled=enabled.checked;update()};
      const l=el("label");l.append(enabled,document.createTextNode(pickerText("Включено","Enabled")));
      const controls=el("div",undefined,"editor-controls");controls.append(l);main.append(controls);
      if(Object.keys(draft.key_modes||{}).length){
        const keys=Object.keys(draft.key_modes);
        const choose=selectOptions([["",pickerText("Настроить клавишу","Configure key")],...keys.map(k=>[k,keyNames[k]||k])],"",pickerText("Настроить клавишу","Configure key"));
        choose.onchange=()=>{if(choose.value){keyEditorView={action:null,entity:null,key:choose.value};renderEdit()}};
        main.append(choose);
      }
    }else if(Object.hasOwn(draft.key_modes||{},key)){
      main.append(modeControls(key));
    }
    keyEditorCommand(main,orderedActions(draft).filter(a=>actionAllowed(draft,a)&&!(draft.bindings[a]||[]).length&&(key===null||actionGroup(a,draft)===key)));
    return;
  }
  if(physicalAction(draft,action)){
    const row=el("div",undefined,"assigned");
    row.append(el("span",action+pickerText(" · удалите прежнее назначение перед сохранением"," · remove the previous assignment before saving"),"problem"),
      button(pickerText("Удалить назначение","Remove assignment"),()=>{delete draft.bindings[action];draft.disabled_actions=draft.disabled_actions.filter(x=>x!==action);update();renderEdit()}));
    main.append(row);return;
  }
  const allowed=actionAllowed(draft,action),existing=draft.bindings[action]||[];
  const panel=el("section",undefined,"action action-editor");panel.dataset.action=action;
  if(entity===null&&existing.length){
    const c=el("input");c.type="checkbox";c.checked=!draft.disabled_actions.includes(action);
    c.onchange=()=>{draft.disabled_actions=c.checked?draft.disabled_actions.filter(x=>x!==action):[...draft.disabled_actions,action];update()};
    const l=el("label");l.append(c,document.createTextNode(pickerText("Назначение активно","Assignment enabled")));panel.append(l);
  }
  for(const a of existing)if(entity===null||a.entity_id===entity)assignedRow(action,a,panel);
  if(entity!==null&&!existing.some(a=>a.entity_id===entity))panel.append(el("p",pickerText("Назначение удалено в черновике. Сохраните или отмените изменения.","Assignment removed in draft. Save or cancel changes."),"muted"));
  if(entity===null&&allowed)keyAssignmentPicker(action,panel);
  if(!allowed)panel.append(el("p",pickerText("Действие недоступно","Action unavailable"),"problem"));
  main.append(panel);
}
function restoreSavedEditor(ids,scroll){
  const id=ids.find(id=>id&&treeObjects.has(id));
  if(!id)return;
  activeTree?.reveal(id);
  activeTree?.update({selectedId:id});
  treeObjects.get(id)();
  if(editorArea?.content)editorArea.content.scrollTop=scroll.outer;
  main.scrollTop=scroll.inner;
  workbench?.saveState();
}
async function save(){if(saving)return;const previous=activeTree?.getState().selectedId,scroll={outer:editorArea?.content.scrollTop||0,inner:main.scrollTop};saving=true;editorActions?.setDisabled("save",true);try{
  const invalid=main.querySelector(".duration-control input:invalid")||main.querySelector(".params select:invalid");
  if(invalid){invalid.reportValidity();return}
  if(section==="lights"){
    if(!lightsDraft||!dirty||model.lights_error)return;
    const invalid=main.querySelector("input:invalid");if(invalid){invalid.reportValidity();return}
    const view=lightingView, id=view?.ids[0];
    const selected=id&&lightingPolicy(lightsDraft[id],lightTarget(id))[view.f];
    await api("save-lights",{revision:lightsRevision,lights:lightsDraft});
    lightsDraft=null;lightingView=null;dirty=false;notice.textContent=pickerText("Сохранено","Saved");await load();
    const leaf=selected&&id?treeId("lights",view.f,selected.mode,lightArea(lightTarget(id)),"target",id):null;
    restoreSavedEditor([leaf,previous,treeId("lights",view.f,view.m),treeId("lights",view.f)],scroll);
    return;
  }
  if(editing?.schedule){
    const config={entity_id:draft.id,name:draft.name.trim(),enabled:draft.enabled,trigger:draft.trigger,catch_up:!!draft.catch_up,assignments:draft.bindings.schedule||[]};
    await api("save-schedule",{revision:draft.revision,config});
    const revealId=treeId("schedules",config.entity_id);
    editing=null;draft=null;dirty=false;notice.textContent="Сохранено";await load();restoreSavedEditor([previous,revealId],scroll);return;
  }
  if(editing?.sensor){
    const config={entity_id:draft.id,enabled:draft.enabled,assignments:draft.bindings.presence||[]};
    config.lux_enabled=draft.lux_enabled;
    if(draft.lux_enabled){
      const source=main.querySelector(".lux-source"),threshold=main.querySelector(".lux-threshold");
      if(!source?.value){source?.reportValidity();return}
      if(!threshold?.checkValidity()){threshold?.reportValidity();return}
    }
    if(draft.lux_entity_id&&Number.isFinite(draft.lux_threshold)&&draft.lux_threshold>=0&&draft.lux_threshold<=1000000){
      config.lux_entity_id=draft.lux_entity_id;config.lux_threshold=draft.lux_threshold;
    }
    await api("save-sensor",{revision:draft.revision,config});
    const revealId=treeId("sensors",config.entity_id);
    editing=null;draft=null;dirty=false;notice.textContent="Сохранено";await load();restoreSavedEditor([previous,revealId],scroll);return;
  }
  for(const [key,policy] of Object.entries(draft.keep_mode||{}))
    if(policy==="decoupled"&&editing.keep_mode?.[key]!=="decoupled")
      throw Error("Выберите, удерживать ON или OFF: "+(keyNames[key]||key));
  await api("save",{id:draft.id,revision:draft.revision,enabled:draft.enabled,bindings:draft.bindings,disabled_actions:draft.disabled_actions,...(Object.keys(draft.key_modes||{}).length?{keep_mode:draft.keep_mode||{},relay_timers:draft.relay_timers||{}}:{})});
  const root=["keys",draft.id],v=keyEditorView||{},group=v.action?actionGroup(v.action,draft):v.key;
  const keyPath=[...root,"key",group],actionPath=[...keyPath,"action",v.action];
  const ids=[v.entity?treeId(...actionPath,"target",v.entity):null,v.action?treeId(...actionPath):null,group?treeId(...keyPath):null,treeId(...root)];
  dirty=false;editing=null;keyEditorView=null;notice.textContent="Сохранено";await load();restoreSavedEditor(ids,scroll)}catch(e){notice.textContent=e.message}finally{saving=false;editorActions?.setDisabled("save",section==="lights"&&(!dirty||!!model.lights_error))}}
scan.onclick=async()=>{busy=true;scan.disabled=true;try{await api("scan",{});notice.textContent="Сканирование запущено"}catch(e){notice.textContent=e.message}finally{busy=false;await load()}};
function selectSection(next){return workbench.navigate(next)}
function mountSection(id,{explorer,editor,state,onDispose}){
  section=id;explorerArea=explorer;editorArea=editor;
  if(state.selectedId!==undefined||state.expandedIds!==undefined)treeMemory.set(id,state);
  main.hidden=false;main.replaceChildren();editor.content.append(main);
  breadcrumbs=DHLibUI.mountBreadcrumbs({target:editor.breadcrumbs,locale:pickerLocale,
    items:[{id:"section",label:()=>sectionLabel(id)}],onSelect:id=>treeObjects.has(id)?selectTreeNode(id):goBack()});
  if(id==="parameters"){
    const target=el("div",undefined,"management-host");
    editor.content.append(target);
    management=DHLibUI.mountAppManagement({target,product:"digitalhouses_actions_app",locale:pickerLocale,
      state:model?.app_management??{installed_version:model?.version,operation:"idle"},timeZone:model?.ha_timezone,
      onRestart:/-dev\.[1-9][0-9]*$/.test(model?.version??"")?undefined:async()=>{
        if(dirty||(intervalDraft!==null||cctStepDraft!==null)||draftProtected())return false;
        return api("restart",{confirmed:true});
      }});
  }
  if(model)renderList();else main.append(el("p",pickerText("Загрузка…","Loading…"),"muted"));
  onDispose(()=>{closeTree();clearEditorChrome();breadcrumbs?.destroy();breadcrumbs=null;management?.destroy();management=null;main.remove();editorArea=explorerArea=null});
  return {getState:()=>activeTree?.getState()??treeMemory.get(id)??{}};
}
function initWorkbench(){
  shell=DHLibUI.mount({target:document.querySelector("#app-header"),title:"DH Actions",locale:pickerLocale,theme:pickerTheme,layout:"workbench",
    items:[{id:"log",href:"log",labelKey:"log"}],onRefresh:async()=>{
      if(refreshBusy)return;refreshBusy=true;updateShell();
      try{await api("refresh",{});await load()}catch(e){notice.textContent=e.message}finally{refreshBusy=false;updateShell()}
    }});
  document.querySelector(".dh-lib-ui-language").id="picker-language";
  document.querySelector(".dh-lib-ui-theme-select").id="picker-theme";
  document.querySelector(".dh-lib-ui-version").id="app-version";
  document.querySelector(".dh-lib-ui-nav-log").addEventListener("click",event=>{if(!allowDiscard())event.preventDefault();else clearDraft()});
  workbench=DHLibUI.mountWorkbench({target:document.querySelector("#workbench-host"),product:"digitalhouses_actions_app",
    locale:pickerLocale,initialSection:"keys",defaultWidth:380,
    sections:Object.entries(sectionLabels).map(([id])=>({id,label:()=>sectionLabel(id),iconName:({keys:"keyboard",sensors:"sensor",schedules:"calendar",lights:"light",parameters:"settings"})[id],
      placement:id==="parameters"?"bottom":"top",explorer:["keys","sensors","schedules","lights"].includes(id),mount:ctx=>mountSection(id,ctx)})),
    onBeforeNavigate:()=>{if(!allowDiscard())return false;clearDraft();return true}});
  const navIds=["devices-nav","sensors-nav","schedules-nav","lights-nav","parameters-nav"];
  document.querySelectorAll(".dh-lib-ui-activity-item").forEach((node,i)=>node.id=navIds[i]);
  const tools=document.querySelector("#workbench-tools");tools.hidden=false;workbench.summary.append(tools);
}
window.addEventListener("beforeunload",event=>{if(dirty||(intervalDraft!==null||cctStepDraft!==null)||saving||lightsBusy){event.preventDefault();event.returnValue=""}});
function triggerLabel(trigger){
  if(trigger.kind==="time")return trigger.time;
  const n=trigger.offset_minutes;
  return (trigger.kind==="sunrise"?pickerText("Восход","Sunrise"):pickerText("Закат","Sunset"))+(n?" "+(n>0?"+":"−")+Math.abs(n)+pickerText(" мин."," min."):"");
}

function openSchedule(schedule,isNew=false){
  editing={...schedule,schedule:true,isNew};
  draft={id:schedule.entity_id,name:schedule.name,enabled:schedule.enabled,catch_up:!!schedule.catch_up,trigger:structuredClone(schedule.trigger),
         bindings:{schedule:structuredClone(schedule.assignments).map(a=>({...a,data:a.data||{}}))},revision:model.revision,disabled_actions:[]};
  dirty=false;renderScheduleEdit();
}
function renderScheduleEdit(){
  main.replaceChildren();
  editorChrome(draft.name||pickerText("Новое расписание","New schedule"),editing.isNew?[]:[{id:"delete",label:()=>pickerText("Удалить","Delete"),destructive:true,onClick:async()=>{
    if(draftProtected()||!confirm("Удалить расписание "+editing.name+"?"))return;
    try{await api("delete-schedule",{revision:draft.revision,entity_id:draft.id});clearDraft();clearEditorChrome();await load()}catch(e){notice.textContent=e.message}
  }}]);
  const name=el("input");name.type="text";name.maxLength=100;name.value=draft.name;name.placeholder="Например: Шторы утром";
  name.oninput=()=>{draft.name=name.value;update()};
  const nl=el("label","Название");nl.append(name);
  const enabled=el("input");enabled.type="checkbox";enabled.checked=draft.enabled;enabled.onchange=()=>{draft.enabled=enabled.checked;update()};
  const en=el("label");en.append(enabled,document.createTextNode("Включено"));
  const settings=el("div",undefined,"schedule-settings");settings.append(nl,en);
  const trigger=selectOptions([["time",pickerText("По времени","Time")],["sunrise",pickerText("По восходу","Sunrise")],["sunset",pickerText("По закату","Sunset")]],draft.trigger.kind,"Ежедневно");
  trigger.onchange=()=>{draft.trigger=trigger.value==="time"?{kind:"time",time:"08:00"}:{kind:trigger.value,offset_minutes:0};update();renderScheduleEdit()};
  const tl=el("label","Ежедневно");tl.append(trigger);settings.append(tl);
  if(draft.trigger.kind==="time"){
    const time=el("input");time.type="time";time.value=draft.trigger.time;time.onchange=()=>{draft.trigger.time=time.value;update()};
    const label=el("label","Время");label.append(time);settings.append(label);
  }else{
    const n=el("input");n.type="number";n.min=-720;n.max=720;n.step=1;n.value=draft.trigger.offset_minutes;
    n.oninput=()=>{draft.trigger.offset_minutes=n.value===""?null:Number(n.value);update()};
    const label=el("label","Смещение, мин.");label.append(n);settings.append(label,el("span","− раньше, + позже","muted"));
  }
  const recovery=el("input");recovery.type="checkbox";recovery.checked=draft.catch_up;
  const incompatible=(draft.bindings.schedule||[]).some(a=>! /^(light|switch)\./.test(a.entity_id)||!["on","off"].includes(a.operation));
  recovery.disabled=incompatible&&!draft.catch_up;
  recovery.onchange=()=>{draft.catch_up=recovery.checked;update();renderScheduleEdit()};
  const recoveryLabel=el("label");recoveryLabel.append(recovery,document.createTextNode("Выполнять пропущенное при перезапуске HAOS"));
  settings.append(recoveryLabel,el("span",incompatible?"Компенсация доступна только для Light/Switch ON/OFF.":"Однократно после готовности системы; только последнее актуальное событие за 24 ч.","muted"));
  settings.append(el("span",model.schedule_timezone?"Часовой пояс HA: "+model.schedule_timezone:"Часовой пояс HA недоступен","muted"));
  main.append(settings,el("h2","Действия"));
  const action="schedule",existing=draft.bindings[action]||[];
  for(const a of existing)assignedRow(action,a,main);
  main.append(button(existing.length?"Изменить выбор сущностей":"+ Выбрать сущности",()=>{
    const eligible=t=>/^(light|switch)\./.test(t.entity_id)||(!draft.catch_up&&/^(cover|climate|media_player)\./.test(t.entity_id)&&(t.operations||[]).some(op=>!["toggle","play_pause","next","previous"].includes(op)));
    openAssignmentPicker({items:model.targets.filter(t=>eligible(t)||existing.some(a=>a.entity_id===t.entity_id)),
      values:existing.map(a=>a.entity_id),renderAction:pickerTestAction,onConfirm:ids=>{
        const old=new Set(existing.map(a=>a.entity_id));
        draft.bindings[action]=DHActionsAssignments.mergeAssignments(existing,ids,model.targets).map(a=>{
          if(old.has(a.entity_id))return a;
          const t=model.targets.find(t=>t.entity_id===a.entity_id);
          const op=scheduleOperations(a,t)[0]?.[0];
          return {...a,operation:op,data:DHActionsAssignments.initialData(op,t)};
        });
        update();renderScheduleEdit();
      }});
  }));
}

async function deleteSensor(sensor){
  if(!allowDiscard()||!confirm(pickerText("Удалить настройки датчика из DH Actions? ","Remove sensor settings from DH Actions? ")+(sensor.name||sensor.entity_id)))return;
  const revision=editing?.sensor&&editing.entity_id===sensor.entity_id?draft.revision:model.revision;
  saving=true;
  try{
    await api("delete-sensor",{revision,entity_id:sensor.entity_id});
    clearDraft();clearEditorChrome();activeTree?.update({selectedId:null});treeMemory.set(section,{...treeMemory.get(section),selectedId:null});
    await load();
  }catch(e){notice.textContent=e.message}finally{saving=false}
}
function openSensor(sensor,target=null){
  sensorEditorTarget=target;
  editing={...sensor,sensor:true};
  const c=structuredClone(sensor.config);
  draft={id:sensor.entity_id,room:sensor.area,area_id:sensor.area_id,enabled:c.enabled,
         bindings:{presence:c.assignments.map(sensorAssignment)},revision:model.revision,
         disabled_actions:[],lux_enabled:c.lux_enabled??!!c.lux_entity_id,lux_entity_id:c.lux_entity_id||(sensor.lux_sources?.length===1?sensor.lux_sources[0].entity_id:undefined),lux_threshold:c.lux_threshold};
  dirty=false;renderSensorEdit();
}
function appendTargetLinks(container,eid){
  const box=el("article",undefined,"target-links");
  box.append(el("h2",treeText("Связи объекта","Object bindings")));
  const sections=[
    [treeText("Клавиши","Keys"),model.devices.flatMap(d=>Object.entries(d.bindings||{}).filter(([,as])=>as.some(a=>a.entity_id===eid)).map(([press])=>(d.ha_name||d.name)+" · "+press))],
    [treeText("Датчики","Sensors"),(model.sensors||[]).filter(s=>s.config.assignments.some(a=>a.entity_id===eid)).map(s=>s.name||s.entity_id)],
    [treeText("Расписания","Schedules"),(model.schedules||[]).filter(s=>s.assignments.some(a=>a.entity_id===eid)).map(s=>s.name)],
    [treeText("Освещение","Lighting"),Object.entries(lightingPolicy(model.lights?.[eid],lightTarget(eid))).filter(([,v])=>v?.mode).map(([f,v])=>fieldLabel(f)+" · "+modeLabel(v.mode))]
  ];
  for(const [label,entries] of sections){
    const line=el("div",undefined,"target-link-row");line.append(el("strong",label),el("span",entries.length?entries.join(" · "):"—"));box.append(line);
  }
  container.append(box);
}
function sensitivityShape(fields){return JSON.stringify((fields||[]).map(({actual,target,online,...f})=>f))}
function refreshSensitivityPanel(){
  let panel=main.querySelector(".sensor-sensitivity");
  if(!panel||!editing?.sensor||sensorEditorTarget)return;
  const sensor=model.sensors.find(s=>s.entity_id===editing.entity_id);
  if(!sensor)return;
  if(panel.dataset.shape!==sensitivityShape(sensor.sensitivity)&&!busy){
    const next=sensorSensitivityPanel(sensor);panel.replaceWith(next);panel=next;
  }
  markIcon(panel.querySelector(".standard-motion"),model.sensor_runtime_ready?sensor.state:"unavailable");
  panel.querySelector(".sensor-presence").textContent=model.sensor_runtime_ready&&knownState(sensor.state)?sensor.state.toUpperCase():"—";
  for(const block of panel.querySelectorAll("[data-sensitivity]")){
    const f=sensor.sensitivity?.find(f=>f.property===block.dataset.sensitivity);
    const actual=block.querySelector(".sensitivity-actual");
    actual.textContent=f?.actual==null?"—":String(f.actual)+(f.unit||"");
    actual.classList.toggle("problem",f?.actual!=null&&f?.target!=null&&f.actual!==f.target);
    block.querySelector(".sensitivity-target").textContent=f?.target==null?"—":String(f.target)+(f.unit||"");
    const apply=block.querySelector("button");if(apply)apply.disabled=!f||f.type==="unavailable"||draftProtected()||!block.querySelector(".sensitivity-value").checkValidity();
  }
}
function sensorSensitivityPanel(sensor){
  const panel=el("article",undefined,"sensor-sensitivity");panel.dataset.shape=sensitivityShape(sensor.sensitivity);
  const head=el("div",undefined,"sensor-presence-row");
  head.append(motionIcon(sensor.state),el("strong",treeText("Присутствие","Presence")),el("span",undefined,"sensor-presence"));
  panel.append(head);
  const fields=sensor.sensitivity||[];
  if(fields.length)panel.append(el("h2",treeText("Чувствительность обнаружения","Detection sensitivity")));
  for(const f of fields){
    const block=el("div",undefined,"sensitivity-block");block.dataset.sensitivity=f.property;
    if(fields.length>1)block.append(el("strong",f.property));
    const values=el("div",undefined,"sensitivity-readings");
    values.append(el("span",treeText("Факт: ","Actual: ")),el("strong",undefined,"sensitivity-actual"),el("span",treeText("Сохранено: ","Saved target: ")),el("strong",undefined,"sensitivity-target"));
    block.append(values);
    if(f.type==="unavailable"){block.append(el("p",treeText("Параметр недоступен","Parameter unavailable"),"muted"));panel.append(block);continue}
    const input=el(f.type==="enum"?"select":"input",undefined,"sensitivity-value");
    input.setAttribute("aria-label",treeText("Целевая чувствительность","Target sensitivity"));
    const initial=f.target??f.actual;
    const controls=el("div",undefined,"sensitivity-controls");
    if(f.type==="enum"){
      const placeholder=el("option","—");placeholder.value="";placeholder.disabled=true;input.append(placeholder);
      for(const v of f.values){const o=el("option",v);o.value=v;input.append(o)}
      input.value=initial??"";
    }else{
      input.type="number";input.min=f.min;input.max=f.max;input.step=f.step??"any";input.value=initial??"";
      const slider=el("input");slider.type="range";slider.min=f.min;slider.max=f.max;slider.step=f.step??"any";slider.value=initial??f.min;
      slider.setAttribute("aria-label",treeText("Чувствительность","Sensitivity"));
      slider.oninput=()=>{input.value=slider.value;refreshSensitivityPanel()};
      input.oninput=()=>{if(input.checkValidity())slider.value=input.value;refreshSensitivityPanel()};
      controls.append(slider);
    }
    input.required=true;
    input.onchange=()=>refreshSensitivityPanel();
    const result=el("p",undefined,"muted");
    const apply=button(treeText("Применить","Apply"),async()=>{
      if(draftProtected()||!input.reportValidity())return;
      if(dirty){result.textContent=treeText("Сначала сохраните настройки автоматизации.","Save automation settings first.");return}
      const value=f.type==="enum"?input.value:Number(input.value);
      busy=true;apply.disabled=true;
      try{
        const response=await api("apply-sensitivity",{revision:model.revision,entity_id:sensor.entity_id,property:f.property,value});
        await load();draft.revision=model.revision;
        const nodeId=treeId("sensors",sensor.entity_id);activeTree?.reveal(nodeId);activeTree?.update({selectedId:nodeId});workbench?.saveState();
        result.textContent=response.result==="sent"?treeText("Цель сохранена · ожидается факт","Target saved · awaiting feedback"):response.result==="same"?treeText("Цель сохранена · соответствует факту","Target saved · already matches"):response.result==="offline"?treeText("Цель сохранена · датчик недоступен","Target saved · sensor unavailable"):treeText("Цель сохранена · команда не отправлена","Target saved · command not sent");
      }catch(e){result.textContent=e.message}
      finally{busy=false;refreshSensitivityPanel()}
    });
    controls.append(input);if(f.unit)controls.append(el("span",f.unit));controls.append(apply);block.append(controls,result);panel.append(block);
  }
  return panel;
}
function renderSensorEdit(){
  main.replaceChildren();
  const sourceId=treeId("sensors",editing.entity_id);
  if(sensorEditorTarget){
    const eid=sensorEditorTarget,t=model.targets.find(t=>t.entity_id===eid);
    editorChrome(editing.name||editing.entity_id,[],[{id:treeId("sensors",editing.entity_id,"target",eid),label:t?.name||eid}],sourceId);
    const a=(draft.bindings.presence||[]).find(a=>a.entity_id===eid);
    main.append(el("h2",t?.name||eid),el("p",eid,"muted"));
    if(a)assignedRow("presence",a,main);
    else main.append(el("p",treeText("Назначение будет удалено после сохранения.","Assignment will be removed after Save."),"muted"));
    appendTargetLinks(main,eid);
    return;
  }
  editorChrome(targetLabel(editing.entity_id,editing),configuredSensor(editing)?[{id:"delete",label:()=>pickerText("Удалить","Delete"),destructive:true,onClick:()=>deleteSensor(editing)}]:[],[],sourceId);
  main.append(sensorSensitivityPanel(model.sensors.find(s=>s.entity_id===editing.entity_id)||editing));
  refreshSensitivityPanel();
  main.append(el("p","Автоматическое включение при обнаружении. Таймер запускается после отсутствия.","muted"));
  const enable=el("input");enable.type="checkbox";enable.checked=draft.enabled;enable.onchange=()=>{draft.enabled=enable.checked;update()};
  const l=el("label");l.append(enable,document.createTextNode("Включено"));main.append(l);
  const lux=editing.lux_sources||[];
  if(lux.length||draft.lux_entity_id){
    const toggle=el("input");toggle.type="checkbox";toggle.checked=draft.lux_enabled;
    toggle.onchange=()=>{draft.lux_enabled=toggle.checked;update();renderSensorEdit()};
    const label=el("label");label.append(toggle,document.createTextNode(pickerText("Учитывать освещённость","Consider illuminance")));main.append(label);
  }
  if(draft.lux_enabled){
    const p=el("div",undefined,"params");
    const choices=lux.map(x=>[x.entity_id,targetLabel(x.entity_id,x)]);
    if(draft.lux_entity_id&&!choices.some(x=>x[0]===draft.lux_entity_id))choices.push([draft.lux_entity_id,"⚠ "+draft.lux_entity_id]);
    const select=selectOptions([["","Выбрать Lux"],...choices],draft.lux_entity_id||"","Источник Lux");
    select.classList.add("lux-source");select.required=true;
    select.onchange=()=>{draft.lux_entity_id=select.value;update();renderSensorEdit()};
    p.append(select);
    if(draft.lux_entity_id){
      const threshold=el("input");threshold.type="number";threshold.min=0;threshold.max=1000000;threshold.step="any";threshold.required=true;threshold.classList.add("lux-threshold");threshold.value=draft.lux_threshold??"";
      threshold.oninput=()=>{draft.lux_threshold=threshold.value===""?null:Number(threshold.value);update()};
      const label=el("label","Включать при Lux ниже, lx");label.append(threshold);p.append(label);
    }
    main.append(p);
  }
  main.append(el("h2","При обнаружении присутствия"));
  const action="presence",existing=draft.bindings[action]||[];
  for(const a of existing)assignedRow(action,a,main);
  main.append(button(existing.length?"Изменить выбор сущностей":"+ Выбрать сущности",()=>{
    openAssignmentPicker({items:model.targets.filter(t=>(!t.group&&t.integration!=="group")||t.sensor_group_supported||existing.some(a=>a.entity_id===t.entity_id)),values:existing.map(a=>a.entity_id),domains:["light","switch"],
      areaId:draft.area_id,areaHint:draft.room,renderAction:pickerTestAction,
      onConfirm:ids=>{
        const oldIds=new Set(existing.map(a=>a.entity_id));
        draft.bindings[action]=DHActionsAssignments.mergeAssignments(existing,ids,model.targets).map(a=>{
          const result=sensorAssignment(a);
          if(!oldIds.has(a.entity_id)){
            for(const block of Object.values(result.modes))block.off_delay_seconds=0;
          }
          return result;
        });
        if(ids.length)draft.enabled=true;update();renderSensorEdit();
      }});
  }));
}
// Incremental journal feed: no additional HA/MQTT calls, no full catalog reload.
const logPanel=document.querySelector("#log-panel"),logButton=document.querySelector("#toggle-log"),logRows=document.querySelector("#log-rows");
let generation=null,cursor=0,logTimezone=null,logBusy=false,logOpen=false;
let journal=new Map(),logNodes=new Map(),liveStates={},recent=new Map();
function stamp(at){
  try{
    const f=new Intl.DateTimeFormat("en-GB",{timeZone:logTimezone||"UTC",hourCycle:"h23",hour:"2-digit",minute:"2-digit",second:"2-digit",day:"2-digit",month:"2-digit",year:"2-digit"});
    const p=Object.fromEntries(f.formatToParts(new Date(at)).map(x=>[x.type,x.value]));
    return p.hour+":"+p.minute+":"+p.second+" "+p.day+"/"+p.month+"/"+p.year;
  }catch(_){return at}
}
function markIcon(node,state){
  if(!node)return;
  node.classList.toggle("is-on",["on","open","opening","playing","buffering"].includes(state));node.classList.toggle("is-off",["off","closed","closing","idle","paused","standby"].includes(state));
  node.classList.toggle("is-unknown",!knownState(state));
}
function applyLiveState(){
  updateTree();

  for(const wrap of document.querySelectorAll(".light-test"))updateTestControl(wrap);
  for(const [k,v] of recent)if(v<=Date.now())recent.delete(k);
}
function logLightParameters(p){
  const values=[];
  if(p.brightness_pct!=null)values.push("Яркость "+p.brightness_pct+"%");
  if(p.color_temp_kelvin!=null)values.push("CCT "+p.color_temp_kelvin+" K");
  if(Array.isArray(p.rgb_color))values.push("RGB ("+p.rgb_color.join(", ")+")");
  if(Array.isArray(p.xy_color))values.push("XY ("+p.xy_color.join(", ")+")");
  if(Array.isArray(p.hs_color))values.push("HS ("+p.hs_color.join(", ")+")");
  if(p.transition!=null)values.push("переход "+p.transition+" с");
  return values.join(" · ");
}
function renderLogRow(row){
  const n=el("div",undefined,"log-row");
  n.append(el("span",stamp(row.at),"log-time"),el("span",row.device+" · "+row.action+"."));n.title=row.network;
  for(const [eid,t] of Object.entries(row.targets)){
    const item=el("span",undefined,"log-target"),target=model?.targets.find(x=>x.entity_id===eid);
    const ico=targetIcon(target,eid);markIcon(ico,t.observed||t.before);
    const before=(t.before||"?").toUpperCase(),desired=(t.desired||"?").toUpperCase();
    const confirmed=t.status==="confirmed",sent=["sent","confirmed","timeout","superseded","accepted"].includes(t.status);
    const params=logLightParameters(t.parameters||{});
    const change=params&&sent?(before===desired?"":before+" ⇢ "+desired+" · ")+"Запрошено: "+params
      :confirmed?before+" → "+desired:sent?before+" ⇢ "+desired:t.status==="queued"?"…":"пропущено";
    const mark=confirmed?"✓✓":sent?"✓"+(["timeout","superseded"].includes(t.status)?" ⚠":""):t.status==="queued"?"…":"⚠";
    const check=el("span",mark,"log-check "+(confirmed?"":t.status==="sent"?"sent":"problem"));
    check.title={confirmed:"Получено наблюдаемое состояние; не физический ACK",sent:"Команда отправлена, ожидается состояние",accepted:"Команда принята; завершение не подтверждено",timeout:"Нет подтверждения в допустимый срок",superseded:"Заменена более новой командой",queued:"В очереди",skipped:"Пропущено"}[t.status]||"";
    if(target?.group&&confirmed)check.title="Состояние группы Z2M получено; не подтверждение каждого участника (возможен optimistic state)";
    item.title=t.reason||check.title;item.append(ico,el("span",eid.split(".")[1]||eid),el("span",change),check);
    if(t.dispatch_ms!=null)item.append(el("span","Отправка: "+t.dispatch_ms+" мс","muted"));
    if(confirmed){
      const details=t.observed_parameters?logLightParameters(t.observed_parameters):"";
      const duration=t.confirmation_ms!=null?t.confirmation_ms+" мс":"время неизвестно";
      item.append(el("span","Подтверждение: "+duration+(details?" · "+details:""),"muted"));
    }
    if(confirmed&&t.observed_parameters){
      if(target?.group)item.append(el("span","отчёт группы","muted"));
    }
    if(params&&t.status==="accepted")item.append(el("span",t.expected_parameters?"ожидание параметров":"параметры не подтверждены","muted"));
    if(t.status==="skipped"&&t.reason)item.append(el("span",t.reason,"muted"));
    if(["timeout","superseded"].includes(t.status))item.append(el("span",t.reason||(t.status==="timeout"?"Нет подтверждения":"Заменено новой командой"),"muted"));
    n.append(item);
  }
  if(row.reason)n.append(el("span",row.reason,"muted"));
  return n;
}
function renderAllLog(){
  logNodes.clear();logRows.replaceChildren();
  for(const row of [...journal.values()].sort((a,b)=>b.id-a.id)){
    const n=renderLogRow(row);logNodes.set(row.id,n);logRows.append(n);
  }
}
async function pollLog(){
  if(logBusy)return;logBusy=true;
  try{
    const data=await api("action-log?cursor="+cursor+"&generation="+encodeURIComponent(generation||""));
    const changedZone=data.timezone!==logTimezone;
    logTimezone=data.timezone;liveStates=data.states||{};
    if(data.reset){
      journal.clear();recent.clear();logNodes.clear();logRows.replaceChildren();
      for(const [id,rid] of testRequests)if(rid!==null)testRequests.delete(id);
    }
    generation=data.generation;cursor=data.cursor;
    for(const [id] of journal)if(id<data.oldest){journal.delete(id);logNodes.get(id)?.remove();logNodes.delete(id)}
    for(const row of data.rows){
      const isNew=!journal.has(row.id);
      journal.set(row.id,row);
      if(row.action==="TEST")for(const eid of Object.keys(row.targets))
        if(testRequests.get(eid)===row.id)testRequests.delete(eid);
      if(isNew&&Date.now()-new Date(row.at).getTime()<2000){
        recent.set(JSON.stringify([row.network,row.device,row.action]),new Date(row.at).getTime()+2000)
      }
      if(logOpen&&!changedZone){
        const n=renderLogRow(row),old=logNodes.get(row.id);
        if(old)old.replaceWith(n);else logRows.prepend(n);
        logNodes.set(row.id,n)
      }
    }
    if(logOpen&&changedZone)renderAllLog();
    const mode=({day:"День",night:"Ночь"})[model?.home_mode]||"режим неизвестен";
    const globals=model?.home_profiles_ready?"профили OK":"нет профилей";
    const auto=model?.auto_day_night?"авто ON":"авто OFF";
    document.querySelector("#log-info").textContent=journal.size+" / "+data.limit+" · "+(logTimezone||"UTC (HA timezone недоступен)")+" · "+mode+" · "+globals+" · "+auto+" · "+(data.storage_error?"SQLite ⚠ RAM":data.storage==="sqlite"?"SQLite":"RAM");
    applyLiveState();
  }catch(e){document.querySelector("#log-info").textContent="Нет связи: "+e.message}
  finally{logBusy=false}
}
logButton.onclick=()=>{
  logOpen=!logOpen;logPanel.hidden=!logOpen;
  logButton.classList.toggle("active",logOpen);logButton.setAttribute("aria-expanded",String(logOpen));
  document.querySelector("#workspace").classList.toggle("log-open",logOpen);
  if(logOpen){renderAllLog();pollLog()}
};
document.querySelector("#export-log").onclick=async()=>{
  try{
    const doc=await api("action-log/export"),blob=new Blob([JSON.stringify(doc,null,2)],{type:"application/json"});
    const url=URL.createObjectURL(blob),a=el("a");
    a.href=url;a.download="dh-actions-log-"+new Date().toISOString().replace(/[:.]/g,"-")+".json";
    document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),10000);
  }catch(e){document.querySelector("#log-info").textContent="Ошибка выгрузки: "+e.message}
};
const jsonDialog=document.querySelector("#json-dialog"),jsonText=document.querySelector("#json-text"),jsonStatus=document.querySelector("#json-status");
async function showJSON(){
  const doc=await api("bindings");jsonText.value=JSON.stringify(doc,null,2);jsonStatus.textContent="";jsonDialog.showModal();return doc;
}
document.querySelector("#view-json").onclick=async()=>{try{await showJSON()}catch(e){notice.textContent=e.message}};
document.querySelector("#json-close").onclick=()=>jsonDialog.close();
document.querySelector("#json-copy").onclick=async()=>{
  const result=await DHLibUI.copyText(jsonText.value,{locale:pickerLocale});
  if(result.ok)jsonStatus.textContent=pickerText("Скопировано","Copied");
  else{jsonText.focus();jsonText.select();jsonStatus.textContent=result.message}
};
document.querySelector("#export").onclick=async()=>{
  try{const doc=await api("bindings"),blob=new Blob([JSON.stringify(doc,null,2)],{type:"application/json"});
    const url=URL.createObjectURL(blob),a=el("a");
    a.href=url;a.download="dh-actions-bindings-"+new Date().toISOString().slice(0,10)+".json";document.body.append(a);a.click();a.remove();
    setTimeout(()=>URL.revokeObjectURL(url),10000);
    notice.textContent="JSON подготовлен. Если Ingress блокирует скачивание, используйте JSON / Копировать.";
  }catch(e){notice.textContent=e.message}
};
const fileInput=document.querySelector("#import-file");
document.querySelector("#import").onclick=()=>{
  if(dirty){notice.textContent="Сначала сохраните или отмените изменения устройства.";return}
  fileInput.click()
};
fileInput.onchange=async()=>{
  const file=fileInput.files[0];fileInput.value="";if(!file)return;
  try{
    if(file.size>1048576)throw Error("JSON превышает 1 MiB");
    const documentText=await file.text();
    JSON.parse(documentText); // Local syntax check; preserve original keys for server validation.
    if(!confirm("Заменить текущие привязки содержимым "+file.name+"?"))return;
    await api("import",'{"revision":'+JSON.stringify(model.revision)+',"document":'+documentText+'}',true);
    editing=null;draft=null;dirty=false;await load();notice.textContent="Привязки загружены.";
  }catch(e){notice.textContent=e.message;notice.classList.add("error")}
};
pickerLocale.subscribe(()=>{if(!editing)renderList();else updateTree()});
initWorkbench();load();pollLog();setInterval(load,5000);setInterval(pollLog,1000);
