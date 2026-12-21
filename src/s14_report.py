"""S14 独立离线报告。表格和展开面板仅使用 HTML 与 CSS。"""

from html import escape

from m02 import ROOT
from m10 import digest


def e(value):
    return escape(str(value), quote=True)


def f(x):
    return f"{x:.7g}" if x else "0"


def anchor(values, limits):
    cells = []
    for key, (lo, hi) in values.items():
        a, b = limits[key]
        start = min(a, lo)
        length = max(b, hi) - start

        def pos(v, start=start, length=length):
            return 100 * (v - start) / length if length else 50

        left = pos(lo)
        band = pos(a)
        cells.append(f"""<div class="chart"><strong>{e(key)}</strong>　{f(lo)} – {f(hi)} V
         <div class="rail"><i style="left:{band:.4f}%;width:{pos(b) - band:.4f}%"></i>
         <b style="left:clamp(0px,{left:.4f}%,calc(100% - 3px));width:max(3px,{pos(hi) - left:.4f}%)"></b></div>
         <small>验收范围 {f(a)} – {f(b)} V</small></div>""")
    return "".join(cells)


def panel(row, limits):
    name = e(row["name"])
    fault = row["kind"] == "fault"
    msgs = row["issues"]
    label = "故障演练" if fault else "正常工况"
    tone = "alert" if msgs else "ok"
    change = row["change"]
    desc = [f"{e(k)} = {f(v)} V" for k, v in change.get("fixed_v", {}).items()]
    desc.extend(f"{e(k)} = {f(v)} Ω" for k, v in change.get("ohm", {}).items())
    desc.extend(e(k) + " 开路" for k in change.get("open", []))
    more = " · ".join(desc) or "采用基准参数"
    rows = []
    for net, info in row.get("critical_voltage", {}).items():
        corner = (
            "、".join(
                f"{e(ref)} {'上限' if step > 0 else '下限'}"
                for ref, step in info["corner"].items()
            )
            or "标称阻值"
        )
        rows.append(
            f"<tr><td>{e(net)}</td><td>{f(info['v'])} V</td><td>{f(row['margin_mv'][net])} mV</td><td>{corner}</td></tr>"
        )
    for ref, peak in row.get("peak_mw", {}).items():
        rows.append(
            f"<tr><td>{e(ref)}</td><td>{f(peak)} mW</td><td>{f(row['margin_mw'][ref])} mW</td><td>采样峰值</td></tr>"
        )
    table = (
        (
            "<table><tr><th>对象</th><th>临界结果</th><th>余量</th><th>依据</th></tr>"
            + "".join(rows)
            + "</table>"
        )
        if rows
        else ""
    )
    cross = row.get("spice")
    proof = (
        f" · {e(cross['tool'])} 最大偏差 {f(cross['max_error_v'])} V" if cross else ""
    )
    return f"""<article class="{tone}"><div class="top"><span>{label}</span><small>{row["cases"]} 组计算{proof}</small></div>
    <h3>{name}</h3>{anchor(row.get("range_v", {}), limits)}
    <p>{e(" · ".join(msgs) or "所列阈值内")}</p>
    <details><summary>查看工况和余量</summary><div>{more}{table}</div></details></article>"""


