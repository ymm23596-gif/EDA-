"""对照专业版原理图 SVG 与原生引脚，复核两符号共用的水平或竖直笔画。

不渲染或执行 SVG。同时回读矩形、正交折线和椭圆的笔画边界，不能替代 ERC、重叠检查和人工看图。
"""

import hashlib
import math
import re
from collections import Counter, defaultdict
from itertools import pairwise
from xml.etree import ElementTree as ET

from native_checks import name, number, require

SVG = "{http://www.w3.org/2000/svg}"
EPS = 1e-5
LIMIT = 32 * 1024 * 1024


def _scalar(text):
    require(
        isinstance(text, str)
        and re.fullmatch(
            r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?", text
        ),
        "SVG 坐标格式错误",
    )
    val = float(text)
    require(math.isfinite(val) and abs(val) <= 1e8, "SVG 坐标越界")
    return val


def _style(node):
    props = dict(node.attrib)
    for term in node.get("style", "").split(";"):
        if term.strip():
            key, sep, value = term.partition(":")
            require(sep and key.strip() and value.strip(), "无法解析图元样式")
            props[key.strip()] = value.strip()
    return props


def _plain(node):
    props = _style(node)
    require(
        not any(props.get(k) for k in ("transform", "clip-path", "filter"))
        and props.get("visibility", "visible") == "visible"
        and props.get("display") != "none"
        and _scalar(props.get("opacity", "1")) > 0,
        "不可直接比较隐藏或变换后的坐标",
    )
    return props


def _tree(svg):
    require(
        isinstance(svg, bytes) and 0 < len(svg) <= LIMIT, "请提供单页 UTF-8 SVG 字节"
    )
    src = svg.decode("utf-8-sig")
    require(
        "<!" not in src and "\x00" not in src and "<?" not in src,
        "SVG 包含不支持的声明",
    )
    try:
        root = ET.fromstring(src)
    except ET.ParseError as exc:
        raise ValueError("SVG 解析失败") from exc
    require(root.tag == SVG + "svg", "预览不是原生 SVG")
    parent = {}
    for n in root.iter():
        require(
            n.tag not in (SVG + "script", SVG + "foreignObject")
            and not any(k.lower().startswith("on") for k in n.attrib),
            "预览包含活动内容",
        )
        if n.tag == SVG + "style":
            require(
                not re.search(
                    r"(?i)transform|display|visibility|opacity|(?:^|[;{])\s*stroke(?:-width)?\s*:",
                    n.text or "",
                ),
                "不支持全局样式影响图元坐标或笔画",
            )
        parent.update((child, n) for child in n)
    return root, parent


