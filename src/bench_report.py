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
        yield code, *describe(code, r)
    elif code in ORIGINAL:
        for child, v in r.items():
            caption, cols, rows = describe(child, v)
            yield child, child + " " + LEGACY_NAMES[child] + " · " + caption, cols, rows
    else:
        for op, item in r.items():
            yield (
                code.split(".")[0] + "." + op,
                op + " · " + item["title"],
                " ".join(item["columns"]),
                item["rows"],
            )


# 只检查事先约定的状态、数值列。位号、网名中的同名文字不触发规则。
def reason(key, row):
    # 这些表的末列由工具生成，不使用自由输入字段判定。
    if key in {
        "G19.levels",
        "G19.drive",
        "G20.budget",
        "G21.droop",
        "G22.gaps",
        "G23.budget",
        "G24.layout",
        "G24.conflicts",
        "G25.edge",
        "G25.pairs",
        "G26.matrix",
        "T17.match",
        "T18.drift",
        "T20.skew",
    }:
        return (
            None
            if row[-1] in {"有裕量", "未超出", "可分", "范围内且对齐", "未超限", "覆盖"}
            else row[-1]
        )
    if key == "T19.current" and row[-1] == "方向不定":
        return "方向不定"
    if key == "G24.gaps" and row[-1] == "整块不足":
        return "整块不足"
    if key == "G21.bank" and len(row) > 3 and row[-1] != "未超出":
        return row[-1]
    if key == "T03" and row[3] > 0:
        return "备料有缺口"
    if key == "T05" and row[1] == "声明范围内无路径":
        return "未找到跨接路径"
    if key == "T06" and row[-1] != "有测点":
        return row[-1]
    if key == "T07":
        if row[7] is not None and row[7] < 0:
            return "缺测且有越界值" if row[2] else "最小裕量为负"
        if row[2]:
            return "存在缺测"
    if key == "T08" and row[-1] != "范围内":
        return row[-1]
    if key == "T09":
        return row[-1]
    if key == "G06.stream" and row[2] < 0:
        return "链路低于持续数据率"
    if key == "G06.buffer" and (row[1] < 0 or (len(row) > 3 and row[-1] < 0)):
        return "缓冲容量不足"
    if key == "G11.yield" and row[-2] == 0:
        return "当前方向未排入单板"
    if key in {"G17.load", "G17.span"} and row[2] < 0:
        return "超出时间预算"
    if key == "G16.changes" and row[3].startswith("隔离"):
        return "隔离指定料盘"
    if key == "G14.free" and row[-1] == "指定禁用":
        return "候选地址已禁用"
    if key == "G18.pareto" and row[-1] == "优先":
        return "优先检查缺陷"
    flags = {
        "G04.best": "超限",
        "G07.encode": "超范围",
        "G08.residual": "超限",
        "G08.predict": "外推",
        "G10.edge": "越界",
        "G12.edge": "不足",
        "G13.pins": "不同",
    }
    if key in flags and row[-1] == flags[key]:
        return flags[key]
    return {
        "G12.conflicts": "孔间距不足",
        "G14.collision": "同址或使用禁用地址",
        "G16.extra": "需追加料盘",
        "G18.repeat": "同板重复事件",
    }.get(key)


def attention(report):
    items = []
    for code, r in report["results"].items():
        for key, _, headers, rows in tables(code, r):
            for i, row in enumerate(rows, 1):
                why = reason(key, row)
                if why:
                    items.append(
                        {
                            "source": key,
                            "row": i,
                            "reason": why,
                            "values": dict(zip(headers.split(), row, strict=True)),
                        }
                    )
    return {
        "revision": report["revision"],
        "input_sha256": report["input_sha256"],
        "count": len(items),
        "items": items,
    }


def block(key, caption, columns, rows, change=None, prior=None, edits=None):
    header = "".join(f'<th scope="col">{escape(x)}</th>' for x in columns.split())
    body = []
    edits = edits or {}
    labels = {"changed": "已变", "added": "新增", "ambiguous": "待配对"}
    for number, row in enumerate(rows, 1):
        item = edits.get((key, number), {})
        why = reason(key, row)
        mark = (
            f'<span class="why">{escape(why)}</span>' if why and why != row[-1] else ""
        )
        cells = []
        for i, (title, v) in enumerate(zip(columns.split(), row, strict=True)):
            badge = ""
            if i == 0 and item:
                badge = '<span class="rowtag">' + labels[item["status"]] + "</span>"
            info = item.get("cells", {}).get(title)
            hint = ""
            if info:
                hint = "上版 " + cell(info["before"]) if "before" in info else "新增列"
                if "delta" in info:
                    hint += f"　差 {info['delta']:+.6g}"
                hint = f'<span class="change">{hint}</span>'
            cells.append(
                "<td>"
                + badge
                + cell(v)
                + hint
                + (mark if i == len(row) - 1 else "")
                + "</td>"
            )
        body.append(
            ('<tr class="attention">' if why else "<tr>") + "".join(cells) + "</tr>"
        )
    body = "".join(body)
    empty = "" if rows else "没有对应记录"
    from workbench import STANDALONE

    standalone = ' data-single="true"' if key.split(".")[0] in STANDALONE else ""
    attr = badge = history = ""
    if change:
        status = change["status"]
        attr = f' data-change="{status}"'
        label = {"changed": "有变化", "same": "未变", "added": "新增"}[status]
        badge = f'<span class="badge">{label}</span>'
        if status == "changed":
            headings = "".join(
                f'<th scope="col">{escape(x)}</th>' for x in prior["columns"].split()
            )
            old = "".join(
                "<tr>" + "".join(f"<td>{cell(v)}</td>" for v in row) + "</tr>"
                for row in prior["rows"]
            )
            history = (
                f"<details><summary>查看上版全部 {len(prior['rows'])} 行 · 其中 {prior['review']} 行待复核</summary>"
                f'<div class="scroll"><table><thead><tr>{headings}</tr></thead><tbody>{old}</tbody></table></div></details>'
            )
    return f"""<article data-action="{escape(key)}"{standalone}{attr}><p>{badge}{escape(caption)}</p><div class="scroll"><table>
    <thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></div><small>{empty}</small>{history}</article>"""


