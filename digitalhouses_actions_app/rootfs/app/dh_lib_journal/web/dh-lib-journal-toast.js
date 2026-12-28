"use strict";
(function(global){
  const labels={
    ru:{enabled:"Показывать уведомления",duration:"Время показа (ММ:СС)",close:"Закрыть уведомление",region:"Уведомления"},
    en:{enabled:"Show notifications",duration:"Display time (MM:SS)",close:"Dismiss notification",region:"Notifications"}
  };
  const validMinutes=n=>Number.isInteger(n)&&n>=1&&n<=1440;
  const validSeconds=n=>Number.isInteger(n)&&n>=1&&n<=86400;
  const formatDuration=n=>String(Math.floor(n/60)).padStart(2,"0")+":"+String(n%60).padStart(2,"0");
  function parseDuration(value){
    const match=/^([0-9]{1,4}):([0-5][0-9])$/.exec(String(value).trim());
    if(!match)return null;
    const n=Number(match[1])*60+Number(match[2]);
    return validSeconds(n)?n:null;
  }
  const defaults={enabled:true,seconds:3600};
  function mount(options={}){
    const doc=global.document;
    const product=options.product;
    if(typeof product!=="string"||!product)throw new Error("DH Journal Toast: product is required");
    const endpoint=options.endpoint||"./api/log/toasts";
    const onEvents=typeof options.onEvents==="function"?options.onEvents:null;
    const onTimezone=typeof options.onTimezone==="function"?options.onTimezone:null;
    let selectedLanguage=null;
    const language=()=>((selectedLanguage||(typeof options.language==="function"?options.language():options.language)||doc.documentElement.lang))==="ru"?"ru":"en";
    const t=()=>labels[language()];
    const key="dh-journal-toasts:"+product;
    let settings={...defaults};
    try{
      const stored=JSON.parse(global.localStorage.getItem(key)||"null");
      if(stored){if(typeof stored.enabled==="boolean")settings.enabled=stored.enabled;if(validSeconds(stored.seconds))settings.seconds=stored.seconds;else if(validMinutes(stored.minutes))settings.seconds=stored.minutes*60}
    }catch{}
    let cursor=null, busy=false, disposed=false, epoch=0, displayBaseline=false;
    const active=new Map();
    const stack=doc.createElement("section");
    stack.className="dh-lib-journal-toast-stack dh-toast-stack";
    stack.setAttribute("aria-label",t().region);
    stack.setAttribute("aria-live","polite");
    stack.setAttribute("aria-relevant","additions");
    doc.body.append(stack);
    function dismiss(id){
      const item=active.get(id);if(!item)return;
      global.clearTimeout(item.timer);item.node.remove();active.delete(id);
    }
    function schedule(id){
      const item=active.get(id);if(!item)return;
      global.clearTimeout(item.timer);
      const remaining=item.shown+settings.seconds*1000-Date.now();
      if(remaining<=0)dismiss(id);
      else item.timer=global.setTimeout(()=>dismiss(id),remaining);
    }
    let timeZone=null, fallback=false;
    function renderTime(time, ts, initial){
      let local=initial;
      if(timeZone){
        try {
          const parts=new Intl.DateTimeFormat("en-GB",{timeZone,year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"}).formatToParts(new Date(ts));
          const p=Object.fromEntries(parts.map(x=>[x.type,x.value]));
          local=p.year+"-"+p.month+"-"+p.day+" "+p.hour+":"+p.minute+":"+p.second;
        }catch{}
      }
      time.textContent=local+(fallback?(language()==="ru"?" · UTC (временно)":" · UTC (temporary)"):"");
    }
    function show(row){
      if(active.has(row.id))return;
      const node=doc.createElement("article");
      node.className="dh-lib-journal-toast dh-toast "+(["debug","info","success","pending","warning","error","lifecycle"].includes(row.level)?row.level:"info");
      const icon=doc.createElement("span");icon.textContent=row.icon||"ℹ️";icon.setAttribute("aria-hidden","true");
      const body=doc.createElement("div");
      const msg=doc.createElement("div");msg.className="dh-lib-journal-toast-message dh-toast-message";msg.textContent=row.message;
      const time=doc.createElement("time");time.className="dh-lib-journal-toast-time dh-toast-time";time.dateTime=row.ts;time.textContent=row.local_time+(fallback?(language()==="ru"?" · UTC (временно)":" · UTC (temporary)"):"");
      body.append(msg,time);
      const close=doc.createElement("button");close.type="button";close.className="dh-lib-journal-toast-close dh-toast-close";close.textContent="×";close.setAttribute("aria-label",t().close);close.onclick=()=>dismiss(row.id);
      node.append(icon,body,close);
      // DOM and visual order: latest on top, oldest anchored at bottom.
      stack.prepend(node);
      active.set(row.id,{node,time,close,ts:row.ts,localTime:row.local_time,shown:Date.now(),timer:null});
      schedule(row.id);
    }
    async function poll(){
      if(disposed||busy||(!settings.enabled&&!onEvents)||doc.hidden)return;
      busy=true;const current=epoch;
      try{
        const params=new URLSearchParams({lang:language()});
        if(cursor!==null)params.set("after",String(cursor));
        const url=new URL(endpoint,doc.baseURI);url.search=params.toString();
        const r=await global.fetch(url,{cache:"no-store",credentials:"same-origin"});
        if(!r.ok)throw new Error("HTTP");
        const data=await r.json();
        if(disposed||current!==epoch||(!settings.enabled&&!onEvents))return;
        if(!Number.isSafeInteger(data.cursor)||data.cursor<0||!Array.isArray(data.rows))return;
        if(typeof data.timezone==="string"&&(timeZone!==data.timezone||fallback!==Boolean(data.timezone_fallback))){
          timeZone=data.timezone;fallback=Boolean(data.timezone_fallback);
          for(const item of active.values())renderTime(item.time,item.ts,item.localTime);
          if(onTimezone)try{Promise.resolve(onTimezone({timezone:timeZone,timezone_fallback:fallback})).catch(()=>{})}catch{}
        }
        const previous=cursor;
        if(previous!==null&&data.cursor<previous){for(const id of active.keys())dismiss(id)}
        cursor=data.cursor;
        if(previous!==null&&data.cursor>=previous){
          const fresh=data.rows.filter(row=>Number.isSafeInteger(row.id)&&row.id>previous&&row.id<=cursor);
          if(settings.enabled&&!displayBaseline)for(const row of fresh)show(row);
          // A consumer may react to the event batch even when presentation is disabled.
          // Callback errors must not interrupt polling or change notification timers.
          if(onEvents&&fresh.length)try{Promise.resolve(onEvents(fresh)).catch(()=>{})}catch{}
        }
        displayBaseline=false;
      }catch{}finally{busy=false;if(!disposed&&current!==epoch)poll()}
    }
    let controls=null,enabledInput=null,durationInput=null,enabledText=null,durationText=null;
    function syncControls(){if(enabledInput){enabledInput.checked=settings.enabled;durationInput.value=formatDuration(settings.seconds);durationInput.disabled=!settings.enabled}}
    function snapshot(){return {...settings,minutes:settings.seconds/60}}
    function configure(next={}){
      if(disposed)return snapshot();
      const wasEnabled=settings.enabled;
      if(typeof next.enabled==="boolean")settings.enabled=next.enabled;
      if(validSeconds(next.seconds))settings.seconds=next.seconds;else if(next.seconds===undefined&&validMinutes(next.minutes))settings.seconds=next.minutes*60;
      try{global.localStorage.setItem(key,JSON.stringify({...settings,minutes:Math.ceil(settings.seconds/60)}))}catch{}
      syncControls();
      if(wasEnabled!==settings.enabled){
        epoch++;for(const id of active.keys())dismiss(id);
        if(onEvents){
          // Keep the event cursor for the consumer. Re-enabling presentation
          // establishes a fresh display baseline without replaying missed toasts.
          displayBaseline=settings.enabled;
          poll();
        }else{
          cursor=null;
          if(settings.enabled)poll();
        }
      }else{for(const id of active.keys())schedule(id)}
      return snapshot();
    }
    if(options.settingsTarget){
      controls=doc.createElement("div");controls.className="dh-lib-journal-toast-settings dh-toast-settings";
      const enabledLabel=doc.createElement("label");enabledInput=doc.createElement("input");enabledInput.type="checkbox";
      enabledText=doc.createElement("span");enabledText.textContent=t().enabled;enabledLabel.append(enabledInput,enabledText);
      const durationLabel=doc.createElement("label");durationText=doc.createElement("span");durationText.textContent=t().duration;
      durationInput=doc.createElement("input");durationInput.type="text";durationInput.placeholder="MM:SS";durationInput.maxLength=7;durationInput.autocomplete="off";durationInput.spellcheck=false;durationInput.className="dh-lib-journal-toast-duration";
      durationInput.setAttribute("pattern","[0-9]{1,4}:[0-5][0-9]");durationLabel.append(durationText,durationInput);
      enabledInput.onchange=()=>configure({enabled:enabledInput.checked});
      durationInput.onchange=()=>{
        const seconds=parseDuration(durationInput.value);
        if(seconds===null){syncControls();return}
        configure({seconds});
      };
      durationInput.onkeydown=e=>{if(e.key==="Enter"){e.preventDefault();durationInput.blur()}};
      controls.append(enabledLabel,durationLabel);options.settingsTarget.append(controls);syncControls();
    }
    function setLanguage(value){
      if(disposed)return;
      selectedLanguage=value==="ru"?"ru":"en";
      stack.setAttribute("aria-label",t().region);
      if(enabledText)enabledText.textContent=t().enabled;
      if(durationText)durationText.textContent=t().duration;
      for(const item of active.values()){
        item.close.setAttribute("aria-label",t().close);
        renderTime(item.time,item.ts,item.localTime);
      }
      // Invalidate an old-language request; preserve cursor, nodes and timers.
      epoch++;poll();
    }
    function onVisibility(){if(!doc.hidden){for(const id of active.keys())schedule(id);poll()}}
    const interval=global.setInterval(poll,5000);
    doc.addEventListener("visibilitychange",onVisibility);poll();
    return {configure,setLanguage,settings:snapshot,poll,destroy(){
      if(disposed)return;disposed=true;epoch++;global.clearInterval(interval);doc.removeEventListener("visibilitychange",onVisibility);
      for(const id of active.keys())dismiss(id);stack.remove();if(controls)controls.remove();
    }};
  }
  const api={mount};
  global.DHLibJournalToast=api;
  global.DHJournalToast=api; // Compatibility alias, not a second instance.
})(globalThis);