def _read_part(g, uid, binding):
    label = name(binding.get("label"), "位号文字 ID")
    ref = name(binding.get("ref"), "位号")
    pins = binding.get("pins")
    require(isinstance(pins, dict) and pins, "缺少引脚快照")
    seen = set()
    fields = []
    lines = []
    omitted = Counter()

    def visit(n, owner, level):
        require(level < 28, "图元层级过深")
        ident = n.get("id", owner)
        kind = n.get("c_partid")
        if kind == "part_attr":
            if ident == label:
                fields.append("".join(n.itertext()).strip())
            return
        props = _plain(n)
        if kind == "part_pin":
            require(ident in pins and ident not in seen, "引脚缺失、重复或不在本器件")
            seen.add(ident)
            bars = [
                p for p in n if p.tag == SVG + "path" and p.get("class") == "pin-bar"
            ]
            require(len(bars) == 1, "无法确认引脚端点")
            _plain(bars[0])
            path = bars[0].get("d", "").replace(",", " ").split()
            point = pins[ident]
            require(
                len(path) >= 3
                and path[0] == "M"
                and isinstance(point, (tuple, list))
                and len(point) == 2,
                "引脚起点格式错误",
            )
            require(
                abs(_scalar(path[1]) - number(point[0], ref)) <= EPS
                and abs(_scalar(path[2]) + number(point[1], ref)) <= EPS,
                "预览与回读的引脚位置不一致",
            )
            return
        if n.tag == SVG + "g":
            for child in n:
                visit(child, ident, level + 1)
            return
        if props.get("stroke") == "none":
            return
        if n.tag not in (SVG + "rect", SVG + "polyline"):
            omitted[n.tag.split("}")[-1]] += 1
            return
        require(
            ident
            and ident.startswith(uid + "-")
            and props.get("stroke") not in (None, "transparent")
            and _scalar(props.get("stroke-width", "1")) > 0
            and _scalar(props.get("stroke-opacity", "1")) > 0
            and not props.get("stroke-dasharray")
            and not props.get("mask"),
            "笔画归属或样式不明确",
        )
        if n.tag == SVG + "rect":
            if any(_scalar(n.get(k, "0")) for k in ("rx", "ry")):
                omitted["rounded-rect"] += 1
                return
            x, y, w, h = (_scalar(n.get(k)) for k in ["x", "y", "width", "height"])
            require(w > 0 and h > 0, "无效矩形")
            points = [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
        else:
            raw = n.get("points", "").replace(",", " ").split()
            require(4 <= len(raw) <= 8192 and len(raw) % 2 == 0, "无效折线")
            coords = list(map(_scalar, raw))
            points = list(zip(coords[::2], coords[1::2]))
        for (x0, y0), (x1, y1) in pairwise(points):
            if abs(y1 - y0) <= EPS and abs(x1 - x0) > EPS:
                lines.append(("H", -y0, min(x0, x1), max(x0, x1)))
            elif abs(x1 - x0) <= EPS and abs(y1 - y0) > EPS:
                lines.append(("V", x0, min(-y0, -y1), max(-y0, -y1)))
            else:
                omitted["non-axis"] += 1

    visit(g, None, 0)
    require(set(pins) == seen and fields == [ref], "位号或引脚集合不匹配")
    require(len(lines) <= 4096, "符号笔画过多")
    return sorted(set(lines)), dict(omitted)


def _envelope(g, uid):
    """对带斜纹的电阻、直线符号、矩形外框和圆形定位点计算含线宽轴对齐边界。"""
    boxes = []

    def collect(n, owner):
        ident = n.get("id", owner)
        if n.get("c_partid") in ("part_attr", "part_pin"):
            return True
        props = _plain(n)
        if n.tag == SVG + "g":
            if props.get("stroke-width") or props.get("stroke"):
                return False
            return all(collect(c, ident) for c in n)
        if not ident or not ident.startswith(uid + "-") or props.get("stroke") is None:
            return False
        if any(
            props.get(k) for k in ("marker", "marker-start", "marker-mid", "marker-end")
        ):
            return False
        if props.get("stroke") == "none":
            if props.get("fill") == "none":
                return True
            half = 0
        else:
            if (
                "stroke-width" not in props
                or props.get("vector-effect", "none") != "none"
            ):
                return False
            half = _scalar(props["stroke-width"]) / 2
            if half <= 0:
                return False
        if n.tag == SVG + "ellipse":
            cx, cy, rx, ry = (_scalar(n.get(k)) for k in ("cx", "cy", "rx", "ry"))
            require(rx > 0 and ry > 0, "无效定位点")
            x, y, x1, y1 = cx - rx, cy - ry, cx + rx, cy + ry
        elif n.tag == SVG + "rect":
            x, y, w, h = (_scalar(n.get(k)) for k in ["x", "y", "width", "height"])
            require(w > 0 and h > 0, "无效矩形")
            x1, y1 = x + w, y + h
        elif n.tag == SVG + "polyline":
            vals = list(map(_scalar, n.get("points", "").replace(",", " ").split()))
            if len(vals) < 4 or len(vals) % 2:
                return False
            xs, ys = vals[::2], vals[1::2]
            if any(a != c and b != d for (a, b), (c, d) in pairwise(zip(xs, ys))):
                return False
            x, x1 = min(xs), max(xs)
            y, y1 = min(ys), max(ys)
        else:
            return False
        boxes.append((x - half, -y1 - half, x1 + half, -y + half))
        return True

    if not collect(g, None) or not boxes:
        return None
    return [op(col) for op, col in zip((min, min, max, max), zip(*boxes))]


def _separation(a, b):
    if a is None or b is None:
        return None
    return round(max(0, b[0] - a[2], a[0] - b[2], b[1] - a[3], a[1] - b[3]), 6)


def _common(a, b):
    require(len(a) * len(b) <= 300000, "单对笔画数量超出上限")
    matches = defaultdict(list)
    for axis, pos, lo, hi in a:
        for other, at, left, right in b:
            if other != axis or abs(pos - at) > EPS:
                continue
            low, high = max(lo, left), min(hi, right)
            if high - low > EPS:
                matches[axis, round((pos + at) / 2, 6)].append((low, high))
    lines = []
    for (axis, fixed), runs in sorted(matches.items()):
        merged = []
        for first, last in sorted(runs):
            if merged and first <= merged[-1][1] + EPS:
                merged[-1][1] = max(last, merged[-1][1])
            else:
                merged.append([first, last])
        for first, last in merged:
            lines.append(
                [first, fixed, last, fixed]
                if axis == "H"
                else [fixed, first, fixed, last]
            )
    return lines


def review_strokes(svg, bindings, pairs):
    """bindings 为图元 ID 到 ref、label 和 pins 的映射。pins 为引脚 ID 到 API 坐标。"""
    require(
        isinstance(bindings, dict)
        and bindings
        and isinstance(pairs, (tuple, list))
        and pairs,
        "缺少器件或配对清单",
    )
    todo = []
    seen = set()
    for pair in pairs:
        require(
            isinstance(pair, (list, tuple))
            and len(pair) == 2
            and all(isinstance(i, str) and i in bindings for i in pair)
            and pair[0] != pair[1],
            "器件配对错误",
        )
        key = tuple(sorted(pair))
        require(key not in seen, "重复器件对")
        seen.add(key)
        todo.append(key)
    wanted = {i for pair in todo for i in pair}
    pin_to_part = {}
    for uid in wanted:
        spec = bindings[uid]
        require(
            isinstance(spec, dict)
            and isinstance(spec.get("pins"), dict)
            and spec["pins"],
            "无效器件绑定",
        )
        for pid in spec["pins"]:
            require(
                isinstance(pid, str)
                and pid.startswith(uid + "-")
                and pid not in pin_to_part,
                "引脚 ID 不唯一或归属不符",
            )
            pin_to_part[pid] = uid
    root, parent = _tree(svg)
    ids = Counter(i.get("id") for i in root.iter() if i.get("id"))
    require(
        all(
            ids[k] == 1
            for k in list(pin_to_part) + [bindings[i].get("label") for i in wanted]
        ),
        "缺少图元 ID 或 ID 不唯一",
    )
    by_part = {}
    for g in root.iter(SVG + "g"):
        if g.get("c_partid") != "part":
            continue
        owners = {
            pin_to_part[k.get("id")]
            for k in g.iter(SVG + "g")
            if k.get("c_partid") == "part_pin" and k.get("id") in pin_to_part
        }
        if not owners:
            continue
        require(len(owners) == 1 and not by_part.keys() & owners, "图元绑定存在歧义")
        uid = next(iter(owners))
        node = g
        while node in parent:
            node = parent[node]
            require(node is root or node.tag == SVG + "g", "不支持嵌套的符号容器")
            _plain(node)
        by_part[uid] = (*_read_part(g, uid, bindings[uid]), _envelope(g, uid))
    require(set(by_part) == wanted, "SVG 缺少器件")
    result = []
    for u, v in todo:
        a, loss_a, box_a = by_part[u]
        b, loss_b, box_b = by_part[v]
        distance = _separation(box_a, box_b)
        shared = _common(a, b)
        status = (
            "coincident"
            if shared
            else ("partial" if loss_a or loss_b or not a or not b else "no_shared_axis")
        )
        if distance is not None and distance > EPS and not shared:
            status = "separate_envelopes"
        result.append(
            {
                "stroke_boxes": [box_a, box_b],
                "axis_gap": distance,
                "ids": [u, v],
                "refs": [bindings[i]["ref"] for i in [u, v]],
                "status": status,
                "segments": shared,
                "unexamined": [loss_a, loss_b],
            }
        )
    return {
        "svg_sha256": hashlib.sha256(svg).hexdigest(),
        "pairs": result,
        "counts": dict(Counter(row["status"] for row in result)),
    }
