"""用原生已重建覆铜复核走线中心线的相邻参考层。仅输出几何投影。"""

import math
from collections import defaultdict

from native_checks import compound, name, number, records, require
from plane_projection import geometry


def _ordered(plan, order):
    require(isinstance(plan, list) and plan, "未指定参考层方案")
    mapping = {}
    for item in plan:
        require(
            isinstance(item, list)
            and len(item) in (2, 3)
            and all(type(i) is int and i in order for i in item),
            "未知层或层数不符",
        )
        signal, *refs = item
        i = order.index(signal)
        neighbors = order[max(0, i - 1) : i] + order[i + 1 : i + 2]
        require(
            signal not in mapping and sorted(refs) == sorted(neighbors),
            "每个信号层须列出全部实际相邻铜层，优先层在前",
        )
        mapping[signal] = refs
    return mapping


def _parts(shape, kind):
    if shape.is_empty:
        return []
    if shape.geom_type == kind:
        measure = shape.length if kind == "LineString" else shape.area
        return [shape] if measure > 1e-8 else []
    return [q for part in getattr(shape, "geoms", []) for q in _parts(part, kind)]


def _line(d):
    from shapely.geometry import LineString

    a, b = [tuple(number(d[t + k], "走线端点") for k in "XY") for t in ("start", "end")]
    require(a != b and number(d["width"], "线宽") > 0, "退化走线")
    return LineString([a, b])


def _read(text, report, plan):
    reference = name(report["reference"], "参考网")
    targets = {r["net"]: r["counts"].get("LINE", 0) for r in report["records"]}
    layers = {l for refs in plan.values() for l in refs}
    wires = defaultdict(lambda: defaultdict(list))
    gnd = defaultdict(list)
    poured = {}
    frames = {}
    for kind, uid, d in records(text):
        net = d.get("netName")
        layer = d.get("layerId")
        if kind == "DOCHEAD":
            require(d["uuid"] == report["board"], "PCB 文档版本不符")
        elif kind == "POURED":
            (owner,) = compound(uid, kind, 2)
            require(owner not in poured, "同一覆铜重复重建记录")
            poured[owner] = d["pourFill"]
        elif net in targets and kind == "LINE":
            require(layer in plan, "需为全部目标走线提供参考层方案")
            wires[net][layer].append(_line(d))
        elif net == reference and kind == "VIA":
            require(
                d["viaType"] == "NORMAL" and d.get("unusedInnerLayers") == [],
                "需要单独检查非常规参考孔",
            )
        elif net == reference and layer in layers:
            if kind == "POUR":
                require(layer not in frames, "每个参考层暂只支持一个同网覆铜边框")
                frames[layer] = (uid, d)
            elif kind == "LINE":
                gnd[layer].append((_line(d), d["width"]))
            else:
                raise ValueError("未建模的参考网图元 " + kind)
    require(
        set(frames) == layers and all(i in poured for i, _ in frames.values()),
        "参考面缺失或未重建",
    )
    require(
        wires
        and all(
            sum(map(len, wires.get(n, {}).values())) == v for n, v in targets.items()
        ),
        "目标走线数不符",
    )
    return wires, gnd, {l: (d, poured[k]) for l, (k, d) in frames.items()}


def _outside(frame, results, envelope, scale, step):
    from shapely.geometry import box

    paths = frame["path"]
    require(
        len(paths) == 1 and len(paths[0]) == 7 and paths[0][0] == "R",
        "仅支持轴向矩形覆铜母框",
    )
    x, y, w, h, angle, radius = [number(v, "覆铜边框") for v in paths[0][1:]]
    require(w > 0 and h > 0 and radius == angle == 0, "旋转或圆角覆铜母框需另核")
    border = box(x, y - h, x + w, y)
    solid, strokes = geometry(results, scale=scale, step=step)
    boundary = border.buffer(0.25)
    require(
        boundary.covers(solid) and (strokes.is_empty or boundary.covers(strokes)),
        "参考覆铜与母框不符，请核实比例",
    )
    require(envelope.intersects(solid), "覆铜与目标区域无交集")
    return envelope.difference(solid).difference(strokes)


def _intersect(line, tree):
    from shapely.ops import unary_union

    ids = tree.query(line, predicate="intersects")
    if not len(ids):
        return []
    return _parts(
        line.intersection(unary_union(tree.geometries.take(ids))), "LineString"
    )


def _join(parts):
    from shapely.ops import linemerge, unary_union

    if not parts:
        return []
    geo = unary_union(parts)
    if geo.geom_type == "LineString":
        return [geo]
    return _parts(linemerge(geo), "LineString")


def _anchors(layout, targets, ground, step):
    from shapely.geometry import Point

    rings = []
    uncertain = []
    thru = {}
    anchor = defaultdict(dict)
    count = math.ceil(90 / step)
    for pid, pad in layout.placed.pads.items():
        if pad["layer"] != 12:
            continue
        land = layout.lands[pid]
        net = pad["net"]
        thru[pid] = land
        if net in targets:
            anchor[net][pid] = land
        if net != ground:
            continue
        h = pad["hole"]
        if pid in layout.bounds or not pad["plated"] or h[0] != "ROUND":
            uncertain.append(land)
        else:
            rings.append(
                land.difference(Point(pad["xy"]).buffer(h[1] / 2, quad_segs=count))
            )
    for vid, v in layout.drills.items():
        n = v["net"]
        if n != ground and n not in targets:
            continue
        pt = Point(v["xy"])
        ring = pt.buffer(v["outer"] / 2, quad_segs=count)
        if n == ground:
            if v.get("owner"):
                uncertain.append(ring)
            else:
                rings.append(ring.difference(pt.buffer(v["hole"] / 2, quad_segs=count)))
        else:
            anchor[n][vid] = ring
    return anchor, rings, uncertain, thru


