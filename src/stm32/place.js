const mm=x=>Math.round(x/0.0254*10000)/10000;
const W=mm(a.w),H=mm(a.h),R=mm(2);
const check=(v,s)=>{if(!v)throw Error(s)};
const before=await fm.getDocumentSource();
try{
 const all=await pc.getAll();
 check(all.length===Object.keys(a.places).length,'count');
 const L=eda.pcb_PrimitiveLine,A=eda.pcb_PrimitiveArc,P=eda.pcb_PrimitivePad;
 if(a.outline){
 check(!(await L.getAll()).length,'not empty');
 for(let [x,y,u,v] of [[R,0,W-R,0],[W,R,W,H-R],[W-R,H,R,H],[0,H-R,0,R]]){
 let p=await L.create('',11,x,y,u,v,10,true);
 check(p&&p.getState_Layer()===11&&Math.abs(p.getState_StartX()-x)<0.01,'outline');}
 for(let q of [[W-R,0,W,R],[W,H-R,W-R,H],[R,H,0,H-R],[0,R,R,0]]){
 check(await A.create('',11,...q,90,10,1,true),'radius')}
 let r=mm(4);
 for(let x of [r,W-r])for(let y of [r,H-r]){
 let hole=await P.create(12,'',x,y,0,['ELLIPSE',mm(3.2),mm(3.2)],'', ['ROUND',mm(3.2)],0,0,0,false,0,undefined,undefined,undefined,true);
 check(hole&&hole.getState_Metallization()===false,'hole')}
 }
 let count=0;
 for(const p of all){
 let ref=p.getState_Designator(),id=p.getState_PrimitiveId();
 let [xx,yy,rotation]=a.places[ref],x=mm(xx),y=mm(yy);
 await pc.modify(id,{x,y,rotation});
 let c=await pc.get(id);
 check(Math.abs(c.getState_X()-x)<0.01&&Math.abs(c.getState_Y()-y)<0.01&&c.getState_Rotation()===rotation,'position '+ref+' '+[c.getState_X(),c.getState_Y(),c.getState_Rotation()]);
 count++}
 check(await pd.save(),'save');await sleep(800);
 return {count,stack:await eda.pcb_Layer.getStackup(),src:await fm.getDocumentSource(),drc:await dr.check(true,false,true),net:await eda.pcb_Net.getNetlist('Protel2')};
}catch(e){check(await fm.setDocumentSource(before),'restore failed');await pd.save();throw e}
