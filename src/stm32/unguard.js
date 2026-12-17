const currentSource=await fm.getDocumentSource();
const lines=currentSource.trim().split(/\r?\n/).filter(Boolean).map(l=>l.replace(/\|$/,''));
const seen=new Set();
const pads=Object.values(a.pads).flat().filter(p=>p[6]===12);
const keep=lines.filter(l=>{
 const j=l.indexOf('||'),head=JSON.parse(l.slice(0,j));
 if(head.type!=='LINE')return true;
 const b=JSON.parse(l.slice(j+2).replace(/\|$/,''));
 if(b.width<60)return true;
 if(!b.locked||Math.abs(b.startX-b.endX)>4||Math.abs(b.startY-b.endY)>3)throw Error('unexpected wide track');
 const pad=pads.find(([num,net,x,y])=>net===b.netName&&Math.abs(x-b.startX)<3&&Math.abs(y-b.startY)<3&&Math.abs(y-b.endY)<3&&Math.abs(x-b.endX)<3);
 if(!pad)throw Error('unexpected position');
 seen.add([pad[2],pad[3],b.layerId].join());
 return false;
});
if(seen.size!==a.expected)throw Error('guard mismatch '+seen.size);
if(!await fm.setDocumentSource(keep.join('|\n')))throw Error('remove');
await sleep(1300);
if((await eda.pcb_PrimitiveLine.getAll()).some(t=>t.getState_LineWidth()>=60))throw Error('residue');
