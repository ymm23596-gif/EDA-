"""M18 只读事实层。只处理本次 BOM、网表和图纸定位摘录，不访问编辑器。"""

import csv
import io
import math
import re
from collections import defaultdict


def bom_rows(data):
    text = data.decode("utf16" if data.startswith(b"\xff\xfe") else "utf-8-sig")
    rows = csv.reader(io.StringIO(text), delimiter="\t" if "\t" in text.splitlines()[0] else ",")
    header = [s.strip().lower() for s in next(rows)]

    def field(row, names):
        return next(
            (row[header.index(n)] for n in names if n in header and row[header.index(n)].strip()), ""
        )

    for row in rows:
        if not row:
            continue
        if len(row) != len(header):
            raise ValueError("BOM 列数不一致")
        label = field(row, ["位号", "designator", "reference", "ref", "references"])
        refs = list(filter(None, re.split(r"[,，、;；\s]+", label)))
        if not refs:
            raise ValueError("BOM 缺少位号")
        yield dict(
            refs=refs,
            label=label,
            qty=field(row, ["数量", "quantity", "qty"]),
            model=field(
                row,
                [
                    "型号",
                    "制造商型号",
                    "manufacturer part",
                    "manufacturer part number",
                    "mpn",
                    "model",
                    "value",
                    "值",
                    "名称",
                    "name",
                    "comment",
                ],
            ),
            package=field(row, ["封装", "footprint", "package"]),
        )


def net_map(raw):
    """Protel2 的圆括号块为网络，方括号块为器件。也接受规范化 pin_nets。"""
    pins = defaultdict(dict)

    def put(ref, pin, net):
        if not all(isinstance(x, str) and x.strip() for x in (ref, pin, net)):
            raise ValueError("网表端点不完整")
        if pins[ref].setdefault(pin, net) != net:
            raise ValueError(f"{ref}.{pin} 对应多个网络")

    if isinstance(raw, dict):
        for ref, table in raw.items():
            for pin, net in table.items():
                if net is not None:
                    put(ref, pin, net)
    elif isinstance(raw, str):
        section = None
        for source in raw.lstrip("\ufeff").splitlines():
            s = source.strip()
            if not s:
                continue
            if s in ("(", "["):
                if section:
                    raise ValueError("网表块嵌套")
                section = s
                net = None
            elif s in (")", "]"):
                if (section, s) not in (("(", ")"), ("[", "]")):
                    raise ValueError("网表块不匹配")
                section = None
            elif section == "(":
                if net is None:
                    net = s
                else:
                    ref, _, pin = s.rpartition("-")
                    put(ref, pin, net)
        if section:
            raise ValueError("网表截断")
    if not pins:
        raise ValueError("网表为空或没有可辨认的引脚连接")
    return dict(pins)


def drawing_index(pages):
    result = defaultdict(list)
    for page in pages or []:
        frame = page.get("frame")
        points = {}
        for item in page.get("components", []):
            box = item.get("box")
            if (
                isinstance(box, (list, tuple))
                and len(box) == 4
                and all(isinstance(x, (int, float)) and math.isfinite(x) for x in box)
            ):
                points[item["ref"]] = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
        for item in page.get("components", []):
            ref = item["ref"]
            num = page.get("index") or page.get("title", {}).get("index")
            if type(num) != int or num < 1:
                num = None
            pos = item.get("position")
            near = item.get("near")
            if ref in points:
                x, y = points[ref]
                if (
                    isinstance(frame, (list, tuple))
                    and len(frame) == 4
                    and all(isinstance(n, (int, float)) and math.isfinite(n) for n in frame)
                ):
                    l, t, r, b = frame
                    if l <= x <= r and t <= y <= b and l < r and t < b:
                        i = min(int(3 * (x - l) / (r - l)), 2)
                        j = min(int(3 * (y - t) / (b - t)), 2)
                        pos = (
                            ("左上", "上部", "右上"),
                            ("左侧", "中部", "右侧"),
                            ("左下", "下部", "右下"),
                        )[j][i]
                candidates = [p for p in points if p != ref]
                if candidates and not near:
                    near = min(candidates, key=lambda p: math.dist(points[p], points[ref]))
            name = item.get("module") or item.get("frame_name")
            if not name and ref in points:
                hits = []
                for title, region in (page.get("modules") or {}).items():
                    if (
                        isinstance(region, dict)
                        and isinstance(region.get("box"), (list, tuple))
                        and len(region["box"]) == 4
                        and all(isinstance(n, (int, float)) for n in region["box"])
                    ):
                        l, t, r, b = region["box"]
                        if l <= x <= r and t <= y <= b:
                            hits.append(((r - l) * (b - t), title))
                if hits:
                    name = min(hits)[1]
            # 空框表是明确的无图框证据，缺少图页数据不能当作无框。
            no_frame = page.get("modules") == {} or page.get("no_frame") is True
            block = name or ("该页未设图框" if no_frame else None)
            loc = f"第 {num} 页 / {pos}" if num and pos else None
            detail = item.get("detail") or (
                f"{loc}，与 {near} 相邻"
                if loc and near
                else (f"{loc}，图上坐标 ({x:g}, {y:g})" if loc and ref in points else None)
            )
            result[ref].append(
                dict(
                    location=loc,
                    frame=block,
                    detail=detail,
                    domain=name or item.get("text"),
                    branch=item.get("branch"),
                    page=page.get("name"),
                )
            )
    return result


