"""从实际组成、案例和模型配置刷新公开索引。默认只核对，绝不提交、推送或运行测试。"""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

import component_index
import component_page
import model_page

ROOT = Path(__file__).resolve().parents[1]
NAV = "docs/报告/Taishan4M/全体系导航.html"
START, END = "<!-- inventory:start -->", "<!-- inventory:end -->"
GROUPS = {
    1: "基础流程与专项检查",
    31: "客户端、交付与工程复核",
    51: "协作、模型与任务控制",
    65: "工程约束与计算",
    92: "工作台与联查",
    122: "大型工程、图纸与铜箔",
    161: "桌面、文件协作与 ESP32",
}


def inventory(root):
    data = component_index.plan(root)
    actual = {p.name for p in (root / "tests").glob("case-*") if p.is_dir()}
    missing = actual.symmetric_difference(data["cases"])
    if missing:
        raise ValueError(f"索引与案例目录不一致 {sorted(missing)}")
    for name in data["cases"]:
        folder = root / "tests" / name
        for item in ("输入说明.md", "预期结果.md", "run.py", "实际输出/结果.json"):
            file = folder / item
            if not file.is_file() or not file.stat().st_size:
                raise ValueError(f"案例缺少材料 {name}/{item}")
        output = json.loads(file.read_text("utf8"))
        if not isinstance(output, dict) or not output:
            raise ValueError(f"案例输出格式错误 {name}")
    return data


def summary(data):
    cats = Counter(part["category"] for part in data["parts"])
    names = ("主控", "流程模块", "专项包", "工具组", "独立工具", "共享入口")
    if set(cats) != set(names):
        raise ValueError("组成分类已更新，请同步说明")
    parts = " · ".join(f"{cats[k]} 个{k}" for k in names)
    return f"**{len(data['parts'])} 项组成 · {data['case_count']} 个软件测试案例**\n\n{parts}"


def update_block(content, counts):
    if content.count(START) != 1 or content.count(END) != 1:
        raise ValueError("缺少唯一的 inventory 区块")
    before, tail = content.split(START)
    _, after = tail.split(END)
    return f"{before}{START}\n{counts}\n{END}{after}"


