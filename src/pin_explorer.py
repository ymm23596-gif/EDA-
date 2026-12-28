"""用本次逐脚检查生成离线可查阅的 HTML。页面无外部依赖，不联网，不读写工程。"""

import json

from native_checks import name, require
from pin_inventory import audit_pin_inventory


def build_explorer(
    schematic,
    pcb,
    pages,
    snapshots,
    placements,
    *,
    title,
    no_pins=None,
    notes=None,
    single_reads=None,
):
    """pages 为专业版工程树的图页清单。notes 可给 (位号, 引脚号) 附加手册复核提示。"""
    require(
        isinstance(pages, list) and all(isinstance(p, dict) for p in pages),
        "图页清单格式错误",
    )
    labels = [name(p.get("name"), "图页名称") for p in pages]
    manifest = [name(p.get("uuid"), "图页 UUID") for p in pages]
    inventory = audit_pin_inventory(
        schematic,
        pcb,
        manifest,
        snapshots,
        placements,
        no_pins=no_pins,
        include_details=True,
        single_reads=single_reads,
    )
    rows = inventory.pop("details")
    inventory.pop("manifest")
    notes = {} if notes is None else notes
    require(
        isinstance(notes, dict) and notes.keys() <= {(r[1], r[2]) for r in rows},
        "附注未定位到实际引脚",
    )
    for r in rows:
        k = (r[1], r[2])
        r.append(name(notes[k], "附注") if k in notes else "")
    obj = {
        "title": name(title, "快照标题"),
        "pages": labels,
        "audit": inventory,
        "items": rows,
    }
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return HTML.replace(
        "@@DATA@@",
        raw.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026"),
    )


