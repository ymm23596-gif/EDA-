"""本地离线报告，仅渲染复核结果。无外部资源或活动脚本。"""

import json
from html import escape
from pathlib import Path

from engineering_diff import METRICS

CSS = """
*{box-sizing:border-box}
body{margin:0;background:#f2f5f6;color:#16303d;font:15px/1.7 system-ui,"Microsoft YaHei",sans-serif}
main{max-width:990px;padding:26px;margin:auto}
header{background:#102f3c;color:white;padding:28px;border-radius:16px;border-top:5px solid #00beab}
header small{color:#80e6da;letter-spacing:.08em}
h1{font-size:clamp(22px,4vw,32px);margin:12px 0;line-height:1.4}
h2{font-size:20px;margin:25px 0 12px}
h3{margin:0;font-size:17px}
a,summary{color:#08675f;cursor:pointer}
a{text-decoration:none}
a:focus-visible,summary:focus-visible{outline:3px solid #2972c9}
article,nav,aside{background:white;border:1px solid #dce5e8;border-radius:12px;padding:18px;margin-top:12px;overflow-wrap:anywhere}
nav{display:flex;gap:12px;flex-wrap:wrap}
article:target{border-color:#039a8e}
article.bad,aside{border-left:5px solid #cc522b}
section{display:flex;gap:12px;justify-content:space-between;flex-wrap:wrap}
.tag{padding:1px 9px;border-radius:6px;font-weight:600;font-size:14px}
.good{color:#006254;background:#ddf6ee}
.warn{color:#96300e;background:#fff0e8}
code,pre{font:13px/1.65 Consolas,monospace;overflow-wrap:anywhere;white-space:pre-wrap}
pre{padding:15px;background:#f1f5f6;border-radius:8px}
details{margin-top:12px}
footer{padding:20px 0;overflow-wrap:anywhere}
label{display:block;padding:14px 0 0}
main:has(input:checked) article.pass{display:none}
@media(max-width:600px){main{padding:12px}article,header{padding:16px}}
@media print{body{background:white}main{padding:0}article{break-inside:avoid}header,header small{background:white;color:#102f3c}nav,label{display:none}main:has(input:checked) article.pass{display:block}}
"""

LABELS = {
    "logic_checked": "逻辑检查线数",
    "changed_count": "差异端点数",
    "traceable_pct": "记录完整率 %",
    "affected_count": "受影响板数",
    "min_margin_v": "最低供电裕量 V",
    "total_loss_mw": "线束总损耗 mW",
    "dropout_margin_v": "压差裕量 V",
    "thermal_margin_c": "结温余量 ℃",
    "power_margin_mw": "功耗余量 mW",
    "margin_us": "时间余量 µs",
    "min_margin_ns": "最小时间余量 ns",
    "equivalent_ohm": "等效端接 Ω",
    "actual_hz": "输出频率 Hz",
    "actual_duty_pct": "占空比 %",
    "min_margin_mm": "最小余量 mm",
    "max_residual_mm": "最大残差 mm",
    "min_pitch_mm": "最小针距 mm",
    "pitch_margin_mm": "针距余量 mm",
    "tested_pct": "已测 %",
    "first_pass_pct": "一次通过率 %",
    "final_pass_pct": "最终通过率 %",
    "executed_pct": "执行率 %",
    "covered_pct": "满足率 %",
    "rise_margin_ns": "上升余量 ns",
    "sink_margin_ma": "灌电流余量 mA",
    "evaluated_margin_pct": "当前配置余量 %",
    "margin_ns": "建立余量 ns",
    "residual_lsb": "残余 LSB",
    "margin_v": "电压余量 V",
    "runtime_h": "续航 h",
    "peak_input_mw": "峰值 mW",
}


def title(code):
    path = Path(__file__).resolve().parents[1] / "modules" / (code + ".md")
    return escape(path.read_text("utf8").splitlines()[0].strip("# 【】"))


