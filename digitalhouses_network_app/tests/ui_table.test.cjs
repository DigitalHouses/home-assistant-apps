'use strict';

const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const html=fs.readFileSync(path.resolve(__dirname,'../cmd/dh-network/ui/index.html'),'utf8');
const script=html.split('<script>')[1].split('</script>')[0];
const bootstrap=script.indexOf("document.getElementById('export').addEventListener");
assert.ok(bootstrap>0);
const contents={};
const listeners={};
const body={
 innerHTML:'',textContent:'',hidden:false,
 querySelector:()=>null,
 querySelectorAll:()=>[],
 classList:{add:()=>{},remove:()=>{}}
};
const toast={hidden:true,textContent:''};
const storage=new Map();
const localStorage={
 getItem:k=>storage.has(k)?storage.get(k):null,
 setItem:(k,v)=>storage.set(k,String(v))
};
const ctx=vm.createContext({
 document:{getElementById:id=>id==='copy-feedback'?toast:body,body,createElement:()=>({style:{},focus(){},select(){},remove(){}})},
 window:{addEventListener(){},removeEventListener(){}},
 localStorage,Intl,Date,navigator:{},clearTimeout:()=>{},setTimeout:()=>1
});
vm.runInContext(script.slice(0,bootstrap),ctx);
const watches=[{
 id:'a',display_name:'U7 Pro 1 floor U7 Pro 1 floor',
 ipv4:'192.168.2.2',mac:'8C:30:66:70:22:6C',presence:'online',
 last_seen:'2026-10-28T18:00:00Z',note:'Отдельный этаж'
}];
ctx.watchData=watches;
vm.runInContext('devices=watchData',ctx);

