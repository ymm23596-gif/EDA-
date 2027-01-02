"""Offline, interactive logic model. No external assets or generated code execution."""

from html import escape
import json


def render(folder, spec, review):
    logic = json.loads((folder / "logic.json").read_text(encoding="utf8"))
    rows = "".join(
        f"<tr><td>{i}</td><td>{row['segments']}</td><td>{row['mm']:.4f}</td></tr>"
        for i, row in enumerate(review["routing"])
    )
    is_button = spec["logic"] == "button"
    title = "按住点亮" if is_button else f"每 {spec['ms']} ms 翻转"
    html = """<!doctype html><html lang="zh"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'">
<title>板前逻辑试跑</title><style>
body{max-width:760px;margin:5vh auto;background:#071e24;color:#e3f2f0;font:16px/1.7 system-ui;padding:20px}
section{border-radius:22px;padding:26px;background:#11343b;margin:18px 0}
span{color:#7ddcca;font-family:monospace}h1{font-size:34px;margin:.3em 0}
#led{display:inline-block;width:36px;height:36px;vertical-align:middle;border-radius:50%;background:#511d28;margin-right:18px}
#led.on{background:#ff635e;box-shadow:0 0 30px #ff533e}button{border:none;border-radius:12px;padding:15px;margin:12px 6px 0 0;background:#9ce6cf;color:#082628;font-weight:bold;touch-action:none}
table{width:100%;text-align:left;border-collapse:collapse}th,td{padding:7px;border-bottom:1px solid #336169}
</style><span>EDA 智绘大师　 /　 {{chip}}　 /　 LOGIC</span>
<h1>板前逻辑试跑</h1>主机行为模型 · 不运行芯片指令，不代表电路或固件已验证
<section><h2>{{title}}</h2><p>按键 {{button}}　→　{{led}}　→　D3</p>
<div id="led"></div><output id="state"></output><br>
<button id="press">按住按键</button><button id="pause">暂停</button><button id="reset">复位</button>
</section><section><h2>LED_A 布线候选</h2><table><tr><th>轮次</th><th>线段数</th><th>长度 / mm</th></tr>{{rows}}</table>
<p>第 0 轮为原布局。以专业版复核记录为准。采购前请复核实际库存、封装和最小订购量。</p></section>
<script>
const id=s=>document.getElementById(s), buttonMode={{buttonMode}}, period={{ms}};
let pressed=false, paused=false, elapsed=0, prev=performance.now();
const press=id("press");press.disabled=!buttonMode;
press.onpointerdown=e=>{press.setPointerCapture(e.pointerId);pressed=true};
press.onpointerup=press.onpointercancel=press.onlostpointercapture=window.onblur=()=>pressed=false;
press.onkeydown=e=>{if(e.code==="Space")pressed=true};press.onkeyup=()=>pressed=false;
id("pause").onclick=()=>{paused=!paused;id("pause").textContent=paused?"继续":"暂停"};
id("reset").onclick=()=>{elapsed=0;pressed=false};
function frame(t){
 if(!paused)elapsed+=t-prev;prev=t;
 const on=buttonMode?pressed:Math.floor(elapsed/period)%2;
 id("led").className=on?"on":"";
 id("state").textContent=(on?"亮 · 高电平":"灭 · 低电平")+"　"+Math.floor(elapsed)+" ms";
 requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
</script></html>"""
    for key, value in dict(
        chip=spec["chip"],
        ms=str(spec["ms"]),
        title=title,
        button=logic["button"],
        led=logic["led"],
        buttonMode=json.dumps(is_button),
    ).items():
        html = html.replace("{{" + key + "}}", escape(value))
    (folder / "try.html").write_text(html.replace("{{rows}}", rows), encoding="utf8")
