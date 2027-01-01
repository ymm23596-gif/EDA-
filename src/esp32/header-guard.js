// 与实测排针同网的临时避让区。4.1.148 部分圆焊盘返回 mm 宽度与 mil 高度。
const L=eda.pcb_PrimitiveLine;
const logs=[];
const pads=Object.entries(a.pads).filter(([k])=>['J2','J3','J4'].includes(k)).flatMap(([,v])=>v);
if (pads.length!==34 || (await L.getAll()).length) throw Error('布线起点异常');
try {
 for(const [,net,x,y,,[,w,h],layer] of pads) {
  if(!net || layer!==12 || Math.abs((w<5?w/.0254:w)-h)>.25 || h<60 || h>70)throw Error('排针尺寸');
  for (const copper of [1,2]) {
   const line=await L.create(net,copper,x-1,y,x+1,y,h+2,true);
   if (!line) throw Error('临时避让区');
   logs.push(line.getState_PrimitiveId());
   if (line.getState_Net()!==net || line.getState_Layer()!==copper || Math.abs(line.getState_LineWidth()-h-2)>.01) throw Error('读回不符');
  }
 }
 if ((await L.getAll()).length!==68) throw Error('避让区数量');
 return logs;
} catch(e) {
 if(logs.length && !await L.delete(logs))throw Error('请从布线前的备份恢复');
 throw e;
}