def render(data):
    if data.get("analysis") != "s14":
        raise ValueError("报告需要 S14 工况结果")
    normal = [r for r in data["scenarios"] if r["kind"] == "normal"]
    faults = [r for r in data["scenarios"] if r["kind"] == "fault"]
    v, name, net = min(
        (val, r["name"], k) for r in normal for k, val in r["margin_mv"].items()
    )
    power, pname, ref = min(
        (val, r["name"], k) for r in normal for k, val in r["margin_mw"].items()
    )
    limits = data["limits_v"]
    sections = ""
    for title, group in (("正常工况", normal), ("故障演练", faults)):
        if group:
            sections += (
                f'<h2>{title} <small> / {len(group):02}</small></h2><div class="grid">'
                + "".join(panel(r, limits) for r in group)
                + "</div>"
            )
    source = "合成案例" if data["data_kind"] == "fixture" else "工程模型"
    summary = [f"{e(k)} {f(v)} V" for k, v in data["fixed_v"].items()]
    for key, spec in data["resistors"].items():
        nets = " ↔ ".join(map(e, data["connections"][key].values()))
        summary.append(
            f"{e(key)} {f(spec['ohm'])} Ω ±{f(100 * spec.get('tol', 0))}% · {nets} · 上限 {f(spec['max_mw'])} mW"
        )
    notes = list(data["incomplete"])
    if normal[0]["external_open"]:
        notes.append(
            "按开路处理的负载 "
            + str(normal[0]["external_open"])
            + "。依据为 "
            + str(normal[0]["basis"])
        )
    warnings = "".join("<p class='note'>" + e(x) + "</p>" for x in notes)
    return (
        STYLE
        + f"""
    <main><header><div class="top"><b>EDA 智绘大师　/　S14</b><span>{source}</span></div>
    <h1>直流工况与故障复核</h1><p>{e(data["status"])}　·　{data["cases"]} 组解析计算　·　{data["spice_runs"]} 个 SPICE 工作点</p>
    <div class="metrics"><div>正常工况最小电压余量<strong>{f(v)} mV</strong>{e(name)} / {e(net)}</div>
    <div>正常工况最小功耗余量<strong>{f(power)} mW</strong>{e(pname)} / {e(ref)}</div></div></header>
    {warnings}<p class="caption">浅色带为允许范围，深色条为采样范围，各图按本工况缩放。负余量表示越限。故障演练单独评估。</p>
    {sections}
    <h2>模型与证据</h2><footer>{"<br>".join(summary)}<hr>{e(data["evidence"])}。仅覆盖指定线性电阻和理想电压源，容差取标称及角点组合。功耗按采样值统计。报告不代表实板测试或生产放行。<p>原理图指纹 {e(data["fingerprint"])}<br>工况指纹 {e(data["plan_id"])}</p></footer></main></html>"""
    )


def export(data):
    html = render(data)
    folder = ROOT / ".eda-master/local/s14"
    if not folder.resolve().is_relative_to(ROOT):
        raise ValueError("报告目录越界")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (digest(data) + ".html")
    if path.is_symlink():
        raise ValueError("报告路径异常")
    path.write_text(html, encoding="utf8", newline="\n")
    return path.relative_to(ROOT).as_posix()


STYLE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'"><title>S14 · 直流工况与故障复核</title>
<style>
*{box-sizing:border-box}body{margin:0;font:15px/1.6 'Microsoft YaHei',sans-serif;background:#eff3f3;color:#17333e;font-variant-numeric:tabular-nums}
main{max-width:1080px;margin:auto;padding:4% 3%;overflow-wrap:anywhere}header{background:#102f38;color:#fff;border-radius:20px;padding:4% 5%}
.top{display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px}.top span{color:var(--accent,#89e8cc);font-weight:bold}h1{font-size:clamp(25px,4vw,39px);margin:24px 0 0}
.metrics,.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:16px}.metrics{border-top:1px solid #467177;padding-top:18px;color:#c7dfe3}
.metrics strong{display:block;font-size:30px;color:#a1efcb}h2{margin:32px 0 12px;font-size:21px}h3{margin:10px 0;font-size:20px}
article,footer,.note{background:white;border:1px solid #d7e4e5;padding:22px;border-radius:14px;break-inside:avoid}
.alert,.note{--accent:#b14520}.ok{--accent:#006c60}article p,.note{color:var(--accent);font-weight:bold}
small,.caption{color:#526b74;font-weight:400}summary{cursor:pointer;color:#255569}details{border-top:1px solid #ebeeee;padding-top:12px}details div{padding-top:12px}
.rail{height:12px;margin:10px 0 4px;width:100%;position:relative;background:#f4f4f4;overflow:hidden}.rail i,.rail b{position:absolute;height:100%;background:#cce6e3}.rail b{background:var(--accent);height:6px;top:3px}
table{font-size:13px;width:100%;border-collapse:collapse;margin-top:10px}th,td{text-align:left;padding:6px 4px;border-top:1px solid #dce8ea}hr{border:0;border-top:1px solid #d7e4e5}
@media print{body{background:white}header,.rail{print-color-adjust:exact}details>div{display:block}summary{display:none}}
</style>"""
