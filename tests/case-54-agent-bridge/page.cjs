const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const html=fs.readFileSync(0,'utf8'), els={};
for(const [,key] of html.matchAll(/id="([^"]+)"/g)){
 els[key]={value:'',add(){},setAttribute(k,v){this[k]=v},getAttribute(k){return this[k]},focus(){}};
}
els.data.textContent=html.match(/id="data" type="application\/json">([^<]+)/)[1];
const data=JSON.parse(els.data.textContent);
assert.equal(Object.keys(data.modules).length,57);
assert(data.modules.M28.body.includes('追溯') && data.modules.S28.body.includes('残环'));
assert(data.modules.M26.body.includes("需求覆盖") && data.modules.S20.body.includes("晶振"));
assert(data.modules.S14.body.includes("故障"));
vm.runInNewContext(html.split('<script>')[1].split('</script>')[0],{
 document:{getElementById:k=>els[k]},Option:class{}
},{timeout:1000});
assert(els.out.value.includes("传统画法"));
els.module.value="S13";els.task.value="模拟需求";els.task.oninput();
assert(els.out.value.includes("历史工程") && els.out.value.includes("模拟需求"));
els.bench.onclick();assert.equal(els.out.value,data.sample);
els.reply.value=JSON.stringify(data.expected);els.check.onclick();assert(els.score.textContent.includes("一致"));
els.reply.value='{}';els.check.onclick();assert(els.score.textContent.includes("choice"));
els.work.onclick();assert(!els.workPanel.hidden);
