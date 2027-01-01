// 在独立工程的活动原理图页运行。a、sc、doc、sm 由 CLI 驱动提供。
const fm=eda.sys_FileManager, W=eda.sch_PrimitiveWire;
const verify=(value,msg)=>{if(!value)throw Error(msg)};
const read=()=>fm.getDocumentSource();
const save=async text=>{
 await guard();
 verify(await fm.setDocumentSource(text),"源应用失败");
 await doc.waitForAllDocsConsistent();
 verify(await doc.save(),"图页保存失败");
};
const parse=s=>s.trim().split(/\r?\n/).filter(Boolean).map(l=>{
 const i=l.indexOf('||');return [JSON.parse(l.slice(0,i)),JSON.parse(l.slice(i+2).replace(/\|$/,''))]
});
const fmt=rows=>rows.map(([h,v])=>JSON.stringify(h)+'||'+JSON.stringify(v)).join('|\n');
const plan=a.wiring;
const styles=["标签画法","传统画法","标签画法+传统画法"];
verify(plan && [...styles,"随便","其它"].includes(plan.choice) && styles.includes(plan.style),"请先选择原理图画法");
verify(!styles.includes(plan.choice)||plan.style===plan.choice,"画法不一致");
verify(plan.choice!=="其它"||plan.rules?.description?.trim(),"请先说明接线要求");
verify(a.parts.length && new Set(a.parts.map(i=>i.ref)).size===a.parts.length,"位号缺失或重复");
for(const item of a.parts){
 const map=plan.pins[item.ref];
 verify(map && Object.keys(map).length===Object.keys(item.nets).length,"画法计划缺少器件 "+item.ref);
 for(const [n,net] of Object.entries(item.nets)){
  const spec=map[n];
  verify(spec && spec.net===net && (net===null ? spec.mode==="NC" :
    (["实线","标签"].includes(spec.mode) ||
    (spec.mode==="电源符号" && spec.flag==="Power") ||
    (spec.mode==="接地符号" && ["Ground","ProtectGround","AnalogGround"].includes(spec.flag)))),"画法计划已过期 "+item.ref+"."+n);
 }
}
async function guard(){
 verify(a.uuid && a.projectId,"缺少目标工程或图页标识");
 const current=await eda.dmt_SelectControl.getCurrentDocumentInfo();
 verify(current?.uuid===a.uuid && current.parentProjectUuid===a.projectId,"活动图页改变");
}
await guard();
const original=await read();
// 重接线只针对已核对位号的独立样板副本，保留元件对象、NC、图框及板图关联。
const existing=new Map();
const recovered=[];
let base;
if(a.rewire){
 const rows=parse(original),old=new Set(rows.filter(([h])=>h.type==="WIRE").map(([h])=>h.id));
 for(const [h,b] of rows)if(h.type==="ATTR"&&b.key==="Designator"&&b.value){
  verify(!existing.has(b.value),"位号重复");
  existing.set(b.value,b.parentId);
 }
 verify(old.size && existing.size===a.parts.length && a.parts.every(p=>existing.has(p.ref)),"样板与声明不一致");
 // 仅在独立重绘副本上修复已损坏的安装方式。至少两个完整同料同封装实例一致。
 const attributes=new Map([...existing.values()].map(id=>[id,new Map()]));
 for(const [h,b] of rows)if(h.type==="ATTR"&&attributes.has(b.parentId)){
  const m=attributes.get(b.parentId);
  if(m.has(b.key))m.set(b.key,null);else m.set(b.key,b);
 }
 const mount="Mounting Type", identity=["Supplier Part","Manufacturer Part","Supplier Footprint","Name"];
 const clean=v=>typeof v==="string"&&v.trim()&&!v.includes("\uFFFD");
 for(const [ref,id] of existing){
  const meta=attributes.get(id),field=meta.get(mount);
  if(!field||!String(field.value).includes("\uFFFD"))continue;
  const peers=[...existing].filter(([r,i])=>i!==id &&
   identity.every(k=>clean(meta.get(k)?.value)&&meta.get(k).value===attributes.get(i).get(k)?.value) &&
   clean(attributes.get(i).get(mount)?.value));
  const values=new Set(peers.map(([,i])=>attributes.get(i).get(mount).value));
  verify(peers.length>=2 && values.size===1,"安装方式缺少同料依据 "+ref);
  verify(clean(meta.get("Unique ID")?.value),"缺少关联标识");
  recovered.push({ref,key:mount,peers:peers.map(([r])=>r),value:[...values][0],
    uid:meta.get("Unique ID").value,name:meta.get("Name").value});
 }
 for(const r of recovered)attributes.get(existing.get(r.ref)).get(mount).value=r.value;
 base=rows.filter(([h,b])=>h.type!=="WIRE" && !(h.type==="LINE" && old.has(b.lineGroup)) &&
  !(h.type==="ATTR" && old.has(b.parentId)));
}else base=parse(a.blank);
base[0]=parse(original)[0];
let changed=false;
try {
const groups=new Map(),pinsAt=[],segments=[],labelsAt=[];
const on=([x,y],[u,v],[s,t])=>x>=Math.min(u,s)&&x<=Math.max(u,s)&&y>=Math.min(v,t)&&y<=Math.max(v,t);
const clear=(p,q,net)=>!pinsAt.some(([pin,name])=>name!==net&&on(pin,p,q)) &&
 !segments.some(([r,s,name])=>name!==net&&(on(p,r,s)||on(q,r,s)||on(r,p,q)||on(s,p,q)));
async function line(points,net,visible=false){
 const pts=points.filter(([x,y],i)=>!i||x!==points[i-1][0]||y!==points[i-1][1]);
 if(pts.length<2)return;
 for(let j=1;j<pts.length;j++){
  const [p,q]=[pts[j-1],pts[j]];
  verify(clear(p,q,net),"导线碰到异网，请调整布局 "+net);
  segments.push([p,q,net]);
 }
 if(visible)labelsAt.push({net,point:pts[0]});
 const wire=await W.create(pts.flat(),net);
 verify(wire,"导线 "+net);
 const [x,y]=pts[0],[ex,ey]=pts.at(-1),dir=Math.sign(ex-x);
 wires[wire.getState_PrimitiveId()]={x:dir<0?ex:x+3,y,dir,ex,ey,net,visible};
}
function connect(p,q,net){
 const [x,y]=p,[u,v]=q;
 const paths=[[p,[u,y],q],[p,[x,v],q]];
 for(let d=10;d<=120;d+=10)for(const k of [d,-d]){
  paths.push([p,[x,y+k],[u,y+k],q],[p,[x+k,y],[x+k,v],q]);
 }
 const path=paths.find(pts=>pts.slice(1).every((b,j)=>clear(pts[j],b,net) &&
  !a.parts.some(item=>on([item.x,item.y],pts[j],b))));
 verify(path,"需要调整布局，缺少可用实线路径 "+net);
 return line(path,net);
}
const today=new Date().toISOString().slice(0,10);
let title={Date:today,Type:"DEV",Rev:"A01",Size:"A4",Id:(a.pageIndex+1)+"/2",Title:a.pageIndex?"POWER + CONTROL":"MCU + GPIO",File:a.model,Sheet:(a.pageIndex+1)+"/2",Comp:"EDA 智绘大师",Comment1:"绘制  Codex",Comment2:"审阅  待复核",Comment3:"物料  "+a.model+"-A01",Comment4:"更新  "+today,...a.title};
if(!a.rewire)for(let [h,b] of base)if(h.type==="ATTR"&&b.key in title)b.value=title[b.key];
changed=true;
await save(fmt(base));
const ids={},wires={},nc=[],placed=[];
for(const item of a.parts){
 await guard();
 let c=a.rewire?await sc.get(existing.get(item.ref)):await sc.create(a.lib[item.code],item.x,item.y,undefined,0,false,true,true);
 verify(c,"库放置 "+item.ref);
 const id=c.getState_PrimitiveId();
 if(!a.rewire)await sc.modify(id,{designator:item.ref,name:item.title});
 c=await sc.get(id);
 verify(c.getState_Designator()===item.ref&&(a.rewire?id===existing.get(item.ref):
  c.getState_X()===item.x&&c.getState_Y()===item.y),"放置读回 "+item.ref);
 if(a.rewire){item.x=c.getState_X();item.y=c.getState_Y()}
 ids[id]=item.ref;
 const pins=await sc.getAllPinsByPrimitiveId(id);
 verify(pins.length===Object.keys(item.nets).length,"脚数 "+item.ref);
 for(let p of pins){
  const net=item.nets[p.pinNumber]; verify(net!==undefined,"未定义 "+item.ref+"/"+p.pinNumber);
  pinsAt.push([[p.x,p.y],net]);
  if(net===null){nc.push([id,p.primitiveId]);continue}
  const dx=[1,0,-1,0][p.rotation/90],dy=[0,1,0,-1][p.rotation/90];
  // 本样板按 5 单位吸附，标签端也必须落在同一网格。
  let len=a.pageIndex===0?55:35;
  if(item.ref==='U2')len=20;
  if(item.ref==='J1')len=30;
  const spec=plan.pins[item.ref][p.pinNumber];
  if(spec.mode!=="标签")len=15;
  verify(Number.isFinite(dx)&&Number.isFinite(dy),"引脚方向无效");
  if(!groups.has(net))groups.set(net,[]);
  groups.get(net).push({...spec,start:[p.x,p.y],end:[p.x+len*dx,p.y+len*dy]});
 }
 placed.push(item.ref);
}
for(const [net,group] of groups){
 await guard();
 const real=group.filter(p=>p.mode==="实线").sort((a,b)=>a.end[0]-b.end[0]||a.end[1]-b.end[1]);
 const labels=group.some(p=>p.mode==="标签");
 const cross=real[0]?.cross;
 verify(!real.length || real.length>1 || labels || cross,"无实接对端 "+net);
 for(const p of group){
  const show=p.mode==="标签" || (p===real[0] && labels && !cross);
  await line([p.start,p.end],net,show);
  if(p.flag)verify(await sc.createNetFlag(p.flag,net,...p.end,0),"电源或地符号 "+net);
 }
 for(let i=1;i<real.length;i++)await connect(real[i-1].end,real[i].end,net);
 if(cross)verify(await sc.createNetPort("BI",net,...real[0].end,0),"跨页端口 "+net);
}
for(const [x,y,w,h,label] of a.frames){
 verify(await eda.sch_PrimitiveRectangle.create(x,y,w,h,0,0,"#517d88",null,1,1),"框");
 verify(await eda.sch_PrimitiveText.create(x+8,y-12,label,0,"#145666",null,9,true),"标题");
}
for(const [x,y,t] of a.notes)await eda.sch_PrimitiveText.create(x,y,t,0,"#246875",null,8);
await doc.waitForAllDocsConsistent();
verify(await doc.save(),"保存失败");
const rows=parse(await read());
// 客户端合并同网线段后可能重分配 ID。以原生坐标和线组重新定位标签。
const names=rows.filter(([h,b])=>h.type==="ATTR"&&b.key==="NET").map(([,b])=>b);
const lines=rows.filter(([h])=>h.type==="LINE").map(([,b])=>b);
for(const b of names)b.valueVisible=false;
const claimed=new Set();
for(const {net,point} of labelsAt){
 const group=lines.find(l=>on(point,[l.startX,-l.startY],[l.endX,-l.endY]) &&
   names.some(b=>b.parentId===l.lineGroup&&b.value===net))?.lineGroup;
 const b=names.find(b=>b.parentId===group && b.value===net);
 verify(b&&!claimed.has(group),"缺少独立可见标签 "+net);
 b.valueVisible=true;
 claimed.add(group);
}
for(const [h,b] of rows){
 if(h.type==="ATTR" && ids[b.parentId] && b.key==="Name" && plan.style!==styles[0])b.valueVisible=true;
}
const savedNames=new Set();
const consolidated=rows.filter(([h,b])=>{
 if(h.type!=="ATTR"||b.key!=="NET")return true;
 if(savedNames.has(b.parentId))return false;
 savedNames.add(b.parentId);
 return true;
});
await save(fmt(consolidated));
let source=await read();
const displayed=s=>parse(s).filter(([h,b])=>h.type==="ATTR"&&b.key==="NET"&&b.valueVisible);
for(const [h,b] of displayed(source)){
 if(!claimed.has(b.parentId)){
  await guard();
  await eda.sch_PrimitiveAttribute.modify(h.id,{valueVisible:false});
  await doc.waitForAllDocsConsistent();
  verify(await doc.save(),"隐藏线名失败");
 }
}
source=await read();
const visible=displayed(source);
const labelsRead=visible.map(([,b])=>b.value).sort();
verify(JSON.stringify(labelsRead)===JSON.stringify(labelsAt.map(l=>l.net).sort()),"可见标签与计划不符");

if(a.rewire){
 for(const r of recovered)verify(parse(source).some(([h,b])=>h.type==="ATTR"&&
  b.parentId===existing.get(r.ref)&&b.key===r.key&&b.value===r.value),"属性恢复读回失败");
 return {placed,style:plan.style,wires:Object.keys(wires).length,nc:nc.length,labels:visible.length,recovered};
}
return {ids,wires,nc,placed,style:plan.style,source};
} catch(err){
 if(changed){
  try{await save(original)}
  catch(rollback){throw Error(err.message+"，恢复图页失败 "+rollback.message)}
 }
 throw err;
}
