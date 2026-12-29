"""原理图说明椭圆与器件笔画、外侧标注的间隙复核。只读专业版原生预览。"""

import itertools

from native_checks import name, number, require
from symbol_strokes import SVG, _plain, _scalar, _tree


def _stroke(n):
    props = _plain(n)
    require(
        props.get("stroke") not in (None, "none", "transparent")
        and props.get("vector-effect", "none") == "none",
        "缺少可验证的线型",
    )
    width = _scalar(props.get("stroke-width", "1"))
    require(width > 0, "无效描边宽度")
    return width


def check_note(svg, ellipse_id, owners, outer_boxes, margin=0.25):
    """按完整外轮廓检查，忽略虚线间隙。引脚和导线可穿过说明圈。

    owners 是器件图元 ID 到全部主体折线 ID 的清单，outer_boxes 是标注 ID
    到原生边界 [minX,minY,maxX,maxY] 的映射。坐标均使用 API 方向。
    """
    require(number(margin, "附加余量") >= 0, "负余量")
    name(ellipse_id, "说明圈 ID")
    require(
        isinstance(owners, dict)
        and owners
        and isinstance(outer_boxes, dict)
        and outer_boxes,
        "缺少逐件目标或外侧标注",
    )
    doc, parent = _tree(svg)
    ellipses = [node for node in doc.iter() if node.get("id") == ellipse_id]
    require(
        len(ellipses) == 1 and ellipses[0].tag == SVG + "ellipse",
        "说明圈缺失或编号冲突",
    )
    shape = ellipses[0]
    for anc in (shape, doc):
        _plain(anc)

    def ancestors(node):
        while node in parent:
            node = parent[node]
            _plain(node)
            yield node

    list(ancestors(shape))
    cx, sy, rx, ry = (_scalar(shape.get(k)) for k in ("cx", "cy", "rx", "ry"))
    cy = -sy
    require(min(rx, ry) > 0, "无效半径")
    band = _stroke(shape) / 2 + margin

    def ratio(dx, dy):
        return (dx / rx) ** 2 + (dy / ry) ** 2

    targets = {}
    for owner, ids in owners.items():
        name(owner, "器件 ID")
        require(
            isinstance(ids, (list, tuple))
            and ids
            and all(
                isinstance(i, str)
                and i.startswith(owner + "-")
                and len(i) > len(owner) + 1
                for i in ids
            )
            and len(set(ids)) == len(ids),
            "器件笔画清单不完整",
        )
        for ident in ids:
            require(ident not in targets, "笔画归属冲突")
            targets[ident] = owner
    inside = {}
    outside = {}
    sources = set()
    seen = set()
    for n in doc.iter():
        ident = n.get("id")
        if not ident:
            continue
        if ident in outer_boxes:
            require(
                ident not in sources and n.tag in (SVG + "text", SVG + "rect"),
                "标注重复或类型错误",
            )
            sources.add(ident)
        if ident not in targets:
            if ident.partition("-")[0] in owners:
                require(
                    n.get("c_partid") in ("part_pin", "part_attr"),
                    "存在未纳入清单的主体笔画",
                )
            continue
        require(
            n.tag == SVG + "polyline" and ident not in seen, "主体笔画重复或不是折线"
        )
        seen.add(ident)
        owner = targets[ident]
        groups = [g for g in ancestors(n) if g.get("c_partid") == "part"]
        require(
            len(groups) == 1
            and any(
                p.get("c_partid") == "part_pin"
                and p.get("id", "").startswith(owner + "-")
                for p in groups[0]
            ),
            "笔画与器件引脚归属不一致",
        )
        coords = list(map(_scalar, n.get("points", "").replace(",", " ").split()))
        require(len(coords) >= 4 and len(coords) % 2 == 0, "无效主体折线")
        pad = _stroke(n) / 2 + band
        # 椭圆是凸集。顶点外扩矩形的四角都在内部，即可覆盖正交折线的整段。
        points = list(zip(coords[::2], coords[1::2]))
        require(
            all(p[0] == q[0] or p[1] == q[1] for p, q in itertools.pairwise(points)),
            "仅支持正交主体笔画",
        )
        inside[ident] = max(
            ratio(abs(x - cx) + pad, abs(-y - cy) + pad) for x, y in points
        )
    require(
        seen == targets.keys() and sources == outer_boxes.keys(), "清单与原生预览不一致"
    )
    for ident, b in outer_boxes.items():
        require(isinstance(b, (tuple, list)) and len(b) == 4, "标注框缺失")
        left, bottom, right, top = (number(c, "边界") for c in b)
        require(right > left and top > bottom, "空标注框")
        dx = max(0, left - cx - band, cx - right - band)
        dy = max(0, bottom - cy - band, cy - top - band)
        outside[ident] = ratio(dx, dy)
    not_inside = [i for i, d in inside.items() if d >= 1]
    not_outside = [i for i, d in outside.items() if d <= 1]
    return {
        "ellipse": [cx, cy, rx, ry],
        "parts": len(owners),
        "strokes": len(inside),
        "labels": len(outside),
        "margin": margin,
        "inside_max": max(inside.values()),
        "outside_min": min(outside.values()),
        "not_enclosed": not_inside,
        "not_clear": not_outside,
        "release": False,
    }
