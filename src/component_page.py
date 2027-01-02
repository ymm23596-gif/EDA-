"""从运行时目录生成离线导航。链接以 docs/报告/<版本>/ 为基准。"""

import sys
from html import escape
from pathlib import Path
from urllib.parse import quote

from component_index import plan
from project_limits import METRICS
from workbench import catalog

GUIDE = {
    "M00": "检查组成编号、案例覆盖、会话与验证记录。可先查看测试计划，再执行隔离联查。",
    "M01": "确认编辑器会话归属，核对接口签名、中文读回与元件库候选。",
    "M02": "按包装倍数、备损和有效期核对备料。结束自动委托后恢复询问新增问题。",
    "M03": "核对手册版本、页数、阅读范围和要点出处，识别漏读及越界页码。",
    "M04": "逐颗核对去耦，重复引用同一位号不能抵作多颗电容。",
    "M05": "核对原理图指纹、ERC 告警类型和数量，再交接 PCB。",
    "M06": "比对前置规则与交接记录，单列可追踪的布局风险。",
    "M07": "先核对布局，再检查水平、垂直、45° 直线与相切圆弧，排查连续台阶。重铺后保存重开，复核走线、过孔、DRC 和飞线。",
    "M08": "核实 PCB 标识和布局指纹，防止过期记录进入收尾。",
    "M09": "逐条核对分级清单。L1 保留 21 项，L2 与 L3 各检查 51 项。",
    "M10": "核查检查记录、历史轮次和 ERC 错误数，再判断外壳设计条件。",
    "M11": "交付前复核实际审查等级、收尾状态和未处置问题。",
    "M12": "复盘时检查 100 项组成与案例映射，标记未被覆盖的项目。",
    "M13": "核查运行输入文件列表，阻止重复条目进入缓存。",
    "M14": "流水线执行时复查布局问题等级，沿用分阶段的检查要求。",
    "M15": "检查电源树同名输入电压、降压工况及峰值电流。",
    "M16": "严格区分实际回读的启动电平与布尔标记。",
    "M17": "诊断前检查板号、版本和测点，拒绝只填空格的记录。",
    "M18": "跨域清单格式异常时列入待确认，保留离线阅读方式。",
    "S1": "检查安规声明是否明确，拦截用文本代替判断结果的记录。",
    "S2": "联用接口识别结果，检查 EMC 风险范围。",
    "S3": "按位号核对 BGA 球距表。",
    "S4": "归一化 Type-C 和以太网协议名称，识别不同写法。",
    "S5": "将柔性电路板、刚挠结合板的常见写法归到相应检查范围。",
    "S6": "按原始数值精确比较专项预算边界。",
    "S7": "检查上电计划是否覆盖 ADC 供电网络。",
    "S8": "核对供应链清单与选型 BOM 的物料身份、用量。",
    "S9": "核对执行任务单的命令范围与重复项。",
    "S10": "深度复核绑定 ERC、DRC、检查清单和历史轮次。",
    "S11": "核对库内焊盘中心是否重合。",
    "S12": "检查替代方案功能名是否为空或仅大小写不同。",
    "S13": "拦截缺少实板证据的验证声明。",
    "S14": "检查多工况名称可读性与唯一性。",
    "CLI": "workbench.py 支持 --changes 与 --baseline。checkup.py 支持 --plan 和 --parts。",
    "MCP": "eda_workbench 的 changes 视图接收两版输入对象。eda_engineering 接收项目限值。",
    "HTML": "查看变化行、旧值、差额和未配对记录。打印全部后可恢复筛选。",
}
LEGACY_FIELDS = {
    "supply": "boards / stock / kits / packs",
    "trace": "pins / query / ends / links / required / accessible",
    "lab": "m25 / thresholds",
}


def link(path, label):
    return f'<a href="../../../{quote(path, safe="/")}" target="_blank" rel="noopener">{escape(label)}</a>'


def explain(code, c):
    if code in GUIDE:
        return escape(GUIDE[code])
    if code in METRICS:
        return "可选限值　" + " ".join(
            f"<code>{escape(k)}</code>" for k in METRICS[code].split()
        )
    group = c["groups"].get(code)
    parent = group or next(
        (g for g in c["groups"].values() if code in g["actions"]), None
    )
    key = parent["source"] if parent else code
    lines = [f"输入 <code>data.{escape(key)}</code>"]
    if group:
        lines.append("子项 " + " · ".join(escape(i) for i in group["actions"]))
    if key in LEGACY_FIELDS:
        lines.append("同组字段 " + LEGACY_FIELDS[key])
    for kind, title in [("parameters", "字段"), ("optional", "可选")]:
        if code in c[kind]:
            lines.append(title + " " + escape(c[kind][code]))
    for name, fields in c["nested"].get(code, {}).items():
        lines.append(escape(name + " → " + fields))
    return "<br>".join(lines)


def build(root):
    catalog_info = catalog()
    full = plan(root)
    cats = catalog_info["parts"]
    controls = []
    cards = []
    for category, codes in cats.items():
        controls.append(
            f'<button data-cat="{escape(category)}" aria-pressed="false">{escape(category)} <b>{len(codes)}</b></button>'
        )
        for row in full["parts"]:
            if row["category"] != category:
                continue
            code = row["code"]
            cases = row["cases"]
            nums = [n.split("-")[1] for n in cases]
            checks = " ".join(
                link(f"tests/{n}/run.py", num)
                for n, num in zip(cases, nums, strict=True)
            )
            links = link(row["source"], "源码")
            if code == "M00":
                links += " " + link("AGENTS.md", "主控原文")
            elif code.startswith(("M", "S")) and code != "MCP":
                links += " " + link("modules/" + code + ".md", "规范")
            if code.startswith(("G", "T")):
                links += " " + link("tests/case-110-century/input.json", "输入示例")
            cards.append(f"""<article id="{code}" data-kind="{escape(category)}" data-tests="{" ".join(nums)}">
<label><input type="checkbox" value="{code}"><strong>{code}</strong><small>{escape(category)}</small>
<span>{escape(row["name"])}</span></label>
<p>{explain(code, catalog_info)}</p>
<footer>{links}<details><summary>{len(cases)} 个案例</summary><div>{checks}</div></details></footer></article>""")
    template = (root / "src/component_page.html").read_text("utf8")
    return (
        template.replace("@buttons@", "".join(controls))
        .replace("@parts@", str(len(full["parts"])))
        .replace("@count@", str(full["case_count"]))
        .replace("@cards@", "\n".join(cards))
    )


if __name__ == "__main__":
    sys.stdout.buffer.write(build(Path(__file__).resolve().parents[1]).encode("utf8"))
