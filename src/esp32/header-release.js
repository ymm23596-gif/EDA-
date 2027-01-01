// 仅清除这次任务建在排针中心的 68 个临时避让区。路由器可能已在中心切分线条。
const L=eda.pcb_PrimitiveLine;
const pp=['J2','J3','J4'].flatMap(ref=>a.pads[ref]);
const seen=new Set(), ids=[];
for (const t of await L.getAll()) {
 const w=t.getState_LineWidth();
 if(w<60) continue;
 const on=pp.find(([,net,x,y,,[,width,h]])=>
  net===t.getState_Net() && Math.abs(w-h-2)<.05 &&
  Math.max(Math.abs(t.getState_StartX()-x),Math.abs(t.getState_EndX()-x))<1.1 &&
  Math.max(Math.abs(t.getState_StartY()-y),Math.abs(t.getState_EndY()-y))<.1);
 if(!on || !t.getState_PrimitiveLock() || ![1,2].includes(t.getState_Layer()))throw Error("异常宽线");
 seen.add([on[2],on[3],t.getState_Layer()].join());
 ids.push(t.getState_PrimitiveId());
}
if (seen.size!==68)throw Error("避让区位置数量 "+seen.size);
if (!await L.delete(ids))throw Error("清理失败");
if ((await L.getAll()).some(t=>t.getState_LineWidth()>=60))throw Error("避让区残留");
if (!await pd.save())throw Error("保存失败");
return seen.size;
