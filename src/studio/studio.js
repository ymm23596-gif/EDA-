"use strict";
const $=id=>document.getElementById(id);
const $$=sel=>[...document.querySelectorAll(sel)];
const text=(id,t)=>$(id).textContent=t;
const val=id=>$(id).value.trim();
const json=data=>JSON.stringify(data,null,2);
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const icons={
 home:"M3 4h7v7H3z M14 4h7v4h-7z M14 12h7v8h-7z M3 15h7v5H3z",
 spark:"M11 3l2.4 6.6L20 12l-6.6 2.4L11 21l-2.4-6.6L2 12l6.6-2.4z M19 2v5m-2.5-2.5h5",
 pcb:"M4 3h16q1 0 1 1v16q0 1-1 1H4q-1 0-1-1V4q0-1 1-1 M7 7h6v6H7z M17 7v6m-10 4h4m4 0h2",
 grid:"M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
 box:"M12 2l9 5v10l-9 5-9-5V7z M3 7l9 5 9-5M12 12v10M7.5 4.5l9 5",
 history:"M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v5l3 2",
 plug:"M8 3v5m8-5v5M5 8h14v3a7 7 0 0 1-14 0zM12 18v4",
 book:"M12 6Q7 2 2 5v14q5-3 10 1 5-4 10-1V5q-5-3-10 1v14",
 desktop:"M2 5q0-1 1-1h18q1 0 1 1v11q0 1-1 1H3q-1 0-1-1z M12 17v3m-5 1h10",
 sidebar:"M3 4h18v16H3z M9 4v16",search:"M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0z M16 16l6 6",
 sun:"M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0 M12 1v2m0 18v2M1 12h2m18 0h2M4 4l2 2m12 12 2 2M20 4l-2 2M6 18l-2 2",
 moon:"M21 14A9 9 0 0 1 10 3a9 9 0 1 0 11 11z",
 help:"M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 4 3q-1 .6-1 2m0 3h.01",
 plus:"M12 4v16M4 12h16",minus:"M4 12h16",next:"M9 5l7 7-7 7",forward:"M3 12h18m-7-7 7 7-7 7",
 back:"M21 12H3l7-7m-7 7 7 7","arrow-up":"M5 19 19 5M6 5h13v13",
 check:"M4 12l5 5 11-11",close:"M6 6l12 12m0-12L6 18",
 copy:"M8 8h12v13H8zM15 5V3H3v13h2",
 send:"M21 3 3 10l8 3 3 8z M11 13 21 3",
 eye:"M2 12q10-16 20 0-10 16-20 0zM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
 expand:"M4 10V4h6m4 0h6v6m0 4v6h-6m-4 0H4v-6",
 fit:"M3 8V3h5m8 0h5v5m0 8v5h-5m-8 0H3v-5M8 8h8v8H8z",
 folder:"M2 5h7l2 3h11v12H2z",
 refresh:"M20 4v6h-6M4 20v-6h6M4 9a8 8 0 0 1 15-1l1 2m0 5a8 8 0 0 1-15 1l-1-2",
 pins:"M8 6a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0M21 6a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0 M14.5 18a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0 M5.5 8.5V10q0 2 2 2h9q2 0 2-2V8m-6.5 4v3.5",
 wave:"M1 13h5l3-10 5 18 3-12 2 4h4",
 bom:"M4 3h16v18H4zM4 9h16M4 15h16M10 9v12",
 resistor:"M1 12h4l2-5 3 10 4-10 3 10 2-5h4",
 file:"M5 2h9l5 5v15H5zM14 2v6h5M9 13h6m-6 4h6",
 alert:"M12 3 2 21h20z M12 10v4m0 3h.01"
};
function icon(k){return '<svg aria-hidden="true" viewBox="0 0 24 24" class="iconSvg"><path d="'+icons[k]+'"/></svg>'}
function tile(k,color=""){return '<span class="iconTile '+color+'">'+icon(k)+'</span>'}
function badge(t,kind=""){return '<span class="badge '+kind+'">'+(kind?'<i class="dot"></i>':'')+esc(t)+'</span>'}
function note(s,kind=""){return '<div class="note '+kind+'">'+esc(s)+'</div>'}
function empty(k,title,desc){return '<div class="empty">'+tile(k)+'<h3>'+esc(title)+'</h3><p>'+esc(desc)+'</p></div>'}
function opt(key,title){return '<option value="'+esc(key)+'">'+esc(title)+'</option>'}
function entry(k,s){return '<div class="detailsRow"><span>'+esc(k)+'</span><b>'+esc(s)+'</b></div>'}
function raw(data,title="查看原始数据"){
  return '<details><summary>'+esc(title)+'</summary><div class="row"><span class="fill"></span><button class="link" data-act="copyRaw">'+icon("copy")+'复制</button></div><pre>'+esc(typeof data==="string"?data:json(data))+'</pre></details>';
}
function numbers(obj,check=false){
  return '<div class="numbers">'+Object.entries(obj).map(([k,v])=>'<div><strong class="'+(check&&v?"bad":"")+'">'+esc(v)+'</strong><span>'+esc(k)+'</span></div>').join("")+'</div>';
}
function table(headers,rows){
  const fmt=v=>typeof v==="number"?+v.toPrecision(7):typeof v==="object"?JSON.stringify(v):v;
  return '<div class="tableScroll"><table><thead><tr>'+headers.map(s=>'<th>'+esc(s)+'</th>').join("")+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(v=>'<td>'+esc(fmt(v))+'</td>').join("")+'</tr>').join("")+'</tbody></table></div>';
}
const names={home:"工作台",task:"AI 设计任务",exchange:"文件协作",models:"模型接入",tools:"工具与规范",history:"运行记录",board:"工程操作",connect:"连接诊断",calc:"常用工具"};
const calculators={
 pins:["网表比对","检查引脚和网络差异","pins",""],
 impedance:["阻抗估算","微带线与带状线","wave","blue"],
 bom:["BOM 核对","校验位号与数量","bom","orange"],
 G04:["电阻选配","计算串并联阻值","resistor","purple"]
};
let app,seq=0,busy=false,page="home",recent=[],log=[],connections={},noticeTimer;
const pending=new Map(), modal=$("modal");
function notify(s,failed=false){
  text("toast",s);$("toast").hidden=false;$("toast").className=failed?"fail":"";
  clearTimeout(noticeTimer);noticeTimer=setTimeout(()=>$("toast").hidden=true,failed?5500:2700);
}
function record(s){
  log.unshift([new Date().toLocaleTimeString("zh-CN",{hour12:false}),s]);log.length=Math.min(log.length,80);
  $("log").innerHTML=log.map(([t,v])=>'<div class="logline"><time>'+esc(t)+'</time><span>'+esc(v)+'</span></div>').join("");
}
async function copyText(s){
  try{await navigator.clipboard.writeText(s)}
  catch{
    const area=document.createElement("textarea");area.value=s;(modal.open?modal:document.body).append(area);area.select();
    const ok=document.execCommand("copy");area.remove();
    if(!ok)throw Error("复制失败，请手动选中内容");
  }
  notify("已复制到剪贴板");
}
function request(action,args={}){
  const id=++seq;
  if(JSON.stringify(args).length>1000000) return Promise.reject(Error("输入过大，请缩短后重试"));
  return new Promise((resolve,reject)=>{
    pending.set(id,{resolve,reject});
    try{window.chrome.webview.postMessage({id,action,args})}
    catch(err){pending.delete(id);reject(err)}
  });
}
function receive({data:m}){
  if(m.type==="design_image"&&pending.has(m.id)){
    const img=document.createElement("img");img.alt=m.label;
    img.src="data:image/png;base64,"+m.png;$("designResult").append(img);return;
  }
  if(m.type==="progress"){text("activity",m.message);record(m.message);return}
  if(m.type==="error"&&!m.id){
    for(const item of pending.values())item.reject(Error(m.error));
    pending.clear();notify(m.error,true);return;
  }
  const item=pending.get(m.id);
  if(!item)return;
  pending.delete(m.id);
  if(m.error)item.reject(Error(m.error));else item.resolve(m.result);
}
async function task(title,output,f){
  if(busy)return notify("请等待正在执行的操作完成");
  $("toast").hidden=true;
  busy=true;record(title);
  const inputs=$$("main :is(input,select,textarea):enabled");
  inputs.forEach(el=>el.disabled=true);
  text("activity",title+"…");$("activity").hidden=false;
  if(output)$(output).innerHTML=empty("history",title,"正在处理，请稍候。");
  try{
    await f();record(title+" · 已返回结果");
  }catch(e){
    if(output)$(output).innerHTML=empty("alert","操作未完成",e.message);
    record(title+" · 未完成");notify(e.message,true);
  }finally{inputs.forEach(el=>el.disabled=false);busy=false;$("activity").hidden=true}
}
function openDialog(title,html){
  if(modal.open)modal.close();
  modal.innerHTML='<div class="panelTitle"><h2>'+esc(title)+'</h2><span class="fill"></span><button class="icon" data-act="close" aria-label="关闭">'+icon("close")+'</button></div>'+html;
  modal.showModal();
}
function confirmBox(title,body,yes="确认继续"){
  return new Promise(resolve=>{
    openDialog(title,body+'<div class="row"><button id="no">取消</button><button id="yes" class="primary">'+esc(yes)+'</button></div>');
    $("no").focus();$("no").onclick=()=>modal.close();$("yes").onclick=()=>modal.close("yes");
    modal.returnValue="";
    modal.addEventListener("close",()=>resolve(modal.returnValue==="yes"),{once:true});
  });
}
function go(to){
  if(!names[to])return;
  $("toast").hidden=true;
  if(modal.open)modal.close();
  document.querySelector(".studio").classList.remove("full");
  page=to;
  $$("main>section").forEach(el=>el.hidden=el.id!==page);
  $$("nav button").forEach(el=>el.classList.toggle("active",el.dataset.go===(page==="calc"?"home":page)));
  $("crumb").innerHTML=(to==="home"?"":'<button data-go="home" class="link">工作台</button>'+icon("next"))+names[to];
  document.querySelector("main").scrollTop=0;
  if(to==="board"&&!$("boardArt").src)loadArt();
  if(to==="tools"&&!currentCode)filterTools();
  if(to==="models")$("modelBrief").value=$("brief").value;
  if(to==="exchange")exchangeRefresh();
}
function theme(light){
  document.documentElement.classList.toggle("light",light);
  $("theme").innerHTML=icon(light?"moon":"sun");
  $("theme").title=light?"切换至深色":"切换至浅色";
}
function rememberLayout(){
  request("appearance",{light:document.documentElement.classList.contains("light"),collapsed:document.body.classList.contains("collapsed")})
    .catch(()=>notify("当前外观仅本次有效。"));
}
function historyRows(list){
  return list.map((row,i)=>'<button class="historyRow" data-history="'+i+'">'+tile("pcb","small "+(row.chip==="ZET6"?"blue":""))+
   '<span>STM32F103'+esc(row.chip)+'<small>'+esc(row.components)+' 个器件　·　'+esc(row.endpoints)+' 个连接点</small></span><span class="fill"></span>'+
   '<span class="stamp">'+esc(row.time.slice(5,16))+'</span>'+badge(row.clear?"检查通过":"待处理",row.clear?"good":"bad")+icon("next")+'</button>').join("") ||
   empty("history","暂无检查记录","在工程操作中选择一个样板，运行副本检查。");
}
async function refresh(){
  recent=await request("recent");
  $("recent").innerHTML=historyRows(recent.slice(0,3));
  $("historyItems").innerHTML=historyRows(recent);
}
function health(){
  $("health").innerHTML=[["pcb","嘉立创 EDA","eda"],["plug","MCP 接口","mcp"],["box","AI 模型","models"]].map(([k,title,id])=>{
    let txt=id==="models"?$("provider").value==="ollama"?"本机 Ollama":$("provider").value:
             connections[id]===undefined?"待检测":connections[id]?"已就绪":"待检查";
    return '<button class="device" data-go="'+(id==="models"?"models":"connect")+'">'+tile(k,"small")+title+'<span class="fill"></span>'+badge(txt,connections[id]?"good":"")+icon("next")+'</button>';
  }).join("");
}
function showReport(r){
  openDialog("STM32F103"+r.chip+" · 历史检查",badge(r.clear?"当时检查通过":"当时存在待处理项",r.clear?"good":"bad")+
    numbers({"ERC":r.erc,"DRC":r.drc,"飞线":r.ratlines},true)+entry("记录时间",r.time)+entry("样板副本",r.project)+entry("器件",r.components)+entry("连接点",r.endpoints)+
    '<p>仅代表上次检查结果。复测会另建新副本。</p><div class="row"><button id="copyPath">复制相对路径</button><button class="primary" id="openRef">浏览参考样板</button></div>');
  $("copyPath").onclick=()=>copyText(r.project);
  $("openRef").onclick=()=>{selectChip(r.chip);go("board");tab("ref")};
}
function help(){
  openDialog("使用指南",'<div class="stack">'+
    '<h3>文件协作 · 免 API Key</h3><p>生成本机任务文件，把指令交给有本地文件权限的 AI 助手。等助手写回回复，在「文件协作」选择对应任务读取。无需把密钥或工程粘贴进对话。</p>'+
    '<h3>已有 AI 助手</h3><p>在「AI 设计任务」写下需求，复制接入说明，交给能打开本仓库的本机助手。使用当前会话及其额度。</p>'+
    '<h3>普通聊天窗口</h3><p>选择模块，复制提问。检查脱敏内容后交给助手，将 JSON 回复粘贴回来，点击「本地核对」。</p>'+
    '<h3>直连模型</h3><p>在「模型接入」填写模型 ID，预览请求后单次发送。外部服务可能收费。密钥不会写到运行记录。</p>'+
    '<h3>专业版操作</h3><p>浏览参考样板时不启动专业版。查看计划并确认后，只在新副本上处理。历史检查不能代替板厂复核或实物验证。</p>'+
    note("Ctrl + K 搜索工具与操作，Esc 退出弹窗或放大预览。")+'</div>');
}

