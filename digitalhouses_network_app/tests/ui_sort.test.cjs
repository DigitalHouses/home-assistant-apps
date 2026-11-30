'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(
  path.resolve(__dirname, '../cmd/dh-network/ui/index.html'), 'utf8'
);
const start = html.indexOf('<script>') + 8;
const end = html.indexOf('</script>', start);
assert.ok(start >= 8 && end > start, 'Embedded Ingress JS exists');
const script = html.slice(start, end);
const bootstrap = script.indexOf("document.getElementById('export').addEventListener");
assert.ok(bootstrap > 0, 'Bootstrap is separated from pure sort and view helpers');

const view = { innerHTML: '', querySelectorAll: () => [], querySelector: () => null };
const ctx = vm.createContext({
  document: { getElementById: () => view },
  Intl, Date,
});
vm.runInContext(script.slice(0, bootstrap), ctx);

const sample = [
 { id:'ten', ipv4:'192.168.11.10', display_name:'Ten', mac:'02:00:00:00:00:0A',presence:'online',last_seen:'2026-10-27T11:00:00Z',note:'beta' },
 { id:'blank', ipv4:'', display_name:'None', mac:'02:00:00:00:00:FF',presence:'not_observed',last_seen:'',note:'' },
 { id:'two', ipv4:'192.168.11.2', display_name:'Two', mac:'02:00:00:00:00:02',presence:'online',last_seen:'2026-10-27T12:00:00Z',note:'alpha' },
 { id:'thirty', ipv4:'192.168.11.30', display_name:'Thirty', mac:'02:00:00:00:00:1E',presence:'online',last_seen:'2026-10-27T10:00:00Z',note:'' },
];
ctx.__devices = sample;
vm.runInContext('devices=__devices',ctx);

function setSort(key, direction) { vm.runInContext("sortKey='"+key+"';sortDirection='"+direction+"'",ctx) }
function rows() { return Array.from(vm.runInContext('visibleDeviceIDs()',ctx)) }
function htmlForSources(id) { return vm.runInContext("sourcesForDisplay('"+id+"')",ctx) }