test('all six columns are resizeable, with fixed colgroup and accessible resize handles',()=>{
 vm.runInContext('renderTable()',ctx);
 const source=body.innerHTML;
 assert.equal((source.match(/class="col-resizer"/g)||[]).length,6);
 assert.match(source,/<colgroup><col style="width:42px">/);
 assert.match(source,/data-column="name"/);
 assert.match(source,/role="separator" aria-orientation="vertical" tabindex="0"/);
 assert.match(source,/aria-label="Ширина колонки Имя"/);
 assert.match(html,/\.devices-table\{table-layout:fixed/);
 assert.match(html,/\.grid-scroll\{overflow-x:auto/);
});
test('column sizing clamps extremes, survives refresh, and persists without server writes',()=>{
 vm.runInContext("updateColumnWidth('name',450)",ctx);
 assert.equal(vm.runInContext('columnWidths.name',ctx),450);
 assert.equal(JSON.parse(storage.get('dh-network-device-column-widths-v1')).name,450);
 vm.runInContext('renderTable()',ctx);
 assert.match(body.innerHTML,/data-column="name" style="width:450px"/);
 vm.runInContext('columnWidths=loadColumnWidths()',ctx);
 assert.equal(vm.runInContext('columnWidths.name',ctx),450);
 vm.runInContext("updateColumnWidth('name',-900)",ctx);
 assert.equal(vm.runInContext('columnWidths.name',ctx),110);
 vm.runInContext("updateColumnWidth('name',9000)",ctx);
 assert.equal(vm.runInContext('columnWidths.name',ctx),1000);
 vm.runInContext("updateColumnWidth('name',230)",ctx);
 assert.equal(vm.runInContext('columnWidths.name',ctx),230);
});
test('invalid saved widths are safely ignored and reset to defaults',()=>{
 storage.set('dh-network-device-column-widths-v1','{not-json');
 vm.runInContext('columnWidths=loadColumnWidths()',ctx);
 assert.equal(vm.runInContext('columnWidths.name',ctx),230);
 storage.set('dh-network-device-column-widths-v1',JSON.stringify({name:'NaN',ip:190,evil:9999}));
 vm.runInContext('columnWidths=loadColumnWidths()',ctx);
 assert.equal(vm.runInContext('columnWidths.name',ctx),230);
 assert.equal(vm.runInContext('columnWidths.ip',ctx),190);
 assert.equal(vm.runInContext('columnWidths.evil',ctx),undefined);
 vm.runInContext("updateColumnWidth('ip',165)",ctx);
});
test('duplicate whole-name echoes are collapsed only in UI projection',()=>{
 const name=vm.runInContext('visibleDeviceName(watchData[0])',ctx);
 assert.equal(name,'U7 Pro 1 floor');
 assert.equal(watches[0].display_name,'U7 Pro 1 floor U7 Pro 1 floor');
 assert.equal(vm.runInContext("recognizableName('Living Livingroom', '')",ctx),'Living Livingroom');
 assert.equal(vm.runInContext("recognizableName('Home Assistant Prod Home Assistant Prod','')",ctx),'Home Assistant Prod');
});
test('copy actions use the effective name while IP/MAC move into address menus',()=>{
 vm.runInContext('renderTable()',ctx);
 assert.match(body.innerHTML,/class="discovered-name"[^>]*>U7 Pro 1 floor/);
 assert.match(body.innerHTML,/data-presence-target="192.168.2.2"/);
 assert.match(body.innerHTML,/data-presence-target="8C:30:66:70:22:6C"/);
 assert.match(body.innerHTML,/data-copy="Отдельный этаж"/);
 assert.match(body.innerHTML,/class="copy-action"/);
 assert.match(body.innerHTML,/aria-label="Параметры IP 192.168.2.2"/);
 const malicious=vm.runInContext("copyAction('<script>\\\"&', 'IP')",ctx);
 assert.doesNotMatch(malicious,/<script>/);
 assert.match(malicious,/&lt;script&gt;/);
 assert.match(malicious,/&quot;/);
 assert.match(malicious,/&amp;/);
});
test('empty cells have no copy button, custom name editor remains available',()=>{
 const empty=vm.runInContext("copyAction('', 'имя')",ctx);
 assert.equal(empty,'');
 assert.equal(vm.runInContext("copyAction('—','IP')",ctx),'');
 assert.match(body.innerHTML,/class="name-edit"/);
 assert.match(body.innerHTML,/data-id="a"/);
 assert.match(html,/\.devices-table td:hover \.copy-action/);
 assert.match(html,/@media\(hover:none\)\{\.devices-table \.copy-action\{opacity:1\}/);
});
test('clipboard API confirms success with accessible live status',async()=>{
 let result='';
 ctx.navigator={clipboard:{writeText:async value=>{result=value}}};
 const ok=await vm.runInContext("copyText('192.168.2.2','IP')",ctx);
 assert.equal(ok,true);
 assert.equal(result,'192.168.2.2');
 assert.equal(toast.hidden,false);
 assert.equal(toast.textContent,'Скопировано: IP');
 assert.match(html,/id="copy-feedback"[^>]*role="status" aria-live="polite"/);
});
test('clipboard failure falls back to legacy copy without changing server state',async()=>{
 const actions=[];
 const mock={
  value:'',readOnly:false,style:{},focus:()=>actions.push('focus'),
  select:()=>actions.push('select'),remove:()=>actions.push('remove')
 };
 ctx.navigator={clipboard:{writeText:async()=>{throw Error('denied')}}};
 ctx.document.createElement=()=>mock;
 ctx.document.body.appendChild=()=>actions.push('append');
 ctx.document.execCommand=cmd=>{actions.push(cmd);return true};
 const ok=await vm.runInContext("copyText('192.168.2.33','IP')",ctx);
 assert.equal(ok,true);
 assert.equal(mock.value,'192.168.2.33');
 assert.deepEqual(actions,['append','focus','select','copy','remove']);
});

test('visible resize handles and sticky header are present',()=>{
 assert.match(html,/\.col-resizer::after\{[^}]*background:#60788b/);
 assert.match(html,/\.device-grid \.devices-table th\{position:sticky/);
 assert.match(html,/\.grid-scroll\.device-grid\{[^}]*max-height:/);
});

test('tabular pages use the available Ingress width and settings/help retain their limit',()=>{
 assert.match(html,/main\{[^}]*width:100%/);
 assert.match(html,/main\[data-page="settings"\],main\[data-page="help"\]\{max-width:1250px\}/);
 assert.match(html,/\.devices-table\{[^}]*min-width:100%/);
 assert.match(script,/setAttribute\('data-page',page\)/);
});

test('inline name edit uses the UUID note endpoint, persists only after success, supports clear and cancel',async()=>{
 const calls=[];
 ctx.fetch=async(url,opts)=>{calls.push([url,opts]);return {ok:true}};
 vm.runInContext("devices=watchData;filter='';deviceFilter='all';edit('a')",ctx);
 assert.match(body.innerHTML,/class="name-editor" data-edit-id="a"/);
 assert.match(body.innerHTML,/class="name-input"[^>]*value="Отдельный этаж"/);
 vm.runInContext("nameEdit.draft='New label'",ctx);
 await vm.runInContext('saveNameEdit()',ctx);
 assert.equal(calls[0][0],'api/devices/a/note');
 assert.equal(calls[0][1].method,'PUT');
 assert.deepEqual(JSON.parse(calls[0][1].body),{note:'New label'});
 assert.equal(watches[0].note,'New label');
 assert.equal(vm.runInContext('nameEdit',ctx),null);
 vm.runInContext("edit('a');nameEdit.draft='Discard';cancelNameEdit()",ctx);
 assert.equal(calls.length,1);
 assert.equal(watches[0].note,'New label');
 vm.runInContext("edit('a');nameEdit.draft='  '",ctx);
 await vm.runInContext('saveNameEdit()',ctx);
 assert.deepEqual(JSON.parse(calls[1][1].body),{note:''});
 assert.equal(watches[0].note,'');
 assert.match(body.innerHTML,/U7 Pro 1 floor/);
 watches[0].note='Отдельный этаж';
});
test('failed save keeps draft and error; a second save while pending is ignored',async()=>{
 let done,calls=0;
 ctx.fetch=()=>{calls++;return new Promise(resolve=>{done=resolve})};
 vm.runInContext("edit('a');nameEdit.draft='Retry me'",ctx);
 const pending=vm.runInContext('saveNameEdit()',ctx);
 await vm.runInContext('saveNameEdit()',ctx);
 assert.equal(calls,1);
 assert.equal(vm.runInContext('nameEdit.saving',ctx),true);
 done({ok:false,status:500,text:async()=> 'database unavailable'});
 await pending;
 assert.equal(vm.runInContext('nameEdit.draft',ctx),'Retry me');
 assert.equal(vm.runInContext('nameEdit.saving',ctx),false);
 assert.ok(vm.runInContext('nameEdit.error',ctx));
 assert.equal(watches[0].note,'Отдельный этаж');
 vm.runInContext('cancelNameEdit()',ctx);
});
test('background refresh cannot recreate or erase inline editor; escaped draft and keyboard handlers',async()=>{
 vm.runInContext("edit('a');nameEdit.draft='<new & name>'",ctx);
 const draftMarkup=vm.runInContext('nameEditor(watchData[0])',ctx);
 assert.match(draftMarkup,/&lt;new &amp; name&gt;/);
 const before=body.innerHTML;
 const original=body.querySelector;
 body.querySelector=selector=>selector==='.name-editor'?{}:null;
 vm.runInContext('renderTable()',ctx);
 assert.equal(body.innerHTML,before);
 body.querySelector=original;
 let requests=0;ctx.fetch=()=>{requests++;throw Error('unexpected')};
 await vm.runInContext('load()',ctx);
 assert.equal(requests,0);
 assert.match(script,/e.key==='Enter'.*saveNameEdit\(\)/);
 assert.match(script,/e.key==='Escape'.*cancelNameEdit\(\)/);
 assert.doesNotMatch(script,/prompt\(tr\('custom_name_for'\)/);
 vm.runInContext('cancelNameEdit()',ctx);
});
test('delivery badge and attempt count use distinct flow boxes',()=>{
 assert.match(html,/\.event-delivery\{display:flex;flex-direction:column;align-items:flex-start;gap:6px;line-height:1.4\}/);
 assert.match(html,/\.event-delivery \.tag\{display:inline-block/);
 assert.match(script,/class="event-delivery"><span class="tag /);
 assert.match(script,/<\/span><small>.*tr\('attempts'\)/);
});
