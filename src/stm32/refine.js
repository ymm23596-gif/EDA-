// Pin-centred HSE pair and a direct PC13 fanout on the 144-pin board.
const before=await fm.getDocumentSource();
const data=before.trim().split(/\r?\n/).filter(Boolean).map(line=>{
 const j=line.indexOf('||');
 return [JSON.parse(line.slice(0,j)),JSON.parse(line.slice(j+2).replace(/\|$/,''))];
});
let ticket=Math.max(...data.map(r=>r[0].ticket||0));
const out=data.filter(([h,b])=>!(h.type==='LINE'&&b.layerId===1&&
 (['HSE_IN','HSE_OUT'].includes(b.netName)||(a.ze&&b.netName==='PC13'&&b.startY>1400&&b.startY<1530))));
const line=(netName,path)=>{
 for(let i=1;i<path.length;i++){
 let [startX,startY]=path[i-1],[endX,endY]=path[i];
 out.push([{type:'LINE',id:'acdfe'+(++ticket).toString(16).padStart(11,'0'),ticket},
 {partitionId:'',groupId:0,netName,layerId:1,startX,startY,endX,endY,width:8,locked:false,zIndex:-1}]);
 }};
const pin=(ref,net)=>a.pads[ref].find(p=>p[1]===net).slice(2,4);
if(a.ze){
 const via=data.find(([h,b])=>h.type==='VIA'&&b.netName==='PC13')[1];
 const [x,y]=pin('U1','PC13');
 if(Math.abs(via.centerX-x)>25||Math.abs(via.centerY-y)>65)throw Error('PC13 via');
 const pc14=out.find(([h,b])=>h.type==='VIA'&&b.netName==='PC14')[1];
 const {centerX:u,centerY:v}=pc14;
 if(Math.abs(u-via.centerX-31.5)>1||Math.abs(v-via.centerY)>3)throw Error('PC14 via');
 pc14.centerX+=3;pc14.centerY+=3;
 for(let [head,b] of out){
 if(head.type!=='LINE'||b.netName!=='PC14')continue;
 for(const end of ['start','end']){
 let tx=end+'X',ty=end+'Y';
 if(b[tx]===u&&b[ty]===v){b[tx]+=3;b[ty]+=3}
 else if(b.layerId===1&&Math.abs(b[ty]-1513.8125)<.01)b[ty]+=6;
 }}
 line('PC13',[[x,y],[x,via.centerY-Math.abs(via.centerX-x)],[via.centerX,via.centerY]])}
for(const net of ['HSE_IN','HSE_OUT']){
 const [x,y]=pin('U1',net),[u,v]=pin('Y1',net),[cx,cy]=pin(net==='HSE_IN'?'C5':'C6',net);
 line(net,[[x,y],[x,y-102],[u,y-102-Math.abs(x-u)],[u,v],[u,cy+Math.abs(u-cx)],[cx,cy]]);
}
try{
 if(!await fm.setDocumentSource(out.map(r=>r.map(x=>JSON.stringify(x)).join('||')).join('|\n')))throw Error('apply');
 await sleep(1100);
 const errors=await dr.check(true,false,true);
 if(errors.length)throw Error(JSON.stringify(errors[0].list[0].list[0]).slice(0,500));
 if(!await pd.save())throw Error('save');
}catch(e){await fm.setDocumentSource(before);await pd.save();throw e}
