const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const {html,report}=JSON.parse(fs.readFileSync(0,"utf8"));
const els={};
function element(){return {value:"",children:[],appendChild(child){this.children.push(child)},add(){},setAttribute(k,v){this[k]=v},focus(){}}}
for(const [,key] of html.matchAll(/id="([^"]+)"/g))els[key]=element();
els.data.textContent=html.match(/id="data" type="application\/json">([^<]+)/)[1];
const data=JSON.parse(els.data.textContent);
vm.runInNewContext(html.split("<script>")[1].split("</script>")[0],{
 document:{getElementById:k=>els[k],createElement:element},Option:class{}
},{timeout:1500});
els.autoMode.checked=true;
els.autoMode.onchange();
assert.match(els.out.value,/开启全自动模式。请先说明风险/);
els.autoMode.checked=false;
els.autoMode.onchange();
assert.match(els.out.value,/结束全自动模式，恢复逐题确认/);
els.clear.onclick();
assert(!els.out.value.includes("结束全自动模式，恢复逐题确认"));
els.setup.onclick();
function choose(k){els.provider.value=k;els.provider.onchange()}
function id(v){els.modelId.value=v;els.modelId.oninput()}
for(const route of Object.keys(data.providers)){
 choose(route);
 id("model-v1");
 if(route==="custom"){els.base.value="https://example.invalid/v1";els.base.oninput()}
 assert(els.cli.value.includes("bench --provider "+route)&&!els.cli.value.includes("--send"));
}
for(const host of ["TRAE","TeleAgent","Codex","Claude Code","Gemini CLI"]){
 choose(host);
 assert(els.cli.value.includes("eda_mcp.py --check"));
}
choose("step-5");id("abc; exit");assert(els.add.disabled&&!els.cli.value.includes("exit"));
id("step-v1");els.add.onclick();assert(els.add.disabled);
choose("mimo");id("mimo-test");els.add.onclick();els.batch.onclick();
assert(els.cli.value.endsWith("compare step-5=step-v1 mimo=mimo-test --jobs 2"));
els.undo.onclick();els.batch.onclick();assert(!els.cli.value.includes("mimo="));
els.bench.onclick();
els.reply.value='{"count":90,'+JSON.stringify(data.expected).slice(1);
els.check.onclick();assert(els.score.textContent.includes("重复"));
els.compare.onclick();
function display(r){els.report.value=JSON.stringify(r);els.analyze.onclick();return els.reportSummary.textContent}
assert(display(report).includes("通过 2")&&els.reportSummary.textContent.includes("1 个来源"));
assert(display({...report,engine:"stale"}).includes("同一软件版本"));
assert(display({...report,summary:{...report.summary,pass:10}}).includes("不符"));
report.results[0].grade.answer.can_import=true;
assert(display(report).includes("不一致"));
els.resetReport.onclick();assert.equal(els.report.value,"");
