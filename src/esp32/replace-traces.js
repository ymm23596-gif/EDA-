// 编辑器已绑定独立副本。仅替换已核对的同网线段，在一个可撤销命令内完成。
const L=eda.pcb_PrimitiveLine, C=eda.pcb_PrimitivePour;
const ensure=(ok,m)=>{if(!ok)throw Error(m)};
const exact=(x,y)=>Math.abs(x-y)<.001;
const lines=await L.getAll(), index=new Map(lines.map(v=>[v.getState_PrimitiveId(),v]));
const valid=new Set(),nets=new Set(),ids=new Set();
for(const [id,net,layer,x,y,u,v,width] of a.old){
 const t=index.get(id);
 ensure(!ids.has(id) && t && !t.getState_PrimitiveLock() && t.getState_Net()===net && t.getState_Layer()===layer &&
  [t.getState_StartX(),t.getState_StartY(),t.getState_EndX(),t.getState_EndY(),t.getState_LineWidth()].every((s,i)=>exact(s,[x,y,u,v,width][i])),'过期或锁定 '+net);
 ids.add(id);
 nets.add(net);
 valid.add([net,layer,width].join());
}
ensure(a.old.length && a.newLines.length && lines.length===a.total,'数量校验');
for(const [net,layer,x,y,u,v,width] of a.newLines){
 const dx=Math.abs(x-u),dy=Math.abs(y-v);
 ensure([x,y,u,v,width].every(Number.isFinite) && valid.has([net,layer,width].join()) && Math.min(dx,dy,Math.abs(dx-dy))<.00001 && Math.max(dx,dy)>0,'方向或线宽 '+net);
}
for(const [net,x,y,u,v] of a.viaMoves||[]){
 ensure(nets.has(net) && [x,y,u,v].every(Number.isFinite),'未核对的过孔 '+net);
}
const g=await pd.beginCommandGroup("ESP32 A01 ECO-01 走线规整");
ensure(g?.groupId,'命令组');
try{
 ensure(await L.delete(a.old.map(row=>row[0])),'线段更新失败');
 for(const [net,x,y,u,v] of a.viaMoves||[]){
  const V=eda.pcb_PrimitiveVia;
  const via=(await V.getAll(net)).filter(t=>exact(t.getState_X(),x)&&exact(t.getState_Y(),y));
  ensure(via.length===1&&!via[0].getState_PrimitiveLock(),net+' 原过孔');
  ensure(await V.modify(via[0].getState_PrimitiveId(),{x:u,y:v}),net+' 过孔调整');
  ensure((await V.getAll(net)).some(t=>exact(t.getState_X(),u)&&exact(t.getState_Y(),v)),net+' 过孔读回');
 }
 for(const [net,layer,x,y,u,v,width] of a.newLines){
  const t=await L.create(net,layer,x,y,u,v,width,false);
  ensure(t && t.getState_Net()===net && t.getState_Layer()===layer,'走线 '+net);
 }
 ensure((await C.rebuildAllCopperRegions()).length===2,'覆铜');
 await sleep(800);
 ensure(await pd.commitCommandGroup(g.groupId),'提交命令组');
}catch(e){
 ensure(await pd.rollbackCommandGroup(g.groupId),'回滚失败，请恢复独立备份');
 await C.rebuildAllCopperRegions();
 throw e;
}
await sleep(1400);
try{
 const issues=await dr.check(true,false,true), rats=await pd.getRatlines({});
 if(!Array.isArray(issues)||issues.length || rats.total!==0 || rats.items.length || rats.hasMore){
  throw Error('复检未过，DRC 分组 '+issues?.length+'，飞线 '+rats.total);
 }
}catch(e){
  ensure(await pd.undoLastCommandGroup(),'复检未通过，需恢复备份');
  await C.rebuildAllCopperRegions();
  throw e;
}
ensure(await pd.save(),'保存');
return (await L.getAll()).length;