// Keep file tasks separate from the model form. No response text can dispatch a command.
let exchangeCurrent=null, exchangeVersion=0;
async function exchangeRefresh(){
  const version=++exchangeVersion;
  try{
    const rows=await request("exchange_list");
    if(version!==exchangeVersion)return;
    text("exchangeCount",rows.length);
    $("exchangeList").innerHTML=rows.map(r=>
      '<button data-exchange-id="'+esc(r.id)+'" aria-current="'+(exchangeCurrent?.id===r.id)+'">'+
      '<span class="codeTag">'+esc(r.module)+'</span><span>'+esc(r.task)+'</span>'+
      badge(r.status==="received"?"有回复":"待回复")+
      '<small>'+esc(r.created)+'　·　'+esc(r.id)+'</small></button>'
    ).join("")||empty("folder","暂无本机任务","已生成的文件任务可在此处重新打开。");
  }catch(e){
    if(version!==exchangeVersion)return;
    text("exchangeCount","—");
    $("exchangeList").innerHTML=note(e.message,"warn");
  }
}
let pollTimer;
function paintStep(p){
  const box=$("exchangeStep");
  if(!box)return;
  if(!p){box.textContent="等待助手上报计划进度";return}
  const age=Date.now()-Date.parse(p.at);
  box.innerHTML='<strong>'+esc(p.stage)+' · '+p.percent+'% （'+p.done+' / '+p.total+'）</strong>'+
      '<progress max="100" value="'+p.percent+'" aria-label="任务计划进度"></progress>'+
      '<div>'+esc(p.detail)+'</div><span class="mini">助手上报 · '+esc(new Date(p.at).toLocaleTimeString())+
      (age>180000?' · 超过 3 分钟未更新':'')+' · 进度不代表工程验收</span>';
}
function watchStep(id){
  clearTimeout(pollTimer);
  const box=$("exchangeStep");
  if(!box)return;
  const valid=()=>box.isConnected && exchangeCurrent?.id===id;
  async function poll(){
    if(!valid())return;
    if(!busy && page==="exchange" && !document.hidden){
      try{
        const result=await request("exchange_load",{id});
        if(!valid())return;
        if(busy||result.id!==id){pollTimer=setTimeout(poll,4000);return}
        if(result.status!=="pending"){
          box.textContent="已收到回复，请点击「读取回复」核对。";
          return;
        }
        paintStep(result.progress);
      }catch(e){if(valid())box.textContent="进度暂不可读，请检查任务文件。"}
    }
    if(valid())pollTimer=setTimeout(poll,4000);
  }
  pollTimer=setTimeout(poll,4000);
}
function exchangeDisplay(job){
  const labels={pending:"待回复",proposal:"已核对提案",evidence:"已收到记录"};
  if(!Object.hasOwn(labels,job.status))throw Error("无法识别文件任务状态");
  const waiting=job.status==="pending";
  let html='<div class="panelTitle wrap"><h2>任务详情</h2>'+badge(job.module)+
    '<span class="fill"></span>'+badge(labels[job.status])+'</div>'+
    '<div class="exchangeRequest"><p>'+esc(job.task)+'</p><code>'+esc(job.path)+'</code></div>'+
    '<div class="row wrap">'+
    (waiting?'<button class="primary" data-act="exchangeCopy">'+icon("copy")+'复制助手指令</button>':"")+
    '<button data-act="exchangeReload">'+icon("refresh")+(waiting?"读取回复":"重新核对")+'</button>'+
    '<button class="link" data-act="exchangeReuse">复用需求</button></div>';
  if(waiting){
    html+=note("把指令交给已打开本仓库的 AI 助手。等它写好 response.json 后，点击「读取回复」。")+
      '<div id="exchangeStep" class="exchangeRequest"></div>'+raw(job.instruction,"预览助手指令");
  }else if(job.status==="proposal"){
    html+='<div class="exchangeResponse">'+summarize(job.review,true)+'</div>';
  }else{
    const r=job.evidence;
    html+='<div class="exchangeResponse"><div class="panelTitle wrap"><h2>'+esc(r.board)+'</h2>'+badge(r.stage)+'</div>'+
      '<p>'+esc(r.summary)+'</p>'+note("任务编号与指纹匹配。以下为助手提交的记录，工作台未据此执行工程或判定验收。");
    if(r.checks.length)html+=table(["检查项","结果","依据"],r.checks.map(c=>[c.item,c.result,c.source]));
    if(r.risks.length)html+='<h3>待确认与风险</h3>'+r.risks.map(s=>note(s,"warn")).join("");
    html+=raw(r,"查看助手记录")+'</div>';
  }
  html+=raw({id:job.id,created:job.created,request_sha256:job.request_sha256},"核对任务编号与指纹");
  exchangeCurrent=job;
  const panel=$("exchangeResult");
  panel.innerHTML=html;
  if(waiting){paintStep(job.progress);watchStep(job.id)}
  panel.scrollTop=0;
  if(window.matchMedia("(max-width:885px)").matches)panel.scrollIntoView({block:"start"});
}
async function espExample(view){
  const modes={board:"PCB 布线",mcu:"主控与排针",power:"供电与启动"};
  if(!Object.hasOwn(modes,view))return;
  await task("查看 ESP32 评审样板","exchangeResult",async()=>{
    const src=await request("artwork",{chip:"ESP32",view});
    const target=$("exchangeResult");
    target.innerHTML='<div class="panelTitle wrap"><h2>ESP32-WROOM-32E</h2>'+badge("A01 · 评审样板")+'</div>'+
      '<p>65 × 40 mm · 四层 · USB-C 仅供电 · 外接 3.3 V 串口下载</p>'+
      '<div class="row footActions wrap">'+Object.entries(modes).map(([v,title])=>
        '<button class="'+(view===v?'primary':'link')+'" data-esp="'+v+'">'+title+'</button>').join("")+'</div>'+
      '<div class="espArt"><img id="espImage" alt="'+modes[view]+'"></div>'+
      '<p class="mini">点图切换原始尺寸。图纸来自仓库样板，与当前任务分开。</p>'+
      note("A01 存档时重开复检，ERC、DRC、飞线均为 0。实板功能、射频和温升待验证。")+
      '<div class="row footActions wrap"><button data-act="espDraft">用此需求起草</button>'+
      (exchangeCurrent?'<button class="link" data-act="exchangeReload">返回原任务</button>':'')+'</div>';
    const img=$("espImage");
    img.src=src;
    img.onclick=()=>img.classList.toggle("actual");
    target.scrollTop=0;
    if(window.matchMedia("(max-width:885px)").matches)target.scrollIntoView({block:"start"});
  });
}
async function exchangeOpen(id){
  await task("核对本机文件任务","exchangeResult",async()=>{
    exchangeCurrent=null;
    const result=await request("exchange_load",{id});
    if(result.id!==id)throw Error("回复与所选任务不匹配");
    exchangeDisplay(result);
  });
  await exchangeRefresh();
}
function cornerOptions(){
  const needs=["矩形","多边形","三角形"].includes(val("boardShape"));
  $("cornerChoice").hidden=!needs;
  $("radiusChoice").hidden=!needs||val("boardCorner")!=="指定半径";
}
$("boardShape").onchange=$("boardCorner").onchange=cornerOptions;
function outlineRequest(){
  const shape=val("boardShape");
  if(!shape)return "";
  let s="板框形状："+shape;
  if(["矩形","多边形","三角形"].includes(shape)){
    const mode=val("boardCorner");
    if(mode==="指定半径"){
      const radius=Number(val("cornerRadius"));
      if(!Number.isFinite(radius)||radius<=0)throw Error("圆角半径应大于 0 mm");
      s+="，圆角半径 "+radius+" mm";
    }else s+="，圆角："+mode;
  }
  return "\n"+s;
}
let lastDesign=null;
function designExample(value){
  $("designText").value=value;$("designImage").value="";$("designJob").value="";
}
async function designPhoto(){
  const f=$("designImage").files[0];
  if(!f)return "";
  if(f.size>16000000 || !["image/png","image/jpeg","image/webp"].includes(f.type))throw Error("请选择 16 MB 以内的 PNG、JPEG 或 WebP");
  const bmp=await createImageBitmap(f);
  const c=document.createElement("canvas"),s=Math.min(1,300/bmp.width,300/bmp.height);
  c.width=Math.max(1,Math.round(bmp.width*s));c.height=Math.max(1,Math.round(bmp.height*s));
  c.getContext("2d").drawImage(bmp,0,0,c.width,c.height);bmp.close();
  return c.toDataURL("image/png").split(",")[1];
}
async function designBuild(){
  await task("生成评审方案","designResult",async()=>{
    const image=await designPhoto(),txt=val("designText")||(image?"照片艺板":"");
    if(!txt || (val("secret")&&txt.includes(val("secret"))))throw Error("请填写需求并移除密钥");
    const o=await request("design_preview",{job:val("designJob"),text:txt,mode:val("designMode"),image});
    const spec=o.spec;
    const body=entry("模式",o.native?"专业版独立副本":"本机评审草案")+
      (o.mcu?entry("板型",o.mcu+" · "+o.size_mm.join(" × ")+" mm")+entry("稳压器",o.regulator)+
      entry("试跑",spec.logic==="button"?"按下亮灯":"每 "+spec.ms+" ms 翻转")+entry("数量",spec.quantity)+note(o.note):
      note(spec.outline||spec.card.package))+raw(o.changed,"查看全部参数变化")+note(o.scope);
    $("designResult").innerHTML=body;
    if(!await confirmBox("核对本次生成范围",body,"生成新版本"))return;
    const r=await request("design_run",{ticket:o.ticket});
    lastDesign=r;$("designJob").value=r.job;$("designImage").value="";
    $("designResult").innerHTML=entry("任务编号",r.job)+entry("版本目录",r.path)+
      raw(r.changed,"参数变化")+raw(r.files,"产物变化")+raw(r.native||spec.card||spec,"复核与任务参数")+
      Object.entries(r.images).map(([n,v])=>'<figure><img alt="'+esc(n)+'" src="data:image/png;base64,'+v+'"><figcaption>'+esc(n)+'</figcaption></figure>').join("");
  });
}
async function exchangeCreate(){
  const args={module:val("exchangeModule"),task:val("exchangeBrief")};
  if(!args.task)throw Error("请先填写本次文件任务的需求");
  args.task+=outlineRequest();
  if(args.task.length>12000)throw Error("需求和板框设置总计不能超过 12000 字符");
  if($("secret").value&&args.task.includes($("secret").value))throw Error("请移除需求中的密钥");
  if(!await confirmBox("确认生成本机任务",entry("当前模块",args.module)+
    '<pre>'+esc(args.task)+'</pre>'+note("需求会以明文保存在 .local/exchange 下的新目录。请确认已去除敏感信息。生成任务不会自动调用模型。"),"生成文件"))return;
  await task("生成本机任务文件","exchangeResult",async()=>{
    exchangeCurrent=null;
    exchangeDisplay(await request("exchange_create",args));
  });
  await exchangeRefresh();
}
async function exchangeDraft(source){
  const draft=source||{task:val("brief"),module:val("module")};
  if(!draft.task){
    if(page==="exchange"){go("task");$("brief").focus()}
    else{go("exchange");$("exchangeBrief").focus()}
    return;
  }
  if(val("exchangeBrief")&&(val("exchangeBrief")!==draft.task||val("exchangeModule")!==draft.module)&&
    !await confirmBox("替换文件任务草稿","<p>只替换当前输入的需求和模块，保留所有已生成的任务。</p>","替换草稿"))return;
  if(!app.modules.includes(draft.module))throw Error("当前版本找不到此任务模块");
  $("exchangeModule").value=draft.module;
  $("exchangeBrief").value=draft.task;
  $("boardShape").value="";$("boardCorner").selectedIndex=0;$("cornerRadius").value="";cornerOptions();
  if(page!=="exchange")go("exchange");
  $("exchangeBrief").focus();
}

