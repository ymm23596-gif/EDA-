// Read only. The caller verifies that the CLI session matches this board's canonical path.
const pcb=eda.pcb_Document;
const stack=await eda.pcb_Layer.getStackup();
const src=await eda.sys_FileManager.getDocumentSource();
const net=await eda.pcb_Net.getNetlist('Protel2');
const drc=await eda.pcb_Drc.check(true,false,true);
const rats=await pcb.getRatlines({});
return {stack,src,net,drc,rats};
