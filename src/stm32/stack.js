const L=eda.pcb_Layer;
const before=await fm.getDocumentSource();
const ck=(v,m)=>{if(!v)throw Error(m)};
try{
let stack=await L.getStackup();
if(stack.layers.filter(x=>x.kind==='copper').length===2){
const rows=before.trim().split(/\r?\n/).filter(Boolean).map(l=>{let i=l.indexOf('||');return [JSON.parse(l.slice(0,i)),JSON.parse(l.slice(i+2).replace(/\|$/,''))]});
let ticket=Math.max(...rows.map(r=>r[0].ticket||0));
let layer=rows.find(([h,x])=>h.type==='LAYER'&&x.layerId===361)[1];
const phys=id=>rows.find(([h,x])=>h.type==='LAYER_PHYS'&&JSON.parse(h.id)[1]===id)[1];
const m=(typ,id,val)=>rows.push([{type:typ,ticket:++ticket,id:JSON.stringify([typ,id])},val]);
phys(361).thickness=7.087;
for(const [id,thickness,zIndex] of [[15,0.689,1002],[362,43.885,1003],[16,0.689,1004],[363,7.087,1005]]){
 if(id>=362)m('LAYER',id,{...layer,layerId:id,layerName:'Dielectric'+(id-360)});
 m('LAYER_PHYS',id,{...phys(id>=362?361:1),thickness,zIndex});
}
ck(await fm.setDocumentSource(rows.map(r=>r.map(x=>JSON.stringify(x)).join('||')).join('|\n')),'stack update');
await sleep(1400);stack=await L.getStackup();
}
ck(stack.layers.filter(x=>x.kind==='copper').map(x=>x.layerId).join()==='1,15,16,2',JSON.stringify(stack.layers.map(x=>x.layerId)));
let rules=await dr.getCurrentRuleConfiguration(),c=rules.config;
let t=c.Physics.Track.copperThickness1oz.form.data['1'];t.minValue=0.1524;t.defaultValue=0.2032;
let sp=c.Spacing['Safe Spacing'].copperThickness1oz.tables['1'].content;
for(let i=0;i<=7;i++)for(let j=0;j<=i;j++)sp[i][j]=Math.max(sp[i][j],i===7?0.3:0.1524);
let v=c.Physics['Via Size'].viaSize.form;v.viaOuterdiameterDefault=0.635;v.viaInnerdiameterDefault=0.3048;
ck(await dr.overwriteCurrentRuleConfiguration(rules.config),'rules');
ck(await pd.save(),'save');
return [stack,await dr.getCurrentRuleConfiguration(),await eda.pcb_Net.getNetlist('Protel2')];
}catch(e){if(!await fm.setDocumentSource(before))throw Error("rollback");await pd.save();throw e}