// All model strings go through esc/textContent. A proposal is only reviewed here.
let modelTicket=null,boardTicket=null,pipelineTicket=null;
function summarize({display_tables=[],...result},readOnly=false){
  const r=result.proposal||result, data=r.local_result;
  let html='<div class="panelTitle"><h2>核对结果</h2>'+badge("未写入工程")+'</div>';
  if(result.platform)html+=entry("模型",result.platform+" / "+result.model);
  html+='<p>'+esc(r.summary)+'</p>';
  if(r.questions?.length)html+=r.questions.map(q=>note(q.question)).join("");
  if(r.tool==="pins")html+=pinResult(data,r.model_supplied_arguments);
  else if(r.tool==="impedance")html+='<div class="resistance">'+esc(data.ohm)+' Ω</div>'+note(data.evidence);
  else if(r.tool==="bom")html+='<div class="resistance">'+esc(data.count)+' 个位号</div><p>'+esc(data.refs.join("、"))+'</p>';
  else if(r.tool==="workbench"){
    if(data.by_action){
      html+=numbers({"结果表":data.tables,"结果行":data.rows,"待复核":data.attention});
      if(data.attention)html+=table(["项目","待复核行数"],Object.entries(data.by_action));
    }
    if(data.row_changes){
      const c=data.row_changes.counts;
      html+=numbers({"变更":c.changed,"新增":c.added,"缺少":c.missing});
    }
    if(Array.isArray(data.items)){
      html+=entry("需复核的结果行",data.count);
      if(data.count)html+=table(["来源","行号","原因"],data.items.slice(0,300).map(item=>[item.source,item.row,item.reason]));
      if(data.count>300)html+=note("先显示 300 项，完整内容请展开原始数据。");
    }
    let last="";
    for(const row of display_tables){
      if(last!==row.code)html+='<h3>'+esc(app.catalog.find(x=>x.code===row.code)?.name||row.code)+'</h3>';
      last=row.code;
      html+='<p>'+esc(row.title)+'</p>'+table(row.columns,row.rows);
      if(row.total>row.rows.length)html+=note("共 "+row.total+" 行，请展开原始数据查看全部结果。");
    }
  }else if(r.tool==="design"){
    html+=entry("待核对需求",r.model_supplied_arguments.text)+raw(r.local_result,"查看参数与范围");
    if(!readOnly)html+='<button class="primary" data-design-proposal="'+esc(r.model_supplied_arguments.text)+'">带入评审板草稿</button>';
  }else if(r.tool==="redraw"){
    const a=r.model_supplied_arguments;
    html+=entry("样板","STM32F103"+a.chip)+entry("画法",a.style);
    html+=readOnly?note("此处仅供查阅。请在「工程操作」确认样板及画法。"):
      '<div class="row footActions"><button class="primary" data-chip-proposal="'+esc(a.chip)+'" data-style-proposal="'+esc(a.style)+'">查看重绘提案 '+icon("forward")+'</button></div>';
  }else if(data)html+=raw(data,"展开本地计算结果");
  return html+raw(result);
}
function reviewSample(){
  return task("试跑公开示例","taskResult",async()=>{
    const r=await request("review",{text:json(app.sample)});
    $("taskResult").innerHTML=note("合成示例 · 未覆盖您的回复草稿")+summarize(r);
  });
}
async function accept(){
  const source=val("reply");
  if(!source)throw Error("请先粘贴助手的 JSON 回复");
  await task("核对提案","taskResult",async()=>{
    const value=await request("review",{text:source});
    $("taskResult").innerHTML=summarize(value);
  });
}
function examples(){
  const questions=[["M01","设计一块 USB-C 供电的 STM32 开发板，带 SWD、串口和状态指示灯。请先核对需求与未确定项。"],
   ["M04","在 STM32F103C8T6 公开样板副本上，按标签画法重画两页接线，保留 PCB。请返回待审核提案。"],
   ["M05","估算微带线阻抗，介电常数 4.2，线宽 0.2 mm，铜厚 0.035 mm，介质厚 0.12 mm，阻焊修正 3 Ω。"]];
  openDialog("选择示例 · 追加到需求",'<div class="stack">'+questions.map(([m,t],i)=>'<button data-q="'+i+'">'+badge(m)+esc(t)+'</button>').join("")+'</div>');
  $$("[data-q]").forEach(b=>b.onclick=()=>{
    const [m,t]=questions[b.dataset.q];modal.close();$("module").value=m;
    $("brief").value=(val("brief")?val("brief")+"\n":"")+t;syncBrief("brief");
  });
}
function invalidate(kind){
  // A completed result is tied to its old inputs even after the ticket was consumed.
  if(!busy&&document.body.dataset.ready){
    const msg={model:"请先预览本次请求。",board:"请重新查看当前样板的计划。",pipeline:"请重新检查会话与工程声明。"};
    $(kind+"Result").innerHTML=note(msg[kind]);
  }
  if(kind==="model"){
    $("send").disabled=true;
    if(!modelTicket)return;
    modelTicket=null;
  }else if(kind==="board"){
    $("boardRun").disabled=true;
    if(!boardTicket)return;
    boardTicket=null;
  }else{
    text("advance","检查前置条件");
    if(!pipelineTicket)return;
    pipelineTicket=null;
  }
  request("clear",{target:kind}).catch(()=>{});
}
function syncBrief(id){
  $(id==="brief"?"modelBrief":"brief").value=$(id).value;
  text("length",$("brief").value.length+" / 12000");invalidate("model");
}
function providerChanged(){
  invalidate("model");$("secret").value=$("base").value=$("modelId").value="";
  const p=app.providers.find(x=>x.id===val("provider"));
  $("baseWrap").hidden=p.id!=="custom";$("keyWrap").hidden=p.id==="ollama";
  text("providerKind",p.id==="ollama"?"本机":"外部接口");
  text("envHint","留空将尝试读取 "+p.env+"，确认发送后清空输入栏。");
  text("modelNote",p.id==="ollama"?"使用本机已启动的 Ollama 和已安装模型。":"只发送预览内容，可能产生平台费用。切换平台或更改地址将清空密钥。");
  health();
}
const modelArgs=()=>({module:val("module"),task:val("brief"),provider:val("provider"),model:val("modelId"),base:val("base")});
async function previewModel(){
  await task("准备单次请求","modelResult",async()=>{
    invalidate("model");
    const args=modelArgs(),key=$("secret").value;
    if(!args.task||!args.model)throw Error("请填写模型 ID 与本次任务");
    if(key&&Object.values(args).some(v=>v.includes(key)))throw Error("请从任务与地址中移除密钥");
    const {ticket,url,model,prompt}=await request("model_preview",args);
    if(json(modelArgs())!==json(args))throw Error("内容已改变，请重新预览");
    modelTicket={ticket,url,model,args};
    $("modelResult").innerHTML='<h2>请求预览</h2>'+entry("目标地址",url)+entry("模型",model)+entry("正文",prompt.length+" 字符")+'<pre>'+esc(prompt)+'</pre>';
    $("send").disabled=false;
  });
}
async function sendModel(){
  const prior=modelTicket;
  if(busy||!prior||json(modelArgs())!==json(prior.args))return notify("请先重新预览");
  if(!await confirmBox("发送本次请求",entry("地址",prior.url)+entry("模型",prior.model)+'<p>仅发送已预览的内容，使用指定平台的额度。外部服务可能收费。</p>',"仅发送一次"))return;
  if(!modelTicket||modelTicket!==prior)return;
  const secret=$("secret").value;
  $("secret").value="";modelTicket=null;$("send").disabled=true;
  await task("等待模型回复","modelResult",async()=>{
    const reply=await request("model_send",{ticket:prior.ticket,secret});
    $("modelResult").innerHTML=summarize(reply);
  });
}
async function setup(target){
  await task(target==="eda"?"检测专业版连接":"初始化并回读 MCP","connectResult",async()=>{
    let info=await request("setup",{target}), r=info[target],ok=target==="eda"?r.ready:r.passed;
    connections[target]=ok;health();
    $("connectResult").innerHTML='<div class="panelTitle"><h2>诊断结果</h2>'+badge(ok?"已就绪":"待检查",ok?"good":"bad")+'</div>'+
      entry("本机 Python",info.python)+entry("工具索引",info.components+" 项")+
      (target==="eda"?entry("桥接版本",r.bridge_version||"未取得")+entry("可用会话",r.sessions?.length??"未取得")+(!ok?note((r.issues||[]).join("，"),"warn"):""):
        (ok?entry("工具数量",r.tools)+entry("配置文件",r.config)+note("仅供可信本机助手导入。文件含令牌，请勿粘贴到对话。"):note(r.reason,"warn")))+raw(info);
  });
}
let chip,view="board",artId=0,scale=1,dx=0,dy=0,drag=null;
const imageNode=$("boardArt");
function offset(){
  const box=imageNode.parentNode;
  dx=Math.min(box.clientWidth*scale/2,Math.max(-box.clientWidth*scale/2,dx));
  dy=Math.min(box.clientHeight*scale/2,Math.max(-box.clientHeight*scale/2,dy));
  imageNode.style.setProperty("--transform","translate("+dx+"px,"+dy+"px) scale("+scale+")");
  text("zoom",Math.round(100*scale)+"%");
}
function fit(){scale=1;dx=dy=0;offset()}
function zoom(n){scale=Math.max(1,Math.min(9,scale*n));if(scale===1)fit();else offset()}
function expand(){document.querySelector(".studio").classList.toggle("full");fit()}
async function loadArt(){
  let id=++artId;
  imageNode.hidden=true;text("imageNote","正在读取样板图…");
  $$("[data-view]").forEach(b=>b.classList.toggle("active",b.dataset.view===view));
  try{
    const img=await request("artwork",{chip,view});
    if(id!==artId)return;
    imageNode.src=img;imageNode.hidden=false;text("imageNote","");fit();
  }catch(e){if(id===artId)text("imageNote",e.message)}
}
function selectChip(which){
  if(chip!==which){chip=which;invalidate("board");if(page==="board")loadArt();else imageNode.removeAttribute("src")}
  $$("[data-chip]").forEach(b=>b.classList.toggle("active",b.dataset.chip===chip));
}
function tab(id){
  $("ref").hidden=id!=="ref";$("m14").hidden=id!=="m14";
  $$("[data-tab]").forEach(b=>b.classList.toggle("active",b.dataset.tab===id));
}
function styleChanged(){
  invalidate("board");
  $("rulesWrap").hidden=val("style")!=="其它";
  const e=["只读检查独立副本，保留当前画法。","用同名网络标签连接各引脚。","器件间实线连接，电源与地使用符号。","两脚元件优先实接，多脚器件优先标签。","由 AI 按约束自行选择，最终成品可能不理想。","请填写自定义接线规则。"];
  text("explain",e[$("style").selectedIndex]);
}
function boardArgs(){
  return {chip,style:val("style")||null,rules:val("style")==="其它"?JSON.parse(val("rules")):null};
}
async function previewBoard(){
  await task("生成样板计划","boardResult",async()=>{
    invalidate("board");
    const args=boardArgs();
    const {ticket,...info}=await request("board_preview",args);
    if(json(boardArgs())!==json(args))throw Error("设置已变化，请重新预览");
    boardTicket={ticket,info,args};
    $("boardRun").disabled=false;
    $("boardResult").innerHTML='<h3>待确认计划</h3>'+entry("样板",info.target)+entry("器件数量",info.components)+entry("画法",info.style||"保持现状")+
      '<p>'+esc(info.operation)+'</p>'+(info.warning?note(info.warning,"warn"):"")+raw(info,"查看计划详情");
  });
}
async function runBoard(){
  if(busy||!boardTicket||json(boardArgs())!==json(boardTicket.args))return notify("请重新查看计划");
  const {ticket,info}=boardTicket;
  if(!await confirmBox("确认在新副本运行",entry("目标样板",info.target)+entry("操作",info.operation)+entry("画法",info.style||"保持现状")+
    '<p>将在 .local 目录新建副本，启动专业版离线会话。可能需要几分钟。</p>'+(info.warning?note(info.warning,"warn"):""),"运行副本"))return;
  if(boardTicket?.ticket!==ticket)return;
  boardTicket=null;$("boardRun").disabled=true;
  await task("专业版检查","boardResult",async()=>{
    const result=await request("board_run",{ticket}),r=result.review;
    $("boardResult").innerHTML=badge(r.clear?"原生检查通过":"检查未通过",r.clear?"good":"bad")+
       numbers({"ERC":Object.values(r.erc).reduce((a,b)=>a+b,0),"DRC":r.drc_count,"飞线":r.ratlines},true)+
       entry("样板",info.target)+entry("副本",result.project)+entry("逐脚检查",r.endpoints+" 个连接点")+note("仅作工程复核，未验证实物。")+raw(result);
    await refresh();
  });
}
const pipeArgs=()=>({script:val("script"),pcb:val("pcb"),sch:val("sch")});
async function pipeline(){
  if(busy)return;
  const args=pipeArgs(),prior=pipelineTicket;
  if(prior){
    if(json(args)!==json(prior.args))return invalidate("pipeline");
    const write=prior.info.write_plan;
    if(!await confirmBox(write?"确认写入 PCB 副本":"确认 autoNC 清单",entry("副本",prior.info.target)+entry("PCB 会话",args.pcb)+entry("原理图会话",args.sch)+
      '<p>'+(write?"按当前计划试写、布局、布线与收尾。":"已核对当前清单，继续生成写入计划。")+'</p>',write?"确认执行":"继续生成计划"))return;
  }
  await task("运行 M14","pipelineResult",async()=>{
    pipelineTicket=null;text("advance","检查前置条件");
    const {ticket,...info}=await request("pipeline",{...args,ticket:prior?.ticket||""});
    if(ticket&&json(args)===json(pipeArgs())){
      pipelineTicket={ticket,info,args};text("advance",info.write_plan?"确认写入计划":"核对 autoNC");
    }
    $("pipelineResult").innerHTML='<h2>'+(info.complete?"执行完成":"待审核")+'</h2><pre>'+esc(json(info))+'</pre>';
  });
}