def locations(parts):
    info = [site for part in parts for site in (part["sites"] or [{}])]

    def unique(k):
        return "、".join(dict.fromkeys(site.get(k) or "位置未知" for site in info))

    positions = list(dict.fromkeys(site.get("location") or "位置未知" for site in info))
    pages = {p.split(" / ")[0] for p in positions}
    spread = (
        "位置未知"
        if "位置未知" in positions
        else "分布 " + " + ".join(positions) + ("（跨页）" if len(pages) > 1 else "（同页）")
    )
    return {
        "页码与位置": unique("location"),
        "图框": unique("frame"),
        "跨页": spread,
        "器件级": "；".join(
            dict.fromkeys(
                p["ref"] + " · " + (s.get("detail") or "位置未知")
                for p in parts
                for s in (p["sites"] or [{}])
            )
        ),
    }


def grade(note, unknown):
    if (
        unknown
        or note.get("pending")
        or any(note.get(k) is not True for k in ("wiring", "polarity", "load", "parameters"))
    ):
        return "待确认"
    if note.get("effect") in ("不供电", "不启动", "不通信", "无法下载"):
        return "关键"
    if note.get("works") is True and note.get("effect") in ("失去保护", "损失精度", "抗扰下降"):
        return "重要"
    if (
        note.get("feature")
        and note.get("required") is False
        and note.get("works") is True
        and note.get("effect") == "失去该功能"
    ):
        return "可选"
    return "待确认"


def collect(data, raw, pages):
    pins = net_map(raw)
    sites = drawing_index(pages)
    networks = defaultdict(list)
    for ref, table in pins.items():
        for pin, net in table.items():
            networks[net].append((ref, pin))
    parts = {}
    issues = []
    for bom in bom_rows(data):
        for ref in bom["refs"]:
            if ref in parts:
                issues.append(ref + " 在 BOM 多次出现，主归属冲突，重复行 " + str(bom))
                parts[ref]["uncertain"] = True
                continue
            failures = []
            if not bom["model"] or not bom["package"] or bom["qty"] != str(len(bom["refs"])):
                failures.append("型号、封装或 BOM 行数量待核")
            if ref not in pins:
                failures.append("BOM 位号未在网表中找到")
            links = []
            for pin, net in pins.get(ref, {}).items():
                peers = [(r, p) for r, p in networks[net] if r != ref]
                links.append((pin, net, peers))
                if not peers:
                    failures.append(f"{pin} 脚网络 {net} 缺少对端")
            # 非电源信号优先，保留网名原词。
            ordered = sorted(
                links,
                key=lambda v: (
                    not v[2],
                    v[1].upper() in ("GND", "VSS", "DGND", "AGND"),
                    bool(re.match(r"(?i)^net\d", v[1])),
                ),
            )
            label = next(
                (v[1] for v in ordered if not re.match(r"(?i)^(?:net\d|N\$|\$)", v[1])), None
            )

            def title(kind, alt):
                names = list(dict.fromkeys(s[kind] for s in sites[ref] if s.get(kind)))
                if len(names) > 1:
                    failures.append(
                        ("功能域" if kind == "domain" else "支路")
                        + " 存在多个原词 "
                        + "、".join(names)
                    )
                if names:
                    return (names[0], "图框")
                if alt:
                    return (alt, "网表")
                peers = {r for _, _, other in links for r, _ in other}
                return (
                    "指示" if any(r.startswith("LED") for r in peers) else "功能待确认",
                    "推断 · 推断名",
                )

            prefix = re.match("[A-Za-z]+", ref)
            page = next((s["page"] for s in sites[ref] if s.get("page")), None)
            domain = title("domain", page or label or (prefix.group() if prefix else None))
            branch = title("branch", label)
            ends = [f"{r}.{p} ({net})" for _, net, peers in ordered if peers for r, p in peers[:1]]
            if any(len(peers) > 1 for _, _, peers in ordered[:2]):
                ends = [
                    f"{net}（{len(peers)} 个对端，见引脚表）"
                    if len(peers) > 1
                    else f"{peers[0][0]}.{peers[0][1]} ({net})"
                    for _, net, peers in ordered
                    if peers
                ]
            path = " → ".join(
                [ends[0] if ends else "待确认", ref, ends[1] if len(ends) > 1 else "端点待确认"]
            )
            if len(ends) < 2:
                failures.append("支路上下游未齐")
            parts[ref] = dict(
                ref=ref,
                bom=bom,
                sites=sites[ref],
                domain=domain,
                branch=branch,
                links=links,
                path=path,
                uncertain=bool(failures),
                cross=[],
            )
            issues.extend(ref + " · " + msg for msg in failures)
    if not parts or not parts.keys() & pins.keys():
        raise ValueError("BOM 与网表无共同位号")
    for ref in sorted(pins.keys() - parts.keys()):
        issues.append(ref + " 在网表中但未列入 BOM")
    return parts, issues
