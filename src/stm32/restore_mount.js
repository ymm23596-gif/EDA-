// 与原理图上的同料证据交叉核对，仅更新 PCB 副本相同器件的 Mounting Type。
const {id,uuid,recoveries}=__CLI__.args;
const pc=eda.pcb_PrimitiveComponent,pcb=eda.pcb_Document;
const check=(ok,msg)=>{if(!ok)throw Error(msg)};
async function guard(){
 const current=await eda.dmt_SelectControl.getCurrentDocumentInfo();
 check(current?.parentProjectUuid===id && current.uuid===uuid &&
  (await eda.dmt_Pcb.getCurrentPcbInfo())?.uuid===uuid,"PCB 副本切换");
}
await guard();
const parts=await pc.getAll(), changes=[];
const get=(row,items)=>{
 const found=items.filter(c=>c.getState_Designator()===row.ref);
 check(found.length===1 && row.uid && found[0].getState_UniqueId()===row.uid,"板端关联标识不一致");
 return found[0];
};
const source=await eda.sys_FileManager.getDocumentSource();
for(const row of recoveries){
 const c=get(row,parts);
 check(row.key==="Mounting Type"&&row.value&&!row.value.includes("\uFFFD")&&
  new Set(row.peers).size>=2,"证据不完整");
 const key=c.getState_PrimitiveId();
 const match=source.split(/\r?\n/).find(l=>l.startsWith('{"type":"COMPONENT"')&&JSON.parse(l.split("||",1)[0]).id===key);
 check(match,"找不到板端器件");
 const b=JSON.parse(match.slice(match.indexOf("||")+2).replace(/\|$/,""));
 const names=[b.attrs.Name,b.attrs.DeviceName?JSON.parse(b.attrs.DeviceName).name:null].filter(Boolean);
 check(b.attrs["Unique ID"]===row.uid && names.length>0 && names.every(n=>n===row.name),"板端型号不一致");
 const old={...c.getState_OtherProperty()};
 if(old[row.key]===row.value)continue;
 check(typeof old[row.key]==="string" && old[row.key].includes("\uFFFD"),"板端属性冲突");
 changes.push({row,key,old});
}
const applied=[];
try{
 for(const {row,key,old} of changes){
  await guard();
  check(await pc.modify(key,{otherProperty:{...old,[row.key]:row.value}}),"板端属性修改失败");
  applied.push({key,old});
  check(get(row,await pc.getAll()).getState_OtherProperty()[row.key]===row.value,"板端属性读回失败");
 }
 await guard();
 if(applied.length)check(await pcb.save(),"保存板端属性失败");
 return recoveries.length;
}catch(e){
 await guard();
 for(const {key,old} of applied)check(await pc.modify(key,{otherProperty:old}),"副本属性恢复失败");
 if(applied.length)await pcb.save();
 throw e;
}