let currentCode="",category="全部",specData;
function filterTools(){
  const query=val("filter").toLowerCase();
  const list=app.catalog.filter(c=>(category==="全部"||c.category===category)&&
    (c.code+c.name+c.category).toLowerCase().includes(query));
  $$("[data-cat]").forEach(b=>b.classList.toggle("active",b.dataset.cat===category));
  $("list").innerHTML=list.map(r=>'<button data-code="'+esc(r.code)+'"><span class="codeTag">'+esc(r.code)+'</span>'+esc(r.name)+'</button>').join("");
  if(list.length)showSpec(list[0].code);else{
    currentCode="";$("spec").innerHTML=empty("search","没有匹配项","换个关键词或切换分类。");
  }
}
async function showSpec(code){
  currentCode=code;
  $$("[data-code]").forEach(b=>b.classList.toggle("active",b.dataset.code===code));
  const r=app.catalog.find(r=>r.code===code);
  $("spec").innerHTML='<span class="spinner"></span>';
  const desc=await request("component",{code});
  if(currentCode!==code)return;
  specData=desc;
  const actionable=desc.example||desc.text;
  $("spec").innerHTML='<div class="panelTitle"><span class="codeTag">'+esc(code)+'</span><h2>'+esc(r.name)+'</h2></div>'+
    '<div class="row wrap">'+(actionable?'<button class="primary" data-act="useSpec">'+(desc.example?"载入合成示例":"用于设计任务")+'</button>':'<button data-act="help">查看接入说明</button>')+
    '<button data-act="command">'+icon("copy")+'复制验证命令</button></div>'+
    entry("来源",r.source)+(desc.example?'<pre>'+esc(json(desc.example.arguments))+'</pre>':desc.text?'<div class="detail">'+esc(desc.text)+'</div>':note("共享入口，验证命令可用于检查相关功能。"))+
    raw(r.cases.join("\n"),"关联测试 · "+r.cases.length+" 项");
}
async function useSpec(){
  if(!currentCode)return;
  if(specData.example){
    if(val("reply")&&!await confirmBox("替换回复草稿","<p>将用合成数据替换「助手回复」的内容，设计需求保留。</p>"))return;
    $("reply").value=json(specData.example);go("task");await accept();
  }else{$("module").value=currentCode;invalidate("model");go("task");$("brief").focus()}
}
function searchPalette(){
  let matches=[],index=0;
  const rows=[...Object.entries(names).filter(([i])=>i!=="calc").map(([i,n])=>[n,"页面",()=>go(i)]),
    ...Object.entries(calculators).map(([i,[n]])=>[n,"工具",()=>useCalc(i)]),
    ...app.catalog.map(c=>[c.name,c.code,()=>{
      category="全部";$("filter").value=c.code;go("tools");filterTools();if(currentCode!==c.code)showSpec(c.code);
    }])];
  openDialog("快速查找",'<input id="query" autocomplete="off" placeholder="搜索模块、工具或操作，如 M04、阻抗"><div class="hits" id="hits"></div>');
  function display(){
    matches=rows.filter(([n,k])=>(n+k).toLowerCase().includes(val("query").toLowerCase())).slice(0,24);
    $("hits").innerHTML=matches.map(([n,k],i)=>'<button data-hit="'+i+'"><span class="codeTag">'+esc(k)+'</span>'+esc(n)+'</button>').join("")||empty("search","未找到匹配项","请尝试其他关键词");
    index=0;choose(0);
  }
  function choose(i){
    if(!matches.length)return;
    index=(i+matches.length)%matches.length;
    $$("[data-hit]").forEach((b,i)=>b.classList.toggle("selected",index===i));
    $("hits").children[index].scrollIntoView({block:"nearest"});
  }
  function jump(i){if(matches[i]){modal.close();matches[i][2]()}}
  $("query").oninput=display;
  $("query").onkeydown=e=>{
    if(e.isComposing)return;
    if(["ArrowDown","ArrowUp","Enter"].includes(e.key)){
      e.preventDefault();
      if(e.key==="Enter")jump(index);else choose(index+(e.key==="ArrowDown"?1:-1));
    }
  };
  $("hits").onclick=e=>{const b=e.target.closest("[data-hit]");if(b)jump(b.dataset.hit)};
  display();$("query").focus();
}
function pinResult(r,args){
  let rows=[];
  const name=v=>v===undefined?"缺少引脚":v===null?"未连接":v;
  for(const ref of new Set([...Object.keys(args.schematic),...Object.keys(args.pcb)])){
    const a=Object.hasOwn(args.schematic,ref)?args.schematic[ref]:{},b=Object.hasOwn(args.pcb,ref)?args.pcb[ref]:{};
    for(const pin of new Set([...Object.keys(a),...Object.keys(b)])){
      let x=Object.hasOwn(a,pin)?a[pin]:undefined,y=Object.hasOwn(b,pin)?b[pin]:undefined;
      if(x!==y&&rows.length<300)rows.push([ref,pin,name(x),name(y)]);
    }
  }
  return numbers({"仅原理图":r.schematic_only,"仅 PCB":r.pcb_only,"网名不符":r.net_mismatch},true)+
   (rows.length?'<h3>差异明细'+(rows.length===300?" · 前 300 条":"")+"</h3>"+table(["位号","引脚","原理图","PCB"],rows):
   note("本次输入的引脚与网络一致。该结果未检查实际画布。"));
}
const calcData={};
let calcId="pins";
function numeric(id,title,value){
  return '<label>'+title+'<input id="'+id+'" type="number" step="any" value="'+value+'"></label>';
}
function inputs(id){
  if(id==="pins")return note("每行填写位号、脚号、网名，用逗号或制表符分隔。可直接粘贴三列表格。")+
     '<label>原理图<textarea class="code" id="leftPins" rows="4">R1,1,VCC\nR1,2,OUT\nC1,1,OUT\nC1,2,GND</textarea></label>'+
     '<label>PCB<textarea class="code" id="rightPins" rows="4">R1,1,VCC\nR1,2,TEST\nC1,1,OUT\nC1,2,GND</textarea></label>';
  if(id==="impedance")return '<label>传输线模型<select id="lineType"><option value="microstrip">微带线</option><option value="stripline">居中带状线</option></select></label>'+
    '<div class="pair">'+numeric("dk","相对介电常数",4.2)+numeric("width","线宽 (mm)",0.2)+numeric("copper","铜厚 (mm)",0.035)+numeric("height",'<span id="heightLabel">到参考面距离 (mm)</span>',0.12)+'</div>'+
    numeric("mask","阻焊修正 (Ω)",3)+note("按解析公式估算单端阻抗。生产前请以板厂实际叠层复核。");
  if(id==="bom")return note("粘贴带表头的 CSV 或制表符表格。相同型号合并时，请用引号包住多个位号。")+
    '<label>物料清单<textarea rows="10" class="code" id="bomInput">位号,型号,封装,数量\n"R1,R2",10K,0603,2\nC1,100nF,0402,1</textarea></label>';
  return '<label>备选阻值 (Ω)，以逗号分隔<textarea rows="4" id="values">100, 200, 220, 330, 470, 510, 680, 1000</textarea></label>'+
    numeric("target","目标阻值 (Ω)",150)+numeric("tolerance","容差 (%)",1)+note("计算两只电阻串联或并联的候选值，允许重复使用同一阻值。");
}
function useCalc(k,reset=false){
  if(page==="calc")saveCalc();
  if(reset)delete calcData[k];
  calcId=k;go("calc");
  const [name,desc]=calculators[k];
  text("calcTitle",name);text("calcDesc",desc+"，在本机计算。");
  $$("[data-calc]").forEach(b=>b.classList.toggle("active",b.dataset.calc===k));
  $("calcForm").innerHTML='<div class="row"><h2>计算输入</h2><span class="fill"></span><button class="link" data-act="resetCalc">恢复示例</button></div>'+
    inputs(k)+'<div class="row"><button class="primary" data-act="compute">'+icon("check")+'开始'+(k==="pins"?"比对":k==="bom"?"核对":"计算")+'</button>'+badge("离线可用")+'</div>';
  $("calcResult").innerHTML=calcData[k]?.result||empty("wave","等待计算","已填入示例，可直接试跑或改成自己的数据。");
  for(const [id,v] of Object.entries(calcData[k]?.values||{}))$(id).value=v;
  if(k==="impedance"){
    $("lineType").onchange=()=>text("heightLabel",val("lineType")==="microstrip"?"到参考面距离 (mm)":"两参考面总间距 (mm)");
    $("lineType").onchange();
  }
}
function saveCalc(){
  const f=$$("#calcForm textarea,#calcForm select,#calcForm input");if(!f.length)return;
  calcData[calcId]={values:Object.fromEntries(f.map(node=>[node.id,node.value])),result:$("calcResult").innerHTML};
}
function pinMap(id){
  const pairs=Object.create(null);
  for(const [i,line] of val(id).split(/\r?\n/).entries()){
    if(!line.trim())continue;
    const tokens=line.split(/[,，\t]/).map(s=>s.trim());
    if(tokens.length!==3||!tokens.every(Boolean))throw Error("第 "+(i+1)+" 行需要填写位号、脚号和网名");
    const [ref,pin,net]=tokens;
    const part=pairs[ref]??=Object.create(null);
    if(Object.hasOwn(part,pin))throw Error(ref+"."+pin+" 重复");
    part[pin]=net;
  }
  return pairs;
}
function compute(){
  return task(calculators[calcId][0],"calcResult",async()=>{
    function num(id){
      const n=Number(val(id));if(!val(id)||!Number.isFinite(n))throw Error("请检查数值栏，不能留空");return n;
    }
    const k=calcId;
    const args=k==="pins"?{schematic:pinMap("leftPins"),pcb:pinMap("rightPins")}:
      k==="impedance"?{model:val("lineType"),dk:num("dk"),width:num("width"),copper:num("copper"),height:num("height"),mask:num("mask")}:
      k==="bom"?{csv:val("bomInput")}:
       {revision:"LOCAL",tools:["G04"],data:{G04:{values_ohm:val("values").split(/[,，\s]+/).map(Number),target_ohm:num("target"),tolerance_pct:num("tolerance")}}};
    const value=await request("review",{text:json({summary:calculators[k][0]+" · 基于本次输入",questions:[],tool:k==="G04"?"workbench":k,arguments:args})});
    if(k===calcId){$("calcResult").innerHTML=summarize(value);saveCalc()}
  });
}

