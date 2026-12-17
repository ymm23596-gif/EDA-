const before=await fm.getDocumentSource();
const check=(v,msg)=>{if(!v)throw Error(msg)};
const m=q=>q/.0254;
try{
 const rows=before.trim().split(/\r?\n/).filter(Boolean);
 let refs=0;
 const after=rows.map(line=>{
 const h=line.split('||')[0];
 const body=line.slice(h.length+2).replace(/\|$/,'');
 if(JSON.parse(h).type!=='ATTR')return h+'||'+body;
 const b=JSON.parse(body);
 if(b.key!=='Designator'||!b.valueVisible)return h+'||'+body;
 const [ref,x,y,angle,fontSize]=a.refs[b.value];
 refs++;
 return h+'||'+JSON.stringify({...b,x,y,angle,fontSize,strokeWidth:6,origin:'LEFT_BOTTOM'});
 }).join('|\n');
 check(refs===Object.keys(a.refs).length,'refs');
 check(await fm.setDocumentSource(after),'attrs');
 await sleep(1500);
 const S=eda.pcb_PrimitiveString;
 for(let [label,x,y,angle,size] of a.labels){
 let item=await S.create(3,x,y,label,'default',size,6,3,angle,false,0,false,false);
 check(item&&item.getState_Layer()===3,'label '+label);
 }
 const P=eda.pcb_PrimitivePour;
 check(!(await P.getAll()).length,'existing pour');
 for(let [id,net,label] of [[15,'GND','L2 GND'],[16,'3V3','L3 3V3']]){
 let polygon=eda.pcb_MathPolygon.createPolygon(['R',m(.65),m(a.h-.65),m(a.w-1.3),m(a.h-1.3),0,m(1.35)]);
 check(await P.create(net,id,polygon,'solid',false,label,5,10,false),'plane '+label)}
 const rebuilt=await P.rebuildAllCopperRegions();
 check(rebuilt.length===2,'planes '+rebuilt.length);
 await sleep(800);
 check(await pd.save(),'save');
}catch(e){check(await fm.setDocumentSource(before),'rollback failed');await pd.save();throw e}
