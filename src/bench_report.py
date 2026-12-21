"""独立工具离线视图。数据仅写入转义后的文本节点。"""

import re
from html import escape
from pathlib import Path


def describe(code, r):
    if code == "T01":
        return (
            "按每套用量归并，已排除不装件。"
            + ("总数含每套备件。" if "spares_per_kit" in r else ""),
            "料号 每套用量 板名与位号" + (" 其中备件" if "spares_per_kit" in r else ""),
            [
                [
                    k,
                    v,
                    " / ".join(
                        f"{name} × {item['copies']}　" + ", ".join(item["refs"])
                        for name, item in r["sources"][k].items()
                    ),
                    *([r["spares_per_kit"].get(k, 0)] if "spares_per_kit" in r else []),
                ]
                for k, v in r["per_kit"].items()
            ],
        )
    if code == "T02":
        bottlenecks = set(r["bottlenecks"])
        return (
            f"扣除预留库存后，最多可配 {r['max_kits']} 套。",
            "料号 配齐后剩余 限制项",
            [
                [k, v, "瓶颈" if k in bottlenecks else "—"]
                for k, v in r["remaining"].items()
            ],
        )
    if code == "T03":
        return (
            f"目标 {r['kits']} 套，补料数已按起订量和包装倍数取整。",
            "料号 需求 可用 缺口 建议补料 预计剩余",
            [
                [k, v["required"], v["available"], v["short"], v["order"], v["surplus"]]
                for k, v in r["plan"].items()
            ],
        )
    if code == "T04":
        return (
            "同网端点包含命中项，NC 表示网表明确标为未连接。",
            "网络 命中引脚 同网端点",
            [
                [k, ", ".join(p for p in pins if p in r["matches"]), ", ".join(pins)]
                for k, pins in r["members"].items()
            ]
            + [["NC", p, None] for p, v in r["matches"].items() if v is None],
        )
    if code == "T05":
        state = (
            f"经 {len(r['hops'])} 处跨接"
            if r["hops"]
            else "同一网络"
            if r["found"]
            else "声明范围内无路径"
        )
        return (
            " → ".join(r["ends"])
            + " · "
            + state
            + "。仅按所给跨接寻路，实际导通待测。"
            + (f"已排除 {r['ignored_links']} 条跨接。" if "ignored_links" in r else ""),
            "起始网络 跨接端点 到达网络",
            [[item["from"], " → ".join(item["via"]), item["to"]] for item in r["hops"]]
            or [[r["net_pair"][0], state, r["net_pair"][1]]],
        )
    if code == "T06":
        return (
            f"已声明可接触测点的网络占 {r['covered']} / {r['total']}。",
            "目标网络 可用测点 覆盖情况",
            [
                [
                    k,
                    ", ".join(v) or None,
                    "有测点"
                    if v
                    else "网表未列出"
                    if k in r["unknown_nets"]
                    else "未声明测点",
                ]
                for k, v in r["points"].items()
            ],
        )
    if code == "T07":
        robust = any("median" in v for v in r.values())
        return (
            "每块板取最后一轮。负裕量表示越界，少于两个读数时不算样本标准差。",
            "项目 有效 缺测 最小 最大 均值 标准差 最小裕量 对应板号"
            + (" 中位数 绝对偏差中位数" if robust else ""),
            [
                [
                    k,
                    v["count"],
                    v["missing"],
                    v["min"],
                    v["max"],
                    v["mean"],
                    v["sample_sd"],
                    v["min_margin"],
                    ", ".join(v["worst_units"]) or None,
                    *([v["median"], v["mad"]] if robust else []),
                ]
                for k, v in r.items()
            ],
        )
    if code == "T08":
        return (
            (
                "按首轮计算累计漂移。"
                if r.get("basis") == "initial"
                else "变化量按后一次减前一次计算。"
            )
            + "轮次不足的板号为 "
            + ("、".join(r["unpaired"]) or "无")
            + "。",
            "板号 项目 轮次 变化量 绝对限值 状态",
            [
                [
                    e["serial"],
                    e["test"],
                    " → ".join(map(str, e["attempts"])),
                    e["delta"],
                    e["limit"],
                    e["status"],
                ]
                for e in r["comparisons"]
            ],
        )
    if code == "T09":
        return (
            "按规格限值和缺测排队，保留已恢复项。漂移请另看 T08。",
            "板号 项目 最近读数 规格范围 漏测轮次 越界轮次 处理",
            [
                [
                    e["serial"],
                    e["test"],
                    e["last"],
                    " 至 ".join(map(str, e["limits"])),
                    ", ".join(map(str, e["missing"])) or None,
                    ", ".join(map(str, e["outside"])) or None,
                    e["reason"],
                ]
                for e in r["tasks"]
            ],
        )
    raise ValueError("未知工具")


def cell(v):
    if isinstance(v, float):
        return format(v, ".9g")
    return "—" if v is None else escape(str(v))


def tables(code, r):
    from workbench import LEGACY_NAMES, ORIGINAL

    if code in LEGACY_NAMES:
        yield describe(code, r)
    elif code in ORIGINAL:
        for child, v in r.items():
            caption, cols, rows = describe(child, v)
            yield child + " " + LEGACY_NAMES[child] + " · " + caption, cols, rows
    else:
        for op, item in r.items():
            yield op + " · " + item["title"], " ".join(item["columns"]), item["rows"]


def block(caption, columns, rows):
    header = "".join(f'<th scope="col">{escape(x)}</th>' for x in columns.split())
    body = "".join(
        "<tr>" + "".join("<td>" + cell(v) + "</td>" for v in row) + "</tr>"
        for row in rows
    )
    empty = "" if rows else "没有对应记录"
    return f"""<article><p>{escape(caption)}</p><div class="scroll"><table>
    <thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></div><small>{empty}</small></article>"""


def render(report, names):
    from workbench import CHILDREN, GROUPS, LEGACY_NAMES

    sections = []
    nav = []
    for code, r in report["results"].items():
        group = code.split(".")[0] if code.startswith("G") else "single"
        if code in LEGACY_NAMES:
            group = next(key for key, codes in CHILDREN.items() if code in codes)
        title = escape(names[code])
        nav.append(f'<a data-group="{group}" href="#{code}">{code}　{title}</a>')
        body = "".join(block(*spec) for spec in tables(code, r))
        sections.append(
            f'<section id="{code}" data-group="{group}"><h2><b>{code}</b>{title}</h2>{body}</section>'
        )
    template = Path(__file__).with_name("bench_report.html").read_text("utf8")
    options = "".join(
        f'<option value="{k}">{k} {escape(v)}</option>' for k, v in GROUPS.items()
    )
    parts = {
        "options": options,
        "title": escape(report["revision"]),
        "links": "".join(nav),
        "sections": "".join(sections),
        "digest": escape(report["input_sha256"]),
    }
    return re.sub(r"\{\{(\w+)\}\}", lambda m: parts[m[1]], template)