test('numeric IPv4 ascending, missing addresses last', () => {
 setSort('ip','asc');
 assert.deepEqual(rows(),['two','ten','thirty','blank']);
});
test('numeric IPv4 descending, missing addresses still last', () => {
 setSort('ip','desc');
 assert.deepEqual(rows(),['thirty','ten','two','blank']);
});
test('all six headers allow sorting and keep selected ARIA direction', () => {
 const names=Array.from(vm.runInContext('deviceColumns().map(x=>x[0])',ctx));
 assert.deepEqual(names,['name','ip','mac','presence','sources','last_seen']);
 assert.match(vm.runInContext('sortedHeaders()',ctx),/^<th scope="col" class="index-col"[^>]*>№<\/th>/);
 for(const key of names){
  setSort(key,'asc');
  assert.equal(rows().length,4,key);
  assert.match(vm.runInContext('sortedHeaders()',ctx), /aria-sort="ascending"/);
 }
});
test('custom names and last online sort with missing values at the bottom', () => {
 setSort('name','asc');
 assert.deepEqual(rows().slice(0,2),['two','ten']);
 setSort('last_seen','desc');
 assert.deepEqual(rows().slice(0,3),['two','ten','thirty']);
 assert.equal(rows().at(-1),'blank');
});
test('sort button toggles between ascending and descending', () => {
 setSort('ip','asc');
 vm.runInContext("changeSort('ip')",ctx);
 assert.deepEqual(rows(),['thirty','ten','two','blank']);
 vm.runInContext("changeSort('ip')",ctx);
 assert.deepEqual(rows(),['two','ten','thirty','blank']);
});
test('Bonjour details exist only in a badge hover, not a table column', () => {
 ctx.__origins=[{device_id:'two',source:'ARP',last_reported_at:'2026-10-27T12:00:00Z'},
  {device_id:'two',source:'mDNS',reference:'aqara.local',last_reported_at:'2026-10-27T12:00:00Z'}];
 ctx.__services=[{device_id:'two',instance:'Aqara Hub',type:'_aqara._tcp.local',port:43372,target:'aqara.local'},
  {device_id:'two',instance:'Matter',type:'_matter._tcp.local',port:5540,target:'aqara.local'}];
 vm.runInContext('origins=__origins;mdnsServices=__services',ctx);
 const badge=htmlForSources('two');
 assert.match(badge,/mDNS · 2/);
 assert.match(badge,/_matter\._tcp\.local/);
 assert.match(badge,/43372/);
 assert.match(badge,/title="/);
 assert.doesNotMatch(vm.runInContext('sortedHeaders()',ctx),/Bonjour сервисы/);
});
test('filter and export IDs follow the on-screen order', () => {
 setSort('ip','asc');
 vm.runInContext("filter='192.168.11.'",ctx);
 assert.deepEqual(rows(),['two','ten','thirty']);
 assert.match(script,/visible_device_ids:shown/);
 assert.match(script,/sort_column:selectedTab==='devices'\?sortKey:null/);
 assert.match(script,/sort_direction:selectedTab==='devices'\?sortDirection:null/);
});

test('genuine discovered names only: all MAC forms and unknown placeholders are hidden', () => {
 const functionCall=(value,mac)=>vm.runInContext('recognizableName('+JSON.stringify(value)+','+JSON.stringify(mac)+')',ctx);
 assert.equal(functionCall('E8:FF:1E:D7:38:17','E8:FF:1E:D7:38:17'),'');
 assert.equal(functionCall('04-92-26-53-9c-b4','04:92:26:53:9C:B4'),'');
 assert.equal(functionCall('54ef44a716c9','18:C2:3C:7B:AF:41'),'');
 assert.equal(functionCall('54ef44a716c9.local','18:C2:3C:7B:AF:41'),'');
 assert.equal(functionCall('unknown','02:00:00:00:00:01'),'');
 assert.equal(functionCall('ff5aa64b3dea4021acaea16660e7c6b9.local','02:7F:2F:27:4E:92'),'');
 assert.equal(functionCall('VIEW71','18:31:BF:2F:ED:37'),'VIEW71');
 assert.equal(functionCall('Apple-TV-ZAL','C8:69:CD:34:9F:0A'),'Apple-TV-ZAL');
 assert.equal(functionCall('xzg.local','24:DC:C3:E2:6E:17'),'xzg');
 assert.equal(functionCall('13ProMAX-SKY','88:B9:45:80:A7:55'),'13ProMAX-SKY');
});
test('visible names drive name sorting, missing genuine names stay at the end', () => {
 ctx.__devices=sample.concat([
  {id:'mac-as-name',ipv4:'192.168.11.11',display_name:'02:11:22:33:44:55',mac:'02:11:22:33:44:55',hostname:'',presence:'online',last_seen:'',note:''},
  {id:'bonjour-mac-only',ipv4:'192.168.11.12',display_name:'54ef44a716c9',mac:'18:C2:3C:7B:AF:41',hostname:'54ef44a716c9.local',presence:'online',last_seen:'',note:'sample'}
 ]);
 vm.runInContext("devices=__devices;filter='';sortKey='name';sortDirection='asc'",ctx);
 assert.equal(rows().at(-1),'mac-as-name');
 assert.deepEqual(rows().slice(0,5),['two','ten','blank','bonjour-mac-only','thirty']);
 vm.runInContext('renderTable()',ctx);
 assert.doesNotMatch(view.innerHTML,/class="name-value"[^>]*>02:11:22:33:44:55<\/strong>/);
 assert.doesNotMatch(view.innerHTML,/class="name-value"[^>]*>54ef44a716c9<\/strong>/);
 assert.match(view.innerHTML,/class="name-cell"><div class="name-content"><strong class="name-value" title="">—<\/strong>/);
 ctx.__devices=sample;
 vm.runInContext('devices=__devices',ctx);
});
test('row numbers are sequential and react to sorting and filtering', () => {
 vm.runInContext("filter='';sortKey='ip';sortDirection='asc';renderTable()",ctx);
 const htmlAsc=view.innerHTML;
 const numbers=Array.from(htmlAsc.matchAll(/class="num-cell">(\d+)<\/td>/g),x=>Number(x[1]));
 assert.deepEqual(numbers,[1,2,3,4]);
 assert.match(htmlAsc,/class="num-cell">1<\/td><td class="name-cell">/);
 assert.ok(htmlAsc.indexOf('>192.168.11.2<')<htmlAsc.indexOf('>192.168.11.10<'));
 vm.runInContext("filter='192.168.11.30';renderTable()",ctx);
 assert.deepEqual(Array.from(view.innerHTML.matchAll(/class="num-cell">(\d+)<\/td>/g),x=>Number(x[1])),[1]);
 assert.match(script,/displayed_columns:selectedTab==='devices'\?\['№',\.\.\.deviceColumns/);
 vm.runInContext("filter='';sortKey='ip';sortDirection='asc'",ctx);
});
test('custom name overrides detected name; edit stays available, escaped text, no Note column', () => {
 const saved=ctx.__devices;
 ctx.__devices=[{id:'safe',display_name:'Detected',note:'<script>bad</script> "long"'}];
 vm.runInContext("devices=__devices;filter='';renderTable()",ctx);
 assert.match(view.innerHTML,/class="name-value custom-name"/);
 assert.match(view.innerHTML,/&lt;script&gt;bad&lt;\/script&gt;/);
 assert.match(view.innerHTML,/&quot;long&quot;/);
 assert.match(view.innerHTML,/class="discovered-name"[^>]*>Detected/);
 assert.match(view.innerHTML,/class="name-edit" data-id="safe"/);
 assert.doesNotMatch(view.innerHTML,/class="note-cell"/);
 ctx.__devices=saved;
 vm.runInContext('devices=__devices',ctx);
});
test('NEW tooltip shows elapsed time in both languages, including exact expiry', () => {
 const now=Date.parse('2026-10-28T08:00:00Z');
 vm.runInContext("deviceBirths={two:'2026-10-28T01:00:00Z'};language='en'",ctx);
 assert.match(vm.runInContext('newBadge({id:"two"},'+now+')',ctx),/First discovered 7 hours ago/);
 vm.runInContext("language='ru'",ctx);
 assert.match(vm.runInContext('newBadge({id:"two"},'+now+')',ctx),/Впервые обнаружено 7 часов назад/);
 assert.equal(vm.runInContext('newBadge({id:"two"},'+(now+17*3600000)+')',ctx),'');
 vm.runInContext("deviceBirths={}",ctx);
});
test('quick filters use inventory evidence, watch state, names and combine with search', () => {
 vm.runInContext("deviceBirths={two:new Date(Date.now()-3600000).toISOString()};presenceSubscriptions=[{kind:'ip',target:'192.168.11.10',enabled:true}];filter='';deviceFilter='new'",ctx);
 assert.deepEqual(rows(),['two']);
 vm.runInContext("deviceFilter='tracked'",ctx);
 assert.deepEqual(rows(),['ten']);
 vm.runInContext("deviceFilter='not_observed'",ctx);
 assert.deepEqual(rows(),['blank']);
 vm.runInContext("deviceFilter='online';filter='192.168.11.30'",ctx);
 assert.deepEqual(rows(),['thirty']);
 vm.runInContext("deviceFilter='all';filter='';deviceBirths={};presenceSubscriptions=[]",ctx);
});
test('compact single header keeps navigation visible and all cards collapsed by default', () => {
 const headerStart=html.indexOf('<header class="app-header">');
 const headerEnd=html.indexOf('</header>',headerStart);
 const main=html.indexOf('<main>',headerEnd);
 assert.ok(headerStart>0 && headerEnd>headerStart && main>headerEnd);
 const header=html.slice(headerStart,headerEnd);
 assert.match(header, /<h1>DigitalHouses Network App<\/h1>/);
 assert.match(header, /<nav aria-label="Разделы приложения"[^>]*>/);
 for (const tab of ['devices','sources','events']) {
  assert.match(header,new RegExp('data-page="'+tab+'"'));
 }
 const settingSection=html.slice(html.indexOf('<section id="settings-overview"'),html.indexOf('</section>',html.indexOf('<section id="settings-overview"')));
 assert.doesNotMatch(header, /<details id="overview"/);
 assert.doesNotMatch(header, /id="export"|id="reset"|class="stat"|id="health"/);
 for (const tab of ['settings','help']) assert.match(header,new RegExp('data-page="'+tab+'"'));
 assert.match(settingSection,/class="settings-overview"[^>]*hidden/);
 assert.match(settingSection,/id="health"/);
 // HA/ARP intervals are editable below; only nine independent status metrics remain.
 assert.equal((settingSection.match(/class="stat"/g)||[]).length,9);
 assert.match(settingSection,/id="export"/);
 assert.match(settingSection,/id="export-status"/);
 assert.match(settingSection,/id="reset" class="reset-danger"/);
 assert.match(settingSection,/id="reset-status" role="status"/);
 assert.match(settingSection,/Online \(ARP \/ HA, не ping\)/);
 assert.match(settingSection,/Online не означает ответ на ICMP ping/);
 assert.match(html,/\.settings-overview\[hidden\]\{display:none\}/);
});
test('metrics, download and destructive Reset are fully in Settings, never top dropdown', () => {
 const header=html.slice(html.indexOf('<header class="app-header">'),html.indexOf('</header>'));
 const settings=html.slice(html.indexOf('<section id="settings-overview"'),html.indexOf('</section>',html.indexOf('<section id="settings-overview"')));
 assert.doesNotMatch(header,/Показатели|Сохранить диагностику|Сброс|Reset|id="health"/);
 assert.match(settings,/UUID, Notes/);
 assert.match(settings,/Безвозвратно/);
 assert.match(settings,/id="export-preview"/);
 assert.match(settings,/id="export-copy"/);
 assert.doesNotMatch(html,/Пришли его в чат для анализа/);
 assert.match(html,/href="api\/diagnostics\/download"/);
 assert.match(script,/download\s+link|Запрошен JSON-файл у сервера/);
 assert.doesNotMatch(script,/URL\.createObjectURL\(/);
 assert.match(script,/ICMP ping не выполняется/);
 assert.equal(vm.runInContext('deviceColumns()[3][1]',ctx),'Наблюдение');
});
test('search is immediately to the right of device count, in the same flex row', () => {
 const main=html.slice(html.indexOf('<main>'),html.indexOf('</main>'));
 assert.match(main,/<div id="devices-tools" class="devices-tools" hidden><h2 id="devices-count"[^>]*>Устройства \(—\)<\/h2><div id="filterarea"><\/div><\/div>/);
 assert.match(html,/\.devices-tools\{display:flex;align-items:center;/);
 assert.match(html,/\.devices-tools\[hidden\]\{display:none\}/);
 assert.match(script,/devicesCount.textContent=tr\('devices_3'\)\+found.length\+'\)'/);
 assert.match(script,/devicesTools.hidden=false/);
 assert.match(script,/devicesTools.hidden=true/);
 assert.doesNotMatch(script,/body.innerHTML='<h2>Устройства/);
 vm.runInContext("filter='192.168.11.30';renderTable()",ctx);
 assert.equal(view.textContent,'Устройства (1)');
 assert.match(view.innerHTML,/192.168.11.30/);
 vm.runInContext("filter='';renderTable()",ctx);
 assert.equal(view.textContent,'Устройства (4)');
});

test('destructive inventory reset is within Settings and requires typed confirmation', () => {
 const main=html.slice(html.indexOf('<main>'),html.indexOf('</main>'));
 const overview=main.slice(main.indexOf('<section id="settings-overview"'),main.indexOf('</section>',main.indexOf('<section id="settings-overview"')));
 assert.match(overview,/id="reset" class="reset-danger"/);
 assert.match(overview,/id="reset-status" role="status"/);
 assert.match(overview,/UUID, Notes/);
 assert.match(overview,/Безвозвратно/);
 assert.match(overview,/id="export"/);
 assert.match(script,/word!=='RESET'/);
 assert.match(script,/if\(!confirm\(/);
 assert.match(script,/method:'POST'/);
 assert.match(script,/request\('inventory\/reset'/);
 assert.match(script,/confirmation:word/);
 assert.match(script,/filter='';page='devices';sortKey='ip';sortDirection='asc'/);
 assert.match(script,/await load\(\)/);
 assert.match(html,/\.reset-area\{margin-top:/);
});

test('Reset confirmation displays a real newline, not a literal backslash-n', async () => {
 let displayed;
 let fetchCalled = false;
 ctx.prompt = message => { displayed = message; return null; };
 ctx.fetch = () => { fetchCalled = true; throw Error('Reset must not be sent after cancel'); };
 await vm.runInContext('resetInventoryFromUI()', ctx);
 assert.equal(
   displayed,
   'Сброс удалит ВСЕ устройства, UUID, Notes, историю и события без возможности восстановления.\nДля подтверждения введи RESET:'
 );
 assert.ok(displayed.includes('\n'));
 assert.ok(!displayed.includes('\\n'));
 assert.equal(fetchCalled, false);
});

test('NEW badge lasts exactly 24h from first positive evidence and never renews on IP change', () => {
 const now = Date.parse('2026-10-28T08:00:00Z');
 ctx.__births = {'two': '2026-10-27T08:00:01Z', 'ten':'2026-10-27T08:00:00Z', 'blank':'2026-10-28T09:00:00Z'};
 vm.runInContext('deviceBirths=__births',ctx);
 assert.equal(vm.runInContext('isNewDevice(__devices[2],'+now+')',ctx),true);
 assert.equal(vm.runInContext('isNewDevice(__devices[0],'+now+')',ctx),false);
 assert.equal(vm.runInContext('isNewDevice(__devices[1],'+now+')',ctx),false);
 assert.match(vm.runInContext('newBadge(__devices[2])',ctx),/NEW|^$/);
 assert.match(html,/class="tag new-device"/);
 assert.match(script,/deviceBirths=await read\('device-births'\)/);
 vm.runInContext('deviceBirths={}',ctx);
});

// Independent internationalization fixtures, run by the existing Network App CI job.
{
'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const html=fs.readFileSync(path.resolve(__dirname,'../cmd/dh-network/ui/index.html'),'utf8');
const script=html.split('<script>')[1].split('</script>')[0];
const bootstrap=script.indexOf("document.getElementById('export').addEventListener");
assert.ok(bootstrap>0);
const body={innerHTML:'',textContent:'',hidden:false,querySelector:()=>null,querySelectorAll:()=>[]};
const storage=new Map();
const ctx=vm.createContext({document:{getElementById:()=>body},localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},Intl,Date});
vm.runInContext(script.slice(0,bootstrap),ctx);
function evaluate(code){return vm.runInContext(code,ctx)}
test('every explicit translation key has nonempty RU and EN strings',()=>{
 const keys=new Set([...html.matchAll(/data-i18n(?:-aria-label)?="([^"]+)"/g),...script.matchAll(/\btr\('([^']+)'\)/g)].map(m=>m[1]));
 const catalog=JSON.parse(evaluate('JSON.stringify(messages)'));
 for(const key of keys){assert.ok(Object.hasOwn(catalog,key),key);assert.equal(catalog[key].length,2,key);assert.ok(catalog[key].every(v=>typeof v==='string'&&v.trim()),key)}
 for(const [key,value] of Object.entries(catalog))assert.doesNotMatch(value[1],/[\u0400-\u04ff]/,key);
});
test('RU remains default; a saved EN preference is loaded independently of the inventory',()=>{
 storage.clear();assert.equal(evaluate('loadLanguage()'),'ru');
 storage.set('dh-network-language-v1','en');assert.equal(evaluate('loadLanguage()'),'en');
 storage.set('dh-network-language-v1','invalid');assert.equal(evaluate('loadLanguage()'),'ru');
});
test('rendered device labels and help localize without changing notes, identifiers or event codes',()=>{
 ctx.devicesFixture=[{id:'unchanged-uuid',display_name:'Мой ноутбук',ipv4:'192.168.11.2',mac:'02:00:00:00:00:02',presence:'online',last_seen:'2026-10-29T12:00:01Z',note:'Моя заметка'}];
 evaluate("devices=devicesFixture;language='en';renderTable()");
 assert.match(body.innerHTML,/Discovered via/);
 assert.match(body.innerHTML,/Last online/);
 assert.match(body.innerHTML,/Мой ноутбук/);
 assert.match(body.innerHTML,/Моя заметка/);
 assert.equal(ctx.devicesFixture[0].id,'unchanged-uuid');
 assert.equal(ctx.devicesFixture[0].presence,'online');
 evaluate('renderHelp()');
 assert.doesNotMatch(body.innerHTML,/[\u0400-\u04ff]/);
 evaluate("language='ru';renderTable()");
 assert.match(body.innerHTML,/Наблюдение/);
 assert.match(body.innerHTML,/Моя заметка/);
});
test('known errors, status, dates and destructive reset text translate while RESET stays canonical',()=>{
 evaluate("language='en'");
 assert.equal(evaluate("statusTitle('online')"),'Online');
 assert.equal(evaluate("sourceTitle('HA Router')"),'HA router');
 assert.match(evaluate("tr('reset_permanently_deletes_all_devices')"),/RESET/);
 assert.doesNotMatch(evaluate("tr('reset_permanently_deletes_all_devices')"),/[\u0400-\u04ff]/);
 assert.match(evaluate("exactTime('2026-10-29T12:00:01Z')"),/2026/);
 evaluate("language='ru'");
});

}

test('Offline maps only to not_observed and retains evidence caveat in both languages',()=>{
 vm.runInContext("language='en'",ctx);
 assert.equal(vm.runInContext("statusTitle('not_observed')",ctx),'Offline');
 assert.equal(vm.runInContext("statusTitle('unknown')",ctx),'Unknown');
 assert.equal(vm.runInContext("deviceMatchesFilter({presence:'unknown'},'not_observed')",ctx),false);
 assert.equal(vm.runInContext("deviceMatchesFilter({presence:'not_observed'},'not_observed')",ctx),true);
 assert.match(vm.runInContext("onlineTooltip({presence:'not_observed',last_seen:''})",ctx),/does not prove the device is powered off/);
 vm.runInContext("language='ru'",ctx);
 assert.equal(vm.runInContext("statusTitle('not_observed')",ctx),'Не в сети');
});