def state(value):
    return "未执行" if value is None else "符合" if value else "异常"


def render(report):
    results = report["results"]
    comparison = report.get("comparison", {})
    baseline = comparison.get("checks", {})
    codes = sorted(
        set(results) | set(baseline),
        key=lambda k: (results.get(k, {}).get("ok", False), k),
    )
    revision = escape(report["revision"])
    if comparison:
        revision = escape(comparison["revision"]) + " → " + revision
    status = "所选条件满足" if report["ok"] else "需要复核"
    n = sum(row["ok"] for row in results.values())
    parts = [
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
        """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">""",
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        f'<title>工程复核 · {revision}</title><style>{CSS}</style></head><body><main id="top">',
        f"<header><small>EDA 智绘大师　/　工程复核</small><h1>{revision}</h1>",
        f"<section><strong>{status}</strong><span>本版执行 {len(results)} 项　符合 {n} 项　异常 {len(results) - n} 项</span></section></header>",
        f"<p>{escape(report['evidence'])}</p>",
    ]
    if comparison:
        parts.append(
            "<p>两版均按当前规则重算。指标改变可能来自输入或限值变化，请核对变更字段。</p>"
        )
    for text in comparison.get("omissions", []):
        parts.append("<aside>" + escape(text) + "</aside>")
    parts.append("<nav>" + "".join(f'<a href="#{c}">{c}</a>' for c in codes) + "</nav>")
    if not report["ok"]:
        parts.append('<label><input type="checkbox"> 只看异常和遗漏</label>')
    for code in codes:
        row = results.get(code)
        value = row["ok"] if row else None
        old = baseline.get(code, {})
        flag = state(value)
        if comparison:
            flag = state(old.get("before")) + " → " + flag
        parts.append(
            f'<article id="{code}" class="{"pass" if value else "bad"}"><section><h3>{title(code)}</h3><span class="tag {"good" if value else "warn"}">{flag}</span></section>'
        )
        if not row:
            parts.append("本轮未执行，无法判断是否已解决。</article>")
            continue
        if old.get("fields"):
            parts.append(
                "<div>变化字段　" + escape("、".join(old["fields"])) + "</div>"
            )
        if old.get("before_issues"):
            parts.append("<details><summary>对照版异常记录</summary><ul>")
            parts.extend(
                "<li>" + escape(issue) + "</li>" for issue in old["before_issues"]
            )
            parts.append("</ul></details>")
        if row.get("limits"):
            parts.append("<h3>项目限值</h3>")
            for name,limit in row["limits"].items():
                bound=" 至 ".join(str(limit.get(k,"不限")) for k in ("min","max"))
                value=limit["value"] if limit["value"] is not None else "无数据"
                margin=limit["margin"] if limit["margin"] is not None else "待复核"
                parts.append("<p>"+escape(f"{name}　{value}　允许范围 {bound}　余量 {margin}")+"</p>")
        for issue in row["issues"]:
            parts.append('<div class="warn">' + escape(issue) + "</div>")
        for key in METRICS.get(code, ()):
            v = row["values"].get(key)
            diff = old.get("metrics", {}).get(key)
            if v is not None:
                nums = f"{v:.7g}" if not diff else f"{diff['before']:.7g} → {v:.7g}"
                parts.append(f"<div>{LABELS[key]}　<code>{nums}</code></div>")
        detail = escape(json.dumps(row["values"], ensure_ascii=False, indent=2))
        parts.append(
            f"<details><summary>查看本版计算明细</summary><pre>{detail}</pre></details></article>"
        )
    parts.append('<footer><a href="#top">回到顶部</a>')
    if comparison:
        parts.append(
            "<p>对照输入摘要　<code>" + comparison["input_sha256"] + "</code></p>"
        )
    parts.append(
        "<p>本版输入摘要　<code>"
        + report["input_sha256"]
        + "</code></p></footer></main></body></html>"
    )
    return "".join(parts)