HTML = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>原理图引脚复核</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f3f6fa;color:#133349;font:15px/1.6 'Microsoft YaHei',system-ui,sans-serif}
header{background:#0c2a3b;color:white;padding:20px 0 22px;border-bottom:4px solid #10988d}
main,.limit{width:min(1500px,95vw);margin:auto}h1{font-size:clamp(22px,3vw,32px);margin:2px 0 4px;line-height:1.4}
header small{letter-spacing:.12em;color:#92e0d1}#summary{color:#c4d9e6}
p{margin:10px 0}#filter,nav,footer{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
#filter{padding:16px 0 10px}select,button,input{font:inherit;padding:7px 13px;color:inherit;background:white;border:1px solid #bfced9;border-radius:6px}
button{cursor:pointer}button:hover{border-color:#11726d}button[disabled]{cursor:default;opacity:.45}button[aria-pressed=true]{background:#0c6965;color:white;border-color:#0c6965}
input{flex:1 1 400px;min-width:0}select{max-width:100%}:focus-visible{outline:3px solid #ea9424;outline-offset:2px}
.panel{background:white;border:1px solid #cedbe2;border-radius:9px;overflow:hidden;margin-top:12px}
.summary{padding:10px 14px;color:#415d71}#list{overflow:auto;max-height:55vh;min-height:130px}
table{border-collapse:separate;border-spacing:0;width:100%;text-align:left;white-space:nowrap;font-size:14px}
thead th{position:sticky;top:0;background:#dfebf2;z-index:1;color:#234458}
th,td{border-bottom:1px solid #e2eaf0;padding:7px 12px}tbody tr:hover{background:#e2f7f5}td:nth-child(2){font-weight:bold;color:#185973}
td:nth-child(5),td:nth-child(6),td:nth-child(8){font:13px/1.65 Consolas,monospace}
.alert{color:#934316;background:#fff1df}.muted{color:#586d7b}td:last-child{white-space:normal;min-width:175px}
footer{padding:10px 15px;border-top:1px solid #d7e1e6;justify-content:flex-end}#progress{margin-right:auto}
aside{padding:8px 0 18px;color:#485d70;font-size:14px}summary{cursor:pointer;color:#14595c}
@media(max-width:650px){.limit,main{width:93vw}button,select{font-size:13px}#list{max-height:52vh}header{padding:14px 0}#summary{font-size:13px}}
</style></head>
<body><header><div class="limit"><small>EDA 智绘大师　/　原理图与 PCB 复核</small><h1 id="title"></h1><div id="summary"></div></div></header>
<main><div id="filter" role="search">
<input type="search" id="query" placeholder="搜索位号、位号.脚号、引脚名或网络名，支持多个关键词" aria-label="引脚搜索" autocomplete="off">
<select id="page" aria-label="选择图页"><option value="0">全部图页</option></select>
<button id="reset">重置</button></div><nav aria-label="检查项目" id="modes"></nav>
<section class="panel"><div class="summary" id="count" aria-live="polite"></div>
<div id="list" tabindex="0" aria-label="引脚明细，横向滚动查看全部列"><table><thead><tr>
<th>图页</th><th>位号</th><th>脚号</th><th>引脚名</th><th>原理图网络</th><th>PCB 网络</th><th>焊盘</th><th>画布 X / Y</th><th>复核说明</th>
</tr></thead><tbody id="body"></tbody></table></div>
<footer><span id="progress"></span><button id="prev">上一页</button><button id="next">下一页</button></footer></section>
<aside><p>本表仅供设计复核，不构成装配指令。NC 表示图中标有不连接。网络同名不能证明供电、时序和实物通断。画布坐标单位为 10 mil。</p>
<details><summary>数据范围与无引脚器件</summary><p id="extra"></p></details></aside>
<noscript>需在浏览器中启用 JavaScript 才能查询。此文件无需联网。</noscript></main>
<script type="application/json" id="data">@@DATA@@</script>
<script>
"use strict";
const $=id=>document.getElementById(id);
const {title,items,pages,audit}=JSON.parse($("data").textContent);
document.title=$("title").textContent=title;
const fmt=n=>n.toLocaleString("zh-CN");
$("summary").textContent=[audit.pages+" 张图页",fmt(audit.refs)+" 个位号",fmt(audit.pins)+" 个引脚",fmt(audit.pads)+" 个焊盘",fmt(audit.pending)+" 个比对差异"].join("　·　");
$("extra").textContent="数据来自本版工程树、图页引脚和 NC 标记、原理图及 PCB 网表、放置后的实体焊盘。手册附注仅限已列引脚。无引脚器件共 "+Object.keys(audit.no_pins).length+" 个。"+Object.entries(audit.no_pins).map(([k,v])=>k+"（"+v+"）").join("、");
if(audit.single_reads!==undefined)$("extra").textContent+="。单脚接口另行抽查 "+audit.single_reads+" 脚。若结果与器件引脚列表冲突，请结合图页标记及两端网表复核。";
pages.forEach((s,i)=>$("page").add(new Option((i+1)+" · "+s,String(i+1))));
const collator=new Intl.Collator("zh-CN",{numeric:true});
items.sort((a,b)=>a[0]-b[0]||collator.compare(a[1],b[1])||collator.compare(a[2],b[2]));
const filters={all:["全部",r=>true],diff:["网络与标记差异",r=>r[10].length>0],nc:["标为 NC",r=>r[4]],group:["同号多焊盘",r=>r[9]>1],note:["手册附注",r=>!!r[11]]};
const size=40;
const key=r=>[r[1],r[2],r[1]+"."+r[2],r[3],r[5],r[6],pages[r[0]-1],r[10].join(" "),r[11]].join(" ").toLowerCase();
const index=items.map(key);
let mode="all",matched=items,offset=0;
for(const [k,entry] of Object.entries(filters)){
 const btn=document.createElement("button");btn.dataset.mode=k;btn.id="mode-"+k;
 btn.textContent=entry[0]+"  "+fmt(items.filter(entry[1]).length);
 btn.onclick=()=>{mode=k;filter()};$("modes").append(btn);
}
function paint(){
 const count=matched.length,stop=Math.min(count,offset+size);
 $("count").textContent=count?"匹配 "+fmt(count)+" 个引脚，显示第 "+fmt(offset+1)+"–"+fmt(stop)+" 项":"未找到匹配的引脚，请清空关键词或切换图页。";
 $("body").replaceChildren();
 for(const r of matched.slice(offset,stop)){
  const tr=document.createElement("tr"),note=[...r[10],r[11]].filter(Boolean).join(" · ");
  const row=[r[0]+" · "+pages[r[0]-1],r[1],r[2],r[3]||"—",r[5]||"—",r[6]||"—",r[9],Number(r[7].toFixed(3))+" / "+Number(r[8].toFixed(3)),[r[4]?"标为 NC":"",note].filter(Boolean).join(" · ")||"网络一致"];
  row.forEach((v,i)=>{const td=document.createElement("td");td.textContent=v;if(i===8)td.className=note?"alert":"muted";tr.append(td)});
  $("body").append(tr);
 }
 $("prev").disabled=offset===0;$("next").disabled=stop>=count;
 $("progress").textContent=(count?offset/size+1:0)+" / "+Math.ceil(count/size);
 $("list").scrollTop=0;
}
function filter(){
 const terms=$("query").value.trim().toLowerCase().split(/\s+/).filter(Boolean),p=Number($("page").value);
 for(const b of $("modes").children)b.setAttribute("aria-pressed",String(mode===b.dataset.mode));
 matched=items.filter((r,i)=>(!p||p===r[0])&&filters[mode][1](r)&&terms.every(x=>/^[a-z_]+\d+\.[a-z0-9]+$/i.test(x)?(r[1]+"."+r[2]).toLowerCase()===x:index[i].includes(x)));
 offset=0;paint();
}
$("query").oninput=filter;$("page").onchange=filter;
$("prev").onclick=()=>{offset=Math.max(0,offset-size);paint()};
$("next").onclick=()=>{if(offset+size<matched.length)offset+=size;paint()};
$("reset").onclick=()=>{mode="all";$("query").value="";$("page").value="0";filter();$("query").focus()};
filter();
</script></body></html>
"""
