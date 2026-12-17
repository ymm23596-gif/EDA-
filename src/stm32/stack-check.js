const desired={1:1.379,361:7.087,15:0.689,362:43.885,16:0.689,363:7.087,2:1.378};
let src=await fm.getDocumentSource();let lines=src.split('\n').map(l=>{
 if(!l.startsWith('{"type":"LAYER_PHYS"'))return l;
 const [k,rest]=l.split('||'),id=JSON.parse(JSON.parse(k).id)[1];
 if(!desired[id])return l;
 let v=JSON.parse(rest.replace(/\|$/,''));v.thickness=desired[id];
 return k+"||"+JSON.stringify(v)+(rest.endsWith('|')?'|':'')
});
if(!await fm.setDocumentSource(lines.join('\n')))throw Error("apply");
await sleep(1200);await pd.save();
return [await eda.pcb_Layer.getStackup(),await dr.getCurrentRuleConfiguration(),await eda.pcb_Net.getNetlist('Protel2')];
