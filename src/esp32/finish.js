// 通过属性接口调整位号。要求调用前已备份，故障时不保存未通过的批次。
const A=eda.pcb_PrimitiveAttribute, S=eda.pcb_PrimitiveString, P=eda.pcb_PrimitivePour;
const requireOk=(x,m)=>{if(!x)throw Error(m)};
const values=async()=> (await A.getAll()).filter(p=>p.getState_Key()==='Designator' && p.getState_ValueVisible());
const all=await values();
requireOk(all.length===25 && Object.keys(a.refs).length===25,"位号数量");
requireOk(!(await P.getAll()).length,"已有铜皮");
requireOk(!(await S.getAll(3)).length,"已有独立丝印");
const verify=p=>{
 const [,x,y,rotation,fontSize]=a.refs[p.getState_Value()];
 requireOk(Math.abs(p.getState_X()-x)<.15 && Math.abs(p.getState_Y()-y)<.15 &&
  p.getState_Rotation()===rotation && Math.abs(p.getState_FontSize()-fontSize)<.05,"位号 "+p.getState_Value());
};
for (let i=0;i<all.length;i++) {
 const p=all[i], id=p.getState_PrimitiveId();
 const [,x,y,rotation,fontSize]=a.refs[p.getState_Value()];
 await A.modify(id,{x,y,rotation,fontSize,lineWidth:6,alignMode:3});
 if(!i)verify((await values()).find(q=>q.getState_PrimitiveId()===id));
}
(await values()).forEach(verify);
for (const [text,x,y,rotation,size] of a.labels){
 const label=await S.create(3,x,y,text,'default',size,6,3,rotation,false,0,false,false);
 requireOk(label&&label.getState_Layer()===3,'丝印 '+text);
}
requireOk((await S.getAll(3)).length===a.labels.length,"丝印数量");
const m=q=>q/.0254;
for(const [layer,net,name] of [[15,'GND','L2 GND'],[16,'3V3','L3 3V3']]){
 const polygon=eda.pcb_MathPolygon.createPolygon(['R',m(.65),m(a.h-.65),m(a.w-1.3),m(a.h-1.3),0,m(1.35)]);
 requireOk(await P.create(net,layer,polygon,'solid',false,name,5,10,false),'平面 '+name);
}
const rebuilt=await P.rebuildAllCopperRegions();
requireOk(rebuilt.length===2,'内层数量 '+rebuilt.length);
await sleep(900);
requireOk(await pd.save(),'保存');
return [all.length,a.labels.length,rebuilt.length];
