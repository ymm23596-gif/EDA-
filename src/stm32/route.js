// Only run on the PCB imported from its linked ERC-clean schematic.
if((await eda.pcb_PrimitivePolyline.getAll(undefined,11)).length!==1)throw Error("outline");
if((await eda.pcb_Layer.getStackup()).layers.filter(x=>x.kind==='copper').map(x=>x.layerId).join()!=='1,15,16,2')throw Error('stack');
const job=await pd.startAutoRouting({optimization:2,existingPrimitiveMode:'keep',engineConfig:{
 layers:[{id:1,dir:'V'},{id:2,dir:'H'}],
 classes:[
 {name:'XTAL',nets:['HSE_IN','HSE_OUT'],width:8,priority:60,layers:[1]},
 {name:'BOOT',nets:['NRST','PA13','PA14'],width:8,priority:30},
 {name:'INPUT',nets:['VBUS','5V'],width:18,priority:25},
 {name:'PWR',nets:['GND','3V3','VDDA'],width:10,priority:20}
 ]}});
return {job,status:await pd.getAutoJobStatus(job.jobId)};
