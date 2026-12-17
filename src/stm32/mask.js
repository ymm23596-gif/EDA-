// Match the confirmed green mask in the native 2D / 3D preview.
const fs=eda.sys_FileSystem;
if(!a.path.endsWith('PCB1.epcb2'))throw Error('path');
const read=async()=>await(await fs.readFileFromFileSystem(a.path)).text();
const old=await read();
const lines=old.split('\n');
const matches=lines.filter(l=>l.startsWith('{"type":"D3_ATTRIBUTE"')&&l.includes('"boardColor":"blue"'));
if(matches.length!==1)throw Error('unexpected board color');
const next=old.replace(matches[0],matches[0].replace('"boardColor":"blue"','"boardColor":"green"'));
const write=async text=>await fs.saveFileToFileSystem(a.path,new Blob([text],{type:'text/plain'}));
if(await read()!==old||!await write(next))throw Error('file changed or read only');
if(await read()!==next){await write(old);throw Error('mask verification')}
return true;
