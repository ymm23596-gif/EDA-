// 仅供用户主动要求整板自动布线的单次任务。普通模式与全自动委托均默认禁用。
const consent = a.routingApproval;
if (consent?.explicit !== true || consent.scope !== "whole-board" ||
    typeof consent.user_ref !== "string" || !consent.user_ref.trim() ||
    !a.uuid || consent.pcb_uuid !== a.uuid ||
    (await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid !== a.uuid)
  throw Error("默认禁止自动布线。需要本次用户明确请求及对应 PCB 的确认记录。");
if((await eda.pcb_PrimitivePolyline.getAll(undefined,11)).length!==1)throw Error("板框数量");
if((await eda.pcb_Layer.getStackup()).layers.filter(x=>x.kind==="copper").map(x=>x.layerId).join()!=="1,15,16,2")throw Error("层叠");
const groups=[
 {name:"RESET",nets:["EN","IO0","IO2","IO12"],width:8,layers:[1,2],priority:40},
 {name:"INPUT",nets:["VBUS","5V"],width:18,layers:[1,2],priority:35},
 {name:"SUPPLY",nets:["3V3"],width:15,layers:[1,2],priority:30},
 {name:"GROUND",nets:["GND"],width:10,layers:[1,2],priority:25},
];
const nets=new Set(Object.values(a.pads).flat().map(p=>p[1]).filter(Boolean));
if(nets.size!==34)throw Error("网络数量");
for (const key of groups.flatMap(g=>g.nets)) if(!nets.delete(key))throw Error(key);
groups.push({name:"IO",nets:[...nets],width:8,layers:[1,2],priority:10});
const job=await pd.startAutoRouting({
 layers:[1,2],optimization:2,existingPrimitiveMode:"keep",
 engineConfig:{rules:{edge:40,holeToHole:10,viaPadGap:9},
 layers:[{id:1,dir:"V"},{id:2,dir:"H"}],classes:groups}});
return {job,status:await pd.getAutoJobStatus(job.jobId)};