def _residue(segments, extra):
    from shapely.ops import unary_union

    rest = []
    for s in segments:
        i = extra.query(s, predicate="intersects")
        rest.extend(
            _parts(
                s.difference(unary_union(extra.geometries.take(i))) if len(i) else s,
                "LineString",
            )
        )
    return rest


def _single(layout, reference, signals, ground_lines, planes, plan, scale, step):
    from shapely import STRtree
    from shapely.geometry import box

    boxes = [
        s.bounds
        for layers in signals.values()
        for lines in layers.values()
        for s in lines
    ]
    x, y, X, Y = zip(*boxes)
    envelope = box(min(x) - 1, min(y) - 1, max(X) + 1, max(Y) + 1)
    anchors, rings, uncertain, through = _anchors(layout, signals, reference, step)
    pids = sorted(through)
    pads = STRtree([through[pid] for pid in pids])
    unknown = STRtree(uncertain)
    outside = {}
    metals = {}
    for layer, (frame, fills) in planes.items():
        outside[layer] = STRtree(
            _parts(_outside(frame, fills, envelope, scale, step), "Polygon")
        )
        metals[layer] = STRtree(
            [
                *rings,
                *(
                    s.buffer(w / 2, quad_segs=math.ceil(90 / step))
                    for s, w in ground_lines.get(layer, [])
                ),
            ]
        )
    rows = []
    for n, layers in sorted(signals.items()):
        for layer, lines in sorted(layers.items()):
            refs = plan[layer]
            hits = _join(
                [p for line in lines for p in _intersect(line, outside[refs[0]])]
            )
            for s in hits:
                across = [s] if len(refs) == 1 else _intersect(s, outside[refs[1]])
                left = across
                for ref in refs:
                    left = _residue(left, metals[ref])
                end = sorted(key for key, p in anchors[n].items() if s.intersects(p))
                q = {
                    "net": n,
                    "layer": layer,
                    "references": refs,
                    "length_mil": s.length,
                    "coordinates": [list(c) for c in s.coords],
                    "touched": end,
                    "outside_all_mil": math.fsum(g.length for g in across),
                    "remaining_mil": math.fsum(g.length for g in left),
                    "uncertain": any(
                        len(unknown.query(g, predicate="intersects")) for g in left
                    ),
                }
                if pids:
                    i = min(pads.query_nearest(s, all_matches=True))
                    q.update(
                        near_terminal=pids[i],
                        terminal_gap_mil=s.distance(pads.geometries[i]),
                    )
                rows.append(q)
    return rows


def measure(layout, text, result, plans):
    """plans 每行首列为信号层，随后为优先参考层和另一侧相邻铜层（外层无需后一项）。"""
    require(
        result["unit"] == "mil" and result["board"] == layout.placed.uuid,
        "板号或单位不符",
    )
    scale = number(result["poured_scale"], "覆铜比例")
    require(scale > 0, "比例无效")
    order = list(result["centers"])
    plan = _ordered(plans, order)
    wires, gnd, planes = _read(text, result, plan)

    def run(step):
        s = _single(layout, result["reference"], wires, gnd, planes, plan, scale, step)
        return sorted(
            s,
            key=lambda r: (
                r["net"],
                r["layer"],
                r["touched"],
                r["length_mil"],
                min(r["coordinates"][0], r["coordinates"][-1]),
            ),
        )

    coarse = run(1.0)
    fine = run(0.5)
    require(len(coarse) == len(fine), "两档投影段数不同，需复核相切或碎段")
    change = 0

    def group(r):
        return (r["net"], r["layer"], tuple(r["touched"]), r["uncertain"])

    def ends(r):
        return (r["coordinates"][0], r["coordinates"][-1])

    def distance(c, d):
        return max(math.dist(x, y) for x, y in zip(c, d, strict=True))

    def gap(a, b):
        return min(distance(ends(a), ends(b)), distance(ends(a), reversed(ends(b))))

    pending = defaultdict(list)
    for a in coarse:
        pending[group(a)].append(a)
    for b in fine:
        pool = pending[group(b)]
        require(pool, "两档端点归属或未建模项不一致")
        # 同网等长段可交换次序，按空间位置一一配对。
        drift, j = min((gap(a, b), i) for i, a in enumerate(pool))
        a = pool.pop(j)
        require(drift <= layout.uncertainty, "两档区间端点位置差偏大")
        delta = max(
            abs(a[k] - b[k]) for k in ("length_mil", "outside_all_mil", "remaining_mil")
        )
        change = max(change, delta)
        require(delta <= layout.uncertainty, "两档投影长度差偏大")
    unanchored = [p for p in fine if not p["touched"]]
    return {
        "signal_layers": plans,
        "reference": result["reference"],
        "steps": [1.0, 0.5],
        "max_length_shift_mil": change,
        "intervals": fine,
        "line_nets": len(wires),
        "outside": len(fine),
        "without_anchor": len(unanchored),
        "nets_without_anchor": len({p["net"] for p in unanchored}),
        "non_line_nets": sorted(
            r["net"] for r in result["records"] if r["net"] not in wires
        ),
        "release": False,
    }
