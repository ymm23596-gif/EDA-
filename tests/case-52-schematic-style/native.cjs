// 用模拟页检验一次写图、跨页端口及失败还原。真实客户端验证另记。
const fs=require("node:fs"), path=require("node:path"), assert=require("node:assert/strict");
const draw=new (Object.getPrototypeOf(async()=>{}).constructor)("a","sc","doc","eda",
 fs.readFileSync(path.resolve(__dirname,"../../src/stm32/schematic.js"),"utf8"));
const {parts,plans}=JSON.parse(fs.readFileSync(0,"utf8"));
async function run(wiring,fail=false){
 let source='{"type":"DOCHEAD"}||{}', writes=0;
 const initial=source, calls=[],rows=[];
 const fm={getDocumentSource:async()=>source,setDocumentSource:async s=>{source=s;writes++;return true}};
 const doc={save:async()=>true,waitForAllDocsConsistent:async()=>{}};
 const primitive=id=>({getState_PrimitiveId:()=>id});
 const sc={
  create:(_,x,y)=>primitive(parts.find(i=>i.x===x).ref), modify:()=>{},
  get:id=>({getState_Designator:()=>id,getState_X:()=>parts.find(i=>i.ref===id).x,getState_Y:()=>100}),
  getAllPinsByPrimitiveId:id=>Object.keys(parts.find(i=>i.ref===id).nets).map((pinNumber,i)=>({
   x:parts.find(p=>p.ref===id).x+(i===0?-20:20),y:100+i*20,rotation:i===0?180:0,pinNumber,primitiveId:pinNumber})),
  createNetFlag:(...args)=>calls.push(args),createNetPort:(...args)=>calls.push(args)
 };
 const eda={dmt_SelectControl:{getCurrentDocumentInfo:()=>({uuid:"page",parentProjectUuid:"test"})},sys_FileManager:fm,sch_PrimitiveWire:{create:(pts,net)=>{
  if(fail)return null;
  rows.push(pts);
  const id="w"+rows.length;
  source+='\n{"type":"ATTR"}||'+JSON.stringify({key:"NET",parentId:id,value:net});
  source+='\n{"type":"LINE"}||'+JSON.stringify({lineGroup:id,startX:pts[0],startY:-pts[1],endX:pts[2],endY:-pts[3]});
  return primitive(id);
 }}};
 const a={uuid:"page",projectId:"test",blank:source,parts,lib:{},wiring,frames:[],notes:[],pageIndex:0};
 if(!wiring||fail){
  await assert.rejects(draw(a,sc,doc,eda),fail?/导线/:/请先选择/);
  assert.equal(source,initial);assert.equal(writes,fail?2:0);
  return;
 }
 const out=await draw(a,sc,doc,eda);
 assert.equal(out.nc.length,1);
 const visible=source.match(/"valueVisible":true/g)?.length||0;
 if(wiring.choice==="标签画法"){
  assert.equal(visible,7);assert.equal(calls.length,0);
 }else{
  assert(calls.some(c=>c[0]==="Ground"));assert(calls.some(c=>c[0]==="Power"));
  assert(rows.some(p=>p.length>4));
  if(wiring.choice==="传统画法"){
   assert.equal(visible,0);assert(calls.some(c=>c[0]==="BI"&&c[1]==="OUT"));
  }else assert(visible>0);
 }
}
(async()=>{
 await run(null);await run(plans[0],true);
 for(const w of plans)await run(w);
})().catch(e=>{console.error(e);process.exitCode=1});
