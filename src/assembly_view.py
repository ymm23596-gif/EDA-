"""离线装配视图。页面只显示本次输入，不访问网络或 EDA 客户端。"""

import json


def render(snapshot, report, title):
    payload = json.dumps(
        {"title": title, "items": list(snapshot["rows"].values()), "report": report},
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).replace("<", "\\u003c")
    return TEMPLATE.replace("__DATA__", payload).encode("utf8")


TEMPLATE = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>EDA 智绘大师 · 装配核对</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f3f6f8;color:#142b39;font:14px/1.6 system-ui,"Microsoft YaHei",sans-serif}
main{max-width:1540px;margin:auto;padding:24px 3vw}h1,h2,p{margin:0}h1{font-size:26px;letter-spacing:1px}h2{font-size:16px}
header,nav,.bar{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
small,#title,footer{color:#516579}header{margin-bottom:20px}header small{letter-spacing:2px;font-weight:bold;color:#08786c}
#count{font-weight:600;color:#0a605b}nav{margin-bottom:16px}input,button,select{font:inherit;border:1px solid #ccdae2;border-radius:7px;background:white;padding:8px 12px;color:inherit}
button,select{cursor:pointer}input{flex:1;min-width:220px}button:hover,button[aria-pressed=true]{background:#0b6962;color:white}
.grid{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(345px,1fr);gap:18px}
section{background:white;border:1px solid #dce4ea;border-radius:13px;overflow:hidden}
.bar{padding:15px 18px}svg{display:block;width:100%;background-color:#102d3d;background-image:radial-gradient(#385160 1px,transparent 1px);background-size:19px 19px;min-height:300px;max-height:54vh}
g{cursor:pointer;outline:none}circle{stroke:#fff;stroke-width:1.6;fill:#21b39c}g.back circle{fill:#789dfa}g.active circle,g:focus circle{fill:#f4b752;stroke-width:3}
text{font:600 14px system-ui;fill:white;stroke:#102d3d;stroke-width:4;paint-order:stroke;pointer-events:none}
#detail{padding:16px 20px;min-height:115px;white-space:pre-line;overflow-wrap:anywhere}
#detail strong{display:block;color:#076f65;font-size:18px}.list{max-height:69vh;overflow:auto}
table{width:100%;border-collapse:collapse;text-align:left;font-size:13px}
th,td{padding:12px;border-bottom:1px solid #e5ebef;overflow-wrap:anywhere}
th{position:sticky;top:0;background:#eaf0f3}tbody tr{cursor:pointer}tbody tr:hover,.on{background:#d9f4ee}
.warn{color:#974807;font-weight:bold}footer,details{margin-top:16px;overflow-wrap:anywhere}details{background:white;padding:13px;border-radius:10px}
pre{white-space:pre-wrap;word-break:break-all;font-size:12px}.dot{color:#138b79}.blue{color:#456fd8}
@media(max-width:875px){.grid{grid-template-columns:1fr}main{padding:14px}svg{min-height:210px}.list{max-height:50vh}}
</style></head><body><main>
<header><div><small>EDA 智绘大师　 /　 装配核对</small><h1 id="title"></h1></div><div id="count"></div></header>
<nav><input type="search" id="find" aria-label="搜索" placeholder="搜索位号、型号、料号、封装或网络">
<select id="layer" aria-label="板面"><option value="">全部板面</option><option value="F">顶层</option><option value="B">底层</option></select>
<button id="pending" aria-pressed="false">仅看待复核</button><button id="reset">重置</button></nav>
<div class="grid"><section><div class="bar"><h2>器件中心位置</h2><span><b class="dot">● 顶层</b>　<b class="blue">● 底层</b>　<small>原始坐标 · mm</small></span></div>
<svg id="map" viewBox="0 0 700 430" aria-label="装配坐标示意"></svg><div id="detail"></div></section>
<section><div class="bar"><h2>按位号核对</h2><span id="shown"></span></div><div class="list"><table><thead><tr><th>位号</th><th>物料 / 封装</th><th>板面</th><th>状态</th></tr></thead><tbody id="rows"></tbody></table></div></section></div>
<details id="review"><summary id="summary"></summary><div id="changes"></div></details>
<details><summary>输入来源与文件 SHA-256</summary><pre id="proof"></pre></details>
<footer>本图仅按器件中心定位，不表示 PCB 外形及真实尺寸。底层未镜像，换面或坐标系变化需人工复核。<br><span id="scope"></span></footer>
</main><script id="payload" type="application/json">__DATA__</script>
<script>
"use strict";
const $=id=>document.getElementById(id);
const {title,items,report}=JSON.parse($('payload').textContent);
const changes=new Map(report.changes.map(d=>[d.ref,d]));
const side=r=>r.side==='F'?'顶层':r.side==='B'?'底层':'无坐标';
const check=r=>r.issues.length||changes.has(r.ref);
const desc=r=>[r.value,r.mpn,r.code,r.package,r.dnp?'DNP '+r.dnp:''].filter(Boolean).join(' · ');
const loc=r=>r.side?[side(r),'X '+r.x,'Y '+r.y,r.angle+'°'].join('　'):'无坐标';
const data=items.filter(r=>r.side), xs=data.map(r=>r.x), ys=data.map(r=>r.y);
const range=a=>a.length?[Math.min(...a),Math.max(...a)]:[0,0];
const [x0,x1]=range(xs),[y0,y1]=range(ys),scale=Math.min(540/(x1-x0||1),320/(y1-y0||1));
const element=(parent,tag,text)=>{const e=document.createElement(tag);e.textContent=text;parent.append(e);return e};
function shape(parent,tag,attrs){
 const e=document.createElementNS('http://www.w3.org/2000/svg',tag);
 for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);parent.append(e);return e
}
function button(e,fn){e.tabIndex=0;e.onclick=fn;e.onkeydown=event=>{if(['Enter',' '].includes(event.key)){event.preventDefault();fn()}}}
$('title').textContent=title;
$('count').textContent=report.count+' 个位号　 /　 '+report.status;
$('proof').textContent=JSON.stringify({source:report.source,current:report.hashes,baseline:report.baseline,tolerance:report.tolerance},null,2);
$('scope').textContent=report.scope;
$('summary').textContent='版本变化 '+report.changes.length+' 项　 /　 表间待核 '+report.pending.length+' 项（含旧版与已移除器件）';
for(const d of report.changes){
 element($('changes'),'h3',d.ref+' · '+d.priority+' · '+d.fields.join(' / '));
 for(const [label,r] of [['旧版',d.before],['本版',d.after]])if(r)element($('changes'),'p',label+'　'+desc(r)+'　'+loc(r)+'　'+JSON.stringify(r.pins||{}));
}
for(const p of report.pending)element($('changes'),'p',p.version+' · '+p.ref+' · '+p.issues.join(' / '));
$('review').open=!!(report.pending.length||report.changes.length);
let focused=null,issuesOnly=false;
function draw(){
 const term=$('find').value.trim().toLowerCase(),layer=$('layer').value;
 const subset=items.filter(r=>(!issuesOnly||check(r))&&(!layer||layer===r.side)&&
  [r.ref,desc(r),...Object.values(r.pins||{})].join(' ').toLowerCase().includes(term));
 $('map').replaceChildren();$('rows').replaceChildren();$('shown').textContent=subset.length+' / '+items.length;
 const links=[];
 function select(r,scroll){
  focused=r;
  for(const [item,tr,g] of links){
   tr.classList.toggle('on',r===item);
   if(g)g.classList.toggle('active',r===item);
   if(scroll&&r===item)tr.scrollIntoView({block:'nearest'});
  }
  const info=$('detail');info.replaceChildren();
  if(!r){info.textContent='没有匹配的器件。旧版已移除的器件见下方版本变化。';return}
  element(info,'strong',r.ref+'　'+desc(r));element(info,'p',loc(r));
  if(r.pins)element(info,'p',Object.entries(r.pins).map(([a,b])=>a+' → '+b).join('　'));
  const d=changes.get(r.ref);
  element(info,'p',[...r.issues,...(d?[d.priority+' · '+d.fields.join(' / ')]:[])].join('；')).className='warn';
 }
 for(const r of subset){
  const tr=element($('rows'),'tr','');
  for(const v of [r.ref,desc(r)||'未标明',side(r),check(r)?'复核':'已对应'])element(tr,'td',v);
  if(check(r))tr.lastChild.className='warn';
  button(tr,()=>select(r,false));
  let g=null;
  if(r.side){
   const x=350+(r.x-(x0+x1)/2)*scale,y=215+(r.y-(y0+y1)/2)*scale*(report.source==='BOM/CPL'?-1:1);
   g=shape($('map'),'g',{transform:'translate('+x+' '+y+')',class:r.side==='B'?'back':'',role:'button','aria-label':r.ref});
   shape(g,'circle',{r:subset.length>100?4:8});
   shape(g,'title',{}).textContent=r.ref+' · '+loc(r);
   if(subset.length<=45)shape(g,'text',{x:12,y:5}).textContent=r.ref;
   button(g,()=>select(r,true));
  }
  links.push([r,tr,g]);
 }
 select(subset.includes(focused)?focused:subset[0],false);
}
$('find').oninput=draw;$('layer').onchange=draw;
$('pending').onclick=()=>{issuesOnly=!issuesOnly;$('pending').setAttribute('aria-pressed',String(issuesOnly));draw()};
$('reset').onclick=()=>{$('find').value='';$('layer').value='';issuesOnly=false;$('pending').setAttribute('aria-pressed','false');focused=null;draw()};
draw();
</script></body></html>"""