def render(report, names, previous=None):
    from bench_compare import compare, index

    changes = {}
    edits = {}
    baseline = {}
    panel = toggle = ""
    if previous is not None:
        from bench_rows import changes as compare_rows

        delta = compare_rows(report, previous)
        counts_by_row = delta["counts"]
        att = delta["attention"]
        edits = {(x["action"], x["row"]): x for x in delta["items"] if "row" in x}
        removed = []
        for item in delta["items"]:
            if "row" in item:
                continue
            cause = {
                "missing": "本版缺行",
                "omitted": "本版未运行",
                "ambiguous": "标识重复",
            }[item["status"]]
            text = " / ".join(f"{k} {v}" for k, v in item["key"].items()) or "汇总行"
            reason_text = item.get("previous_attention") or "无上版复核标记"
            removed.append(
                "<li>"
                + escape(
                    f"{cause}　{item['action']}　{text}　上版第 {item['previous_row']} 行　{reason_text}"
                )
                + "</li>"
            )
        previous_only = (
            (
                "<details><summary>上版未配对记录 · "
                + str(len(removed))
                + " 行</summary><ul>"
                + "".join(removed)
                + "</ul></details>"
            )
            if removed
            else ""
        )
        diff = report.get("comparison") or compare(report, previous)
        changes = diff["actions"]
        baseline = index(previous)
        counts = diff["counts"]
        omitted = ", ".join(
            escape(k) for k, v in changes.items() if v["status"] == "omitted"
        )
        note = f"<p>本次未运行 {omitted}。这些检查仍需确认。</p>" if omitted else ""
        panel = (
            f'<div class="delta"><strong>对照版本　{escape(previous["revision"])}</strong>'
            f"<div>新增 {counts['added']}　 变化 {counts['changed']}　 未变 {counts['same']}　 本次未运行 {counts['omitted']}</div>"
            f"<p>本版新增 {counts_by_row['added']} 行　数值或字段变化 {counts_by_row['changed']} 行　未变 {counts_by_row['same']} 行</p>"
            f"<p>已配对的复核标记　新增 {att['new']}　持续 {att['persistent']}　消失 {att['cleared']}（仍需核实原因）</p>"
            f"<p>未配对的复核标记　本版 {att['unmatched_current']}　上版 {att['unmatched_previous']}　·　两版重名待辨 {counts_by_row['ambiguous']} 行</p>"
            f"{previous_only}"
            f"{note}<details><summary>上版输入指纹</summary>{escape(previous['input_sha256'])}</details></div>"
        )
        toggle = '<button id="rowsOnly" aria-pressed="false">只看变动行</button><button id="changed" aria-pressed="false">只看新增与变化</button>'

    from workbench import CHILDREN, GROUPS, LEGACY_NAMES

    sections = []
    nav = []
    for code, r in report["results"].items():
        group = code.split(".")[0] if code.startswith("G") else "single"
        if code in LEGACY_NAMES:
            group = next(key for key, codes in CHILDREN.items() if code in codes)
        title = escape(names[code])
        nav.append(f'<a data-group="{group}" href="#{code}">{code}　{title}</a>')
        body = "".join(
            block(*spec, changes.get(spec[0]), baseline.get(spec[0]), edits)
            for spec in tables(code, r)
        )
        sections.append(
            f'<section id="{code}" data-group="{group}"><h2><b>{code}</b>{title}</h2>{body}</section>'
        )
    template = Path(__file__).with_name("bench_report.html").read_text("utf8")
    options = "".join(
        f'<option value="{k}">{k} {escape(v)}</option>' for k, v in GROUPS.items()
    )
    parts = {
        "options": options,
        "panel": panel,
        "toggle": toggle,
        "title": escape(report["revision"]),
        "links": "".join(nav),
        "sections": "".join(sections),
        "digest": escape(report["input_sha256"]),
    }
    return re.sub(r"\{\{(\w+)\}\}", lambda m: parts[m[1]], template)
