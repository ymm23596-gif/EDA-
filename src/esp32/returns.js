// 仅在原有同网直线上添加接入内层的过孔。逐孔 DRC，不允许借机放宽间距。
const V=eda.pcb_PrimitiveVia, L=eda.pcb_PrimitiveLine;
const before=await V.getAll();
if (before.length!==68 || (await dr.check(true,false,true)).length)throw Error('起点不符');
const tracks=await L.getAll();
const added=[];
try {
 for(const [net,x,y] of [["3V3",62.75,30.7],["GND",58.9,22.9],["GND",53.8,24],["3V3",20.8,16.3]]) {
  const dist=(a,b)=>Math.hypot(a-x/.0254,b-y/.0254);
  const hit=tracks.find(t=> t.getState_Net()===net && t.getState_Layer()===1 &&
    dist(t.getState_StartX(),t.getState_StartY())+dist(t.getState_EndX(),t.getState_EndY())-
    Math.hypot(t.getState_StartX()-t.getState_EndX(),t.getState_StartY()-t.getState_EndY())<.001);
  if (!hit)throw Error("未落在目标线段 "+x);
  const v=await V.create(net,x/.0254,y/.0254,12,25);
  if (!v)throw Error("过孔 "+x);
  added.push(v.getState_PrimitiveId());
  const issues=await dr.check(true,false,true);
  if(issues.length)throw Error(x+" "+JSON.stringify(issues).slice(0,400));
 }
 if ((await V.getAll()).length!==before.length+added.length || !await pd.save())throw Error("保存失败");
 return added.length;
} catch(e) {
 if (added.length && !await V.delete(added))throw Error("需还原布线备份");
 throw e;
}
