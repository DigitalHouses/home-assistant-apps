const {test}=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const vm=require("node:vm");
test("Stats journal inserts local SVG before the structured country name",()=>{
  const dashboard=path.join(__dirname,"../dashboard");
  const context=vm.createContext({document:{createElement:tag=>({tag}),createTextNode:text=>({text})}});
  vm.runInContext(fs.readFileSync(path.join(dashboard,"assets/journal-flags.js"),"utf8"),context);
  const render=vm.runInContext("renderStatsCountryFlag",context);
  function run(message,params){
    const target={textContent:message,replaceChildren(...nodes){this.nodes=nodes}};
    render(target,{params});return target.nodes;
  }
  for(const text of ["🆕 Germany (DE) · Internet App", "⬆️ Germany (DE) · Internet App · Upgrade", "⚠ Germany (DE) · HTTP 422", "🌍 New country · 🇩🇪 Germany (DE)", "🌍 Новая страна · 🇩🇪 Germany (DE)", "🌍 Internet App · KZ → Germany (DE) · Country changed"]){
    const nodes=run(text,{country:"DE",country_name:"Germany"});
    assert.equal(nodes[1].src,"./assets/flags/de.svg");
    assert.equal(nodes[1].alt,"");
    assert.ok(nodes[2].text.startsWith(" Germany (DE)"));
    assert.ok(!nodes[0].text.includes("🇩🇪"));
    assert.ok(fs.existsSync(path.join(dashboard,nodes[1].src)));
  }
  assert.equal(run("Unknown (XX) · HTTP 422",{country:"XX",country_name:"Unknown"}),undefined);
  assert.equal(run("App started",{}),undefined);
  assert.equal(run("Germany (DE)",{country:"../../etc",country_name:"Germany"}),undefined);
  assert.equal(run("Germany (DE)",{country:"DE",country_name:"France"}),undefined);
  assert.match(fs.readFileSync(path.join(dashboard,"log.html"),"utf8"),/journal-flags\.js\?v=1.*journal\.js\?v=2\.1\.0-stats-flags/);
  assert.match(fs.readFileSync(path.join(dashboard,"log.html"),"utf8"),/id="dh-lib-journal-close"[^>]*href="\.\/"/);
  assert.match(fs.readFileSync(path.join(dashboard,"journal.js"),"utf8"),/renderStatsCountryFlag\(m,row\)/);
});
