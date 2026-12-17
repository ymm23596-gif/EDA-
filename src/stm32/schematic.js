// 在独立工程的活动原理图页运行。a、sc、doc、sm 由 CLI 驱动提供。
const fm=eda.sys_FileManager, W=eda.sch_PrimitiveWire;
const verify=(value,msg)=>{if(!value)throw Error(msg)};
const read=()=>fm.getDocumentSource();
const save=async text=>{
 verify(await fm.setDocumentSource(text),"源应用失败");
 await doc.waitForAllDocsConsistent();
 verify(await doc.save(),"图页保存失败");
};
const parse=s=>s.trim().split(/\r?\n/).filter(Boolean).map(l=>{
 const i=l.indexOf('||');return [JSON.parse(l.slice(0,i)),JSON.parse(l.slice(i+2).replace(/\|$/,''))]
});
const fmt=rows=>rows.map(([h,v])=>JSON.stringify(h)+'||'+JSON.stringify(v)).join('|\n');
const base=parse(a.blank);
base[0]=parse(await read())[0];
let title={Date:"2026-12-17",Type:"DEV",Rev:"A01",Size:"A4",Id:(a.pageIndex+1)+"/2",Title:a.pageIndex?"POWER + CONTROL":"MCU + GPIO",File:a.model,Sheet:(a.pageIndex+1)+"/2",Comp:"EDA 智绘大师",Comment1:"绘制  Codex",Comment2:"审阅  待复核",Comment3:"物料  "+a.model+"-A01",Comment4:"更新  2026-12-17"};
for(let [h,b] of base)if(h.type==="ATTR"&&b.key in title)b.value=title[b.key];
await save(fmt(base));
const ids={},wires={},nc=[],placed=[];
for(const item of a.parts){
 let c=await sc.create(a.lib[item.code],item.x,item.y,undefined,0,false,true,true);
 verify(c,"库放置 "+item.ref);
 const id=c.getState_PrimitiveId();
 await sc.modify(id,{designator:item.ref,name:item.title});
 c=await sc.get(id);
 verify(c.getState_Designator()===item.ref&&c.getState_X()===item.x&&c.getState_Y()===item.y,"放置读回 "+item.ref);
 ids[id]=item.ref;
 const pins=await sc.getAllPinsByPrimitiveId(id);
 verify(pins.length===Object.keys(item.nets).length,"脚数 "+item.ref);
 for(let p of pins){
  const net=item.nets[p.pinNumber]; verify(net!==undefined,"未定义 "+item.ref+"/"+p.pinNumber);
  if(net===null){nc.push([id,p.primitiveId]);continue}
  const dx=[1,0,-1,0][p.rotation/90],dy=[0,1,0,-1][p.rotation/90];
  let len=a.pageIndex===0?53:34;
  if(item.ref==='U2')len=22;
  if(item.ref==='J1')len=32;
  const ex=p.x+len*dx,ey=p.y+len*dy;
  const wire=await W.create([p.x,p.y,ex,ey],net);
  verify(wire,"导线 "+item.ref+"-"+p.pinNumber);
  wires[wire.getState_PrimitiveId()]={x:dx<0?ex:p.x+3,y:p.y,dir:dx,ex,ey,net};
 }
 placed.push(item.ref);
}
for(const [x,y,w,h,label] of a.frames){
 verify(await eda.sch_PrimitiveRectangle.create(x,y,w,h,0,0,"#517d88",null,1,1),"框");
 verify(await eda.sch_PrimitiveText.create(x+8,y-12,label,0,"#145666",null,9,true),"标题");
}
for(const [x,y,t] of a.notes)await eda.sch_PrimitiveText.create(x,y,t,0,"#246875",null,8);
await doc.waitForAllDocsConsistent();
verify(await doc.save(),"保存失败");
return {ids,wires,nc,placed,source:await read()};