const commands={
  sidebar:()=>{document.body.classList.toggle("collapsed");rememberLayout()},
  theme:()=>{theme(!document.documentElement.classList.contains("light"));rememberLayout()},
  help,search:searchPalette,close:()=>modal.close(),refresh,
  host:()=>copyText(app.host+"当前模块 "+val("module")+"\n"+val("brief")),
  prompt:async()=>copyText(await request("prompt",{module:val("module"),task:val("brief")})),
  format:()=>{const v=val("reply");JSON.parse(v);$("reply").value=indentJSON(v)},
  clearReply:async()=>{if(val("reply")&&await confirmBox("清空助手回复","<p>将清空当前回复草稿。</p>","清空")){$("reply").value="";$("reply").oninput()}},
  review:accept,sample:reviewSample,examples,
  designLed:()=>designExample("做一块 STM32F103C8T6 开发板，LED 每 500ms 闪烁，优化布线 3 轮"),
  designArt:()=>designExample("画一个埃及金字塔艺板"),designMotor:()=>designExample("电机驱动 1A"),
  designBuild,
  designSwap:()=>task("核对换型","designResult",async()=>{
    const r=await request("design_swap",{job:val("designJob"),text:val("designText")});
    $("designResult").innerHTML=entry(r.ref,r.old+" → "+r.new)+note(r.mode)+raw(r,"引脚和复核内容");
  }),
  designUndo:()=>task("撤回版本","designResult",async()=>{
    if(!lastDesign||lastDesign.job!==val("designJob"))throw Error("只能撤回本窗口刚完成的修改");
    lastDesign=await request("design_undo",{job:lastDesign.job,version:lastDesign.version});
    $("designResult").innerHTML=entry("已恢复",lastDesign.path);
  }),
  exchangeFromTask:()=>exchangeDraft(),exchangeDraft:()=>exchangeDraft(),exchangeCreate,exchangeRefresh,
  exchangeReload:()=>exchangeOpen(exchangeCurrent.id),exchangeCopy:()=>copyText(exchangeCurrent.instruction),
  exchangeReuse:()=>exchangeDraft(exchangeCurrent),
  espDraft:()=>exchangeDraft({module:"M01",task:"新建独立 ESP32-WROOM-32E 开发板，保留原有工程。USB-C 仅供电，3.3 V 稳压，外接 3.3 V 串口下载，EN、BOOT、用户灯、GPIO 双排针。约 65 × 40 mm，四层绿油白字，贴片加插件排针，原理图混合画法。请核对设计约束并在完成后回传关闭重开后的 ERC、DRC、飞线和未验证项。"}),
  send:sendModel,previewModel,boardPreview:previewBoard,boardRun:runBoard,
  pipeline,pick:async()=>{let r=await request("pick");if(r){$("script").value=r;invalidate("pipeline")}},
  expand,plus:()=>zoom(1.3),minus:()=>zoom(.77),fit,
  mcp:()=>setup("mcp"),eda:()=>setup("eda"),
  compute,resetCalc:async()=>{if(await confirmBox("恢复示例","<p>仅替换当前工具的输入并清空本次计算结果。</p>"))useCalc(calcId,true)},
  useSpec,command:()=>copyText(specData.command),
  copyRaw:button=>copyText(button.closest("details").querySelector("pre").textContent)
};
// Reflow whitespace only. Do not normalize duplicate keys or round numeric literals.
function indentJSON(s){
  let quoted=false,slash=false,level=0,out="";
  for(const c of s){
    if(quoted){
      out+=c;
      if(!slash&&c==='"')quoted=false;
      slash=!slash&&c==="\\";
    }else if(c==='"'){quoted=true;out+=c}
    else if("[{".includes(c))out+=c+"\n"+"  ".repeat(++level);
    else if("]}".includes(c))out+="\n"+"  ".repeat(--level)+c;
    else if(c===",")out+=",\n"+"  ".repeat(level);
    else if(c===":")out+=": ";
    else if(!/\s/.test(c))out+=c;
  }
  return out;
}
async function click(e){
  const b=e.target.closest("button");
  if(!b||b.disabled)return;
  const a=b.dataset;
  if(busy&&!(["close","fit","minus","plus","expand","theme","sidebar","help","copyRaw"].includes(a.act)||modal.contains(b)))return notify("正在操作中，请稍候");
  if(a.go){if(page==="calc")saveCalc();go(a.go)}
  if(a.act&&Object.hasOwn(commands,a.act))await commands[a.act](b);
  if(a.calc)useCalc(a.calc);
  if(a.history)showReport(recent[Number(a.history)]);
  if(a.exchangeId)await exchangeOpen(a.exchangeId);
  if(a.esp)await espExample(a.esp);
  if(a.chip)selectChip(a.chip);
  if(a.view){view=a.view;await loadArt()}
  if(a.tab)tab(a.tab);
    if(a.designProposal){go("exchange");designExample(a.designProposal);$("designText").focus()}
  if(a.chipProposal){
    selectChip(a.chipProposal);$("style").value=a.styleProposal;styleChanged();
    go("board");tab("ref");await previewBoard();
  }
  if(a.cat){category=a.cat;filterTools()}
  if(a.code)await showSpec(a.code);
}
function controls(){
  document.addEventListener("click",e=>click(e).catch(err=>notify(err.message,true)));
  document.addEventListener("keydown",e=>{
    if(e.key==="Escape"&&!modal.open&&document.querySelector(".studio.full"))expand();
    if(e.ctrlKey&&e.key.toLowerCase()==="k"&&!modal.open&&!busy){e.preventDefault();searchPalette()}
    if(e.ctrlKey&&e.key==="Enter"&&e.target===$("reply")&&!modal.open&&!busy)accept().catch(err=>notify(err.message,true));
  });
  $("provider").onchange=providerChanged;
  $("modelId").oninput=$("module").onchange=()=>invalidate("model");
  $("base").oninput=()=>{$("secret").value="";invalidate("model")};
  $("brief").oninput=$("modelBrief").oninput=e=>syncBrief(e.target.id);
  $("filter").oninput=filterTools;
  $("style").onchange=styleChanged;
  $("rules").oninput=()=>invalidate("board");
  for(const id of ["pcb","sch","script"])$(id).oninput=()=>invalidate("pipeline");
  $("calcForm").oninput=()=>{$("calcResult").innerHTML=empty("refresh","输入已变化","请重新计算以获取最新结果。");saveCalc()};
  $("reply").oninput=()=>{$("taskResult").innerHTML=empty("check","回复已更新","点击本地核对，或按 Ctrl + Enter。")};
  imageNode.addEventListener("wheel",e=>{e.preventDefault();zoom(e.deltaY>0?.84:1.2)},{passive:false});
  imageNode.ondblclick=()=>scale>1?fit():zoom(2);
  imageNode.onpointerdown=e=>{imageNode.setPointerCapture(e.pointerId);drag=[e.clientX-dx,e.clientY-dy]};
  imageNode.onpointermove=e=>{if(drag&&scale>1){dx=e.clientX-drag[0];dy=e.clientY-drag[1];offset()}};
  imageNode.onlostpointercapture=()=>drag=null;
}
async function start(){
  $$("[data-icon]").forEach(b=>b.insertAdjacentHTML("afterbegin",icon(b.dataset.icon)));
  $$("[data-i]").forEach(b=>b.innerHTML=icon(b.dataset.i));
  theme(false);drawBoard($("art"));
  window.chrome.webview.addEventListener("message",receive);
  app=await request("init");
  theme(app.appearance.light);
  document.body.classList.toggle("collapsed",app.appearance.collapsed);
  text("ver","v"+app.version+"  ·  本机运行");text("count",app.catalog.length);
  $("cards").innerHTML=Object.entries(calculators).map(([k,[title,desc,mark,color]])=>
    '<button data-calc="'+k+'">'+tile(mark,color)+'<span><strong>'+title+'</strong><small>'+desc+'</small></span>'+icon("arrow-up")+'</button>').join("");
  $("calcTabs").innerHTML=Object.entries(calculators).map(([k,[title]])=>'<button class="pill" data-calc="'+k+'">'+title+'</button>').join("");
  $("module").innerHTML=app.modules.map(v=>opt(v,v+" · "+(app.catalog.find(r=>r.code===v)?.name||""))).join("");
  $("module").value="M01";
  $("exchangeModule").innerHTML=$("module").innerHTML;
  $("exchangeModule").value="M01";
  $("provider").innerHTML=app.providers.map(p=>opt(p.id,p.name)).join("");$("provider").value="ollama";
  $("groups").innerHTML=["全部",...new Set(app.catalog.map(r=>r.category))].map(c=>'<button class="pill" data-cat="'+esc(c)+'">'+esc(c)+' '+app.catalog.filter(r=>c==="全部"||r.category===c).length+'</button>').join("");
  $("chips").innerHTML=app.chips.map(k=>'<button data-chip="'+esc(k)+'"><small>STM32F103</small><strong>'+esc(k)+'</strong></button>').join("");
  $("layouts").innerHTML=["board","native","mcu","power"].map((k,i)=>'<button data-view="'+k+'">'+["PCB","原生板图","主控","电源"][i]+'</button>').join("");
  $("style").innerHTML=opt("","仅检查，不改接线")+app.styles.map(v=>opt(v,v)).join("");
  $("taskResult").innerHTML=empty("spark","等待设计提案","复制接入说明给本地 AI 助手，或将提问发给聊天窗口。收到回复后，在左侧粘贴 JSON 即可核对。");
  $("boardResult").innerHTML=note("浏览参考图不会打开工程。执行前请先查看计划。");
  $("pipelineResult").innerHTML=empty("pcb","等待工程声明","按顺序核对前置条件、autoNC 和写入计划。");
  $("modelResult").innerHTML=empty("eye","尚未发送","选择服务与模型后，先预览将要发送的正文。");
  $("connectResult").innerHTML=empty("plug","尚未检测","请选择一项连接诊断。未连接时仍可使用本地工具。");
  providerChanged();selectChip(app.chips[0]);styleChanged();controls();
  go("home");record("桌面工作台已就绪");await refresh();
  if(app.incoming){go("task");$("reply").value=app.incoming;await accept()}
  document.body.dataset.ready="true";
}
window.addEventListener("unhandledrejection",e=>notify(e.reason?.message||"操作未完成",true));
start().catch(err=>{go("home");notify("工作台初始化失败，请重新打开。"+err.message,true)});
