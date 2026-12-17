// Temporary same-net routing obstacles for through holes with mixed-unit
// width returned by getState_Pad(). Strip before acceptance. All lengths mil.
const rows=a.baseline.trim().split(/\r?\n/).filter(Boolean).map(l=>l.replace(/\|$/,''));
const heads=rows.map(l=>JSON.parse(l.split('||')[0]));
if(heads.some(h=>h.type==='LINE'||h.type==='VIA'))throw Error('require clean placement');
let ticket=Math.max(...heads.map(h=>h.ticket||0));
let seq=0;
for(const [ref,pins] of Object.entries(a.pads)){
 if(!ref.startsWith('J')||ref==='J1')continue;
 for(const [key,netName,x,y,angle,[shape,w,h],layer] of pins){
 if(layer!==12||!netName||Math.abs((w<5?w/.0254:w)-h)>.25)throw Error(ref+'_'+key);
 for(const layerId of [1,2]){
 let id='bcafe'+(++seq).toString(16).padStart(11,'0');
 let head={type:'LINE',ticket:++ticket,id};
 let data={partitionId:'',groupId:0,netName,layerId,startX:x-1,startY:y,endX:x+1,endY:y,width:h+2,locked:true,zIndex:-1};
 rows.push(JSON.stringify(head)+'||'+JSON.stringify(data));
 }
 }
}
if(!await fm.setDocumentSource(rows.join('|\n')))throw Error('load');
await sleep(1200);
if((await eda.pcb_PrimitiveLine.getAll()).length!==seq)throw Error('guards');