def case_index(root, data, counts):
    # 沿用原有的中文案例标题，未提供标题的早期脚本另取短名称。
    titles = re.findall(
        r"\[案例 \d+ · ([^\]]+)\]\(\.\./tests/(case-[^/]+)/run.py\)",
        (root / "docs/版本沿革.md").read_text("utf8"),
    )
    by_name = {name: title for title, name in titles}
    short = {
        10: "模拟板外壳与开孔",
        36: "主控与模块调度",
        37: "发布与元件手册",
        38: "状态和交接保护",
        39: "离线器件目录",
        40: "装配定位与改版对照",
        52: "原理图画法与 NC",
        53: "模型接口与平台隔离",
        54: "助手接入与工具调用",
        55: "多模型同题比较",
        56: "模型工作台与 MCP",
        57: "执行中切换委托",
        58: "完工校验和仿真选择",
        59: "ECO 影响范围",
        60: "复核记录与异常恢复",
        61: "多工况与故障演练",
        62: "跨模块规则一致性",
        63: "主控与提示词核对",
        64: "测试点与导出核验",
        79: "跨模块工程复核",
        80: "工程改版差异",
        92: "多板合单与备料",
        93: "引脚反查与测点覆盖",
        94: "批次读数统计与漂移",
        95: "工作台与离线报告",
        96: "信号计算",
        97: "空间与安装尺寸",
        98: "工厂与物料",
        99: "独立工具换算",
        100: "工作台目录与示例",
        101: "工作台基础工具增强",
        102: "信号误差与整帧峰值",
        103: "空间边距与针序",
        104: "备料工时与缺陷优先级",
        105: "标识、网格与报文",
        106: "工作台组合复核",
        107: "电平、压降、储能与按键",
        108: "突发、分区、干涉与选排",
        109: "阻值、时钟、分流与时差",
        110: "全体系清单与工作台示例",
        111: "电气裕量与偏差",
        112: "规划约束与精确选排",
        113: "换算误差与时延",
        114: "工作台版本对照",
    }
    lines = [
        "# 功能与测试案例索引",
        "",
        counts,
        "",
        "[首页](../README.md) · [验收表](验收表.md) · [工程命令](工程命令参考.md) · [离线联查导航](报告/Taishan4M/全体系导航.html)",
        "",
        "点击功能行中的案例号可跳到对应材料，再点下表的编号打开脚本。每个案例只计一次，可以同时验证多个功能。"
        "留存输出用于对照，安装情况、GUI 实操与实物结果需另行验证。",
        "",
        "在仓库根目录运行以下示例。第一条仅列计划，第二条在隔离目录运行所选检查。",
        "",
        "~~~powershell",
        "python -B -X utf8 src/checkup.py --plan --parts M07 M09",
        "python -B -X utf8 src/checkup.py --isolated --jobs 2 --parts M07 M09",
        "~~~",
        "",
        "## 按功能查案例",
        "",
        "| 编号 | 类别 | 名称与程序 | 直接及关联案例 |",
        "| --- | --- | --- | --- |",
    ]
    for p in sorted(data["parts"], key=lambda p: p["code"] != "M00"):
        code, label = p["code"], p["name"].replace("|", "／")
        spec = f"modules/{code}.md"
        if code == "M00":
            spec = "AGENTS.md"
        key = f"[{code}](../{spec})" if (root / spec).is_file() else code
        ids = "、".join(
            f"[{n}](#case-{n})" for n in (s.split("-")[1] for s in p["cases"])
        )
        lines.append(
            f"| {key} | {p['category']} | [{label}](../{p['source']}) | {ids} |"
        )
    for name in data["cases"]:
        _, num, slug = name.split("-", 2)
        if int(num) in GROUPS:
            lines.extend(
                [
                    "",
                    "## " + GROUPS[int(num)],
                    "",
                    "| 案例 | 输入与说明 | 判据 | 留存结果 |",
                    "| --- | --- | --- | --- |",
                ]
            )
        d = "../tests/" + name
        first = (
            (root / "tests" / name / "输入说明.md")
            .read_text("utf8")
            .strip()
            .splitlines()[0]
        )
        label = re.sub(r"^#+\s*(?:案例\s*\d+\s*[·：-]?\s*)?", "", first)
        if (
            not first.startswith("#")
            or not label
            or label in {"输入说明", "输入"}
            or any(c in label for c in "[]|")
        ):
            label = by_name.get(name, slug)
        label = short.get(int(num), label)
        lines.append(
            f'| <a name="case-{num}"></a>[{num}]({d}/run.py) | [{label}]({d}/输入说明.md) | [预期]({d}/预期结果.md) | [输出]({d}/实际输出/结果.json) |'
        )
    return "\n".join(lines) + "\n"


def generated(root):
    data = inventory(root)
    counts = summary(data)
    pages = {
        name: update_block((root / name).read_text("utf8"), counts)
        for name in ("README.md", "docs/验收表.md", "docs/宣传片/README.md")
    }
    pages["docs/案例索引.md"] = case_index(root, data, counts)
    pages[NAV] = component_page.build(root)
    pages["docs/模型接入助手.html"] = model_page.build()
    return pages


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write", action="store_true", help="仅刷新索引、离线页面及标记内的统计"
    )
    args = parser.parse_args()
    pages = generated(ROOT)
    dirty = []
    for name, text in pages.items():
        path = ROOT / name
        if path.is_file() and path.read_text("utf8") == text:
            continue
        dirty.append(name)
        if args.write:
            if (
                path.resolve() != path
                or path.is_symlink()
                or (path.exists() and path.stat().st_nlink > 1)
            ):
                raise ValueError(f"请先核对链接文件 {name}")
            path.write_text(text, encoding="utf8", newline="\n")
    if dirty:
        print("已刷新" if args.write else "待刷新", *dirty, sep="\n")
        if not args.write:
            return 1
    else:
        print("说明统计、案例索引、离线导航和模型接入页一致")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
