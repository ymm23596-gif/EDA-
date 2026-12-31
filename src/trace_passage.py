"""逐网回放 LINE、FILL、已重建覆铜、普通金属化通孔与封装焊盘。全程只读。"""

import math
from collections import Counter, defaultdict

from footprint_geometry import _polygon
from native_checks import compound, name, number, records, require, stackup
from plane_projection import geometry
from route_contact import Piece, centers, solve
from series_pair import _path


def _table(text, uuid, stack, nets):
    require(stack.get("unit") == "mil", "回读叠层单位必须是 mil")
    groups = defaultdict(list)
    physical = {}
    pours = {}
    for kind, uid, row in records(text):
        if kind == "DOCHEAD":
            require(row["uuid"] == uuid, "目标板不同")
        if kind == "LAYER_PHYS":
            (i,) = compound(uid, kind, 2)
            require(type(i) is int and i not in physical, "叠层编号重复")
            physical[i] = row
        if kind == "POURED":
            (owner,) = compound(uid, kind, 2)
            require(owner not in pours, "覆铜结果重复")
            pours[owner] = row["pourFill"]
        if row.get("netName") in nets:
            require(
                kind in {"LINE", "VIA", "FILL", "POUR"},
                "指定网络出现尚未建模的图元 " + kind,
            )
            groups[row["netName"]].append((kind, name(uid, "图元 ID"), row))
    layers, drift = stackup(stack, physical)
    require(not drift, "叠层与 PCB 文档不一致")
    require(
        abs(
            math.fsum(row[2] for row in layers)
            - number(stack["totalThickness"], "总厚")
        )
        < 0.001,
        "叠层总厚不符",
    )
    return centers(layers), groups, pours


def _bodies(owner, source, result, scale, step):
    from shapely.ops import unary_union

    require(
        scale is not None and number(scale, "覆铜坐标换算") > 0,
        "必须指定覆铜坐标换算系数",
    )
    require(owner in result and len(source["path"]) == 1, "覆铜边界未建模或未重建")
    body = unary_union(geometry(result[owner], scale=scale, step=step))
    border = _polygon(source["path"][0], step)
    require(border.buffer(0.25).covers(body), "覆铜结果超出母轮廓，检查单位或版本")
    return body


def _trace(x, layer, counts):
    a, b = [
        (number(x[end + "X"], "坐标"), number(x[end + "Y"], "坐标"))
        for end in ("start", "end")
    ]
    w = number(x["width"], "线宽")
    require(w > 0 and a != b, "非正线宽或退化线段")
    counts.update([(layer, *a), (layer, *b)])
    return [layer, *a, *b, w]


def _branch_shapes(items, counts, rows):
    """逐条记录汇合处相邻线段的同层覆盖。几何面积不可直接解释为电气残桩。"""
    from shapely.geometry import Point
    from shapely.ops import unary_union

    nodes = {point for point, c in counts.items() if c >= 3}
    if not nodes:
        return []
    by_key = {key: d for kind, key, d in rows if kind == "LINE"}
    result = []
    for piece in items:
        kind, key = piece.key
        if kind != "LINE":
            continue
        d = by_key[key]
        a, b = [(piece.layer, d[t + "X"], d[t + "Y"]) for t in ("start", "end")]
        for point, end in ((a, b), (b, a)):
            if point not in nodes:
                continue
            near = [
                p
                for p in items
                if p.layer == piece.layer
                and p.key != piece.key
                and piece.shape.intersects(p.shape)
            ]
            rest = unary_union([p.shape for p in near])
            end_pt = Point(end[1:])
            result.append(
                {
                    "id": key,
                    "at": list(point),
                    "end": list(end[1:]),
                    "end_degree": counts[end],
                    "length_mil": math.dist(point[1:], end[1:]),
                    "end_covered_by": [
                        list(p.key) for p in near if p.shape.covers(end_pt)
                    ],
                    "inside_via_outer": [
                        p.key[1]
                        for p in near
                        if p.key[0] == "VIA" and p.shape.covers(piece.shape)
                    ],
                    "unique_outline_mil2": piece.shape.difference(rest).area,
                    "outline_mil2": piece.shape.area,
                }
            )
    return result


def _inspect_path(route, counts, pads, layout):
    from shapely.geometry import Point

    ends = []
    try:
        _, tips = _path(route)
        for layer, x, y in tips:
            ends.append(
                [
                    pid
                    for pid, p in pads.items()
                    if p["layer"] in (layer, 12)
                    and layout.lands[pid].covers(Point(x, y))
                ]
            )
        reason = None
    except ValueError as error:
        reason = str(error)
    return {
        "simple": reason is None,
        "tip_pads": ends,
        "matched_ends": len(pads) == 2
        and len(ends) == 2
        and all(len(q) == 1 for q in ends)
        and {q[0] for q in ends} == pads.keys(),
        "reason": reason,
        "branches": [[*p, d] for p, d in sorted(counts.items()) if d >= 3],
    }


def _raw(layout, z, rows, pours, net, pads, vias, scale, step):
    from shapely.geometry import LineString, Point

    n = math.ceil(90 / step)
    pieces = []
    bores = {}
    counts = Counter()
    route = {"lines": [], "arcs": [], "vias": [], "planes": []}
    found = set()

    def barrel(key, center, diameter, area):
        require(number(diameter, "钻孔") > 0, "空钻孔")
        bores[key] = Point(center).buffer(diameter / 2, quad_segs=n)
        pieces.extend(Piece(key, layer, area) for layer in z)

    for pid, pad in pads.items():
        key = ("PAD", pid)
        require(pid not in layout.bounds, "焊盘只有外接框，不能用来判断接触")
        area = layout.lands[pid]
        if pad["layer"] == 12:
            h = pad["hole"]
            require(
                pad["plated"] is True and len(h) == 2 and h[0] == "ROUND",
                "不推断槽孔、非镀孔或未知孔的层间连接",
            )
            barrel(key, pad["xy"], h[1], area)
        else:
            require(not pad["hole"], "单层焊盘的钻孔属性需另核")
            pieces.append(Piece(key, pad["layer"], area))

    for kind, uid, d in rows:
        key = (kind, uid)
        if kind == "VIA":
            require(
                uid in vias
                and d["viaType"] == "NORMAL"
                and d.get("unusedInnerLayers") == [],
                "仅支持完整铜环的普通通孔",
            )
            via = vias[uid]
            c = [d["centerX"], d["centerY"]]
            od, hole = d["viaDiameter"], d["holeDiameter"]
            require(
                math.dist(c, via["xy"]) <= 1e-6
                and (od, hole, net) == (via["outer"], via["hole"], via["net"]),
                "过孔几何与实放记录不同",
            )
            route["vias"].append([*c, od, hole, "NORMAL"])
            barrel(key, c, hole, Point(c).buffer(od / 2, quad_segs=n))
            found.add(uid)
            continue
        layer = d["layerId"]
        require(type(layer) is int and layer in z, "图元不在已确认的铜层")
        if kind == "LINE":
            line = _trace(d, layer, counts)
            route["lines"].append(line)
            region = LineString([line[1:3], line[3:5]]).buffer(line[5] / 2, quad_segs=n)
        else:
            route["planes"].append(uid)
            if kind == "FILL":
                require(
                    d["fillStyle"] == "SOLID"
                    and len(d["path"]) == 1
                    and not d.get("isBridgingCopper"),
                    "不支持跨接或多轮廓实体",
                )
                region = _polygon(d["path"][0], step)
            else:
                region = _bodies(uid, d, pours, scale, step)
        pieces.append(Piece(key, layer, region))
    require(found == vias.keys(), "缺失板级孔或遇到封装内过孔，需单独核实")
    return pieces, bores, route, counts


def _compare(result):
    return (
        result["pad_path"],
        result["components"],
        result["floating_components"],
        result["vanished"],
        result["barrels"],
        [
            [i for i, h in enumerate(result["pad_groups"]) if set(h) & set(g)]
            for g in result["pad_groups"]
        ],
    )


def _run(layout, z, rows, pours, net, pads, vias, scale, step):
    items, holes, route, counts = _raw(
        layout, z, rows, pours, net, pads, vias, scale, step
    )
    keys = [("PAD", pid) for pid in pads]
    chart = solve(items, holes, keys, z)
    stress = solve(items, holes, keys, z, erosion=layout.uncertainty)
    return chart, stress, route, counts, _branch_shapes(items, counts, rows)


def _position(barrels, pads, vias, ref):
    for item in barrels:
        kind, uid = item["key"]
        item["xy"] = (vias if kind == "VIA" else pads)[uid]["xy"]
        if kind == "VIA" and ref:
            from shapely.geometry import Point

            tree, ids = ref
            point = Point(item["xy"])
            near = tree.query_nearest(point, all_matches=True)
            idx = min(near, key=lambda i: ids[i])
            item.update(
                nearest_id=ids[idx],
                nearest_mil=round(point.distance(tree.geometries[idx]), 6),
            )


def _one(layout, z, rows, pours, net, pads, vias, scale, readback, ref):
    require(len(pads) >= 2, "目标网络的实体焊盘不足")
    require(number(readback, "网络长度回读") >= 0, "负长度")
    params = layout, z, rows, pours, net, pads, vias, scale
    a, b, _, _, prior = _run(*params, step=4)
    nominal, stress, route, counts, detail = _run(*params, step=2)
    stable = _compare(a) == _compare(nominal) and _compare(b) == _compare(stress)
    path = _inspect_path(route, counts, pads, layout)
    path["junction_lines"] = detail
    for old, new in zip(prior, detail, strict=True):
        stable = stable and all(
            old[k] == new[k]
            for k in ("id", "at", "end", "end_covered_by", "inside_via_outer")
        )
        new["area_change_mil2"] = abs(
            old["unique_outline_mil2"] - new["unique_outline_mil2"]
        )
    length = math.fsum(math.hypot(x - X, y - Y) for _, x, y, X, Y, _ in route["lines"])
    observed = Counter(k for k, _, _ in rows)
    _position(nominal["barrels"], pads, vias, ref)
    spans = [item for item in nominal["barrels"] if item["key"][0] == "VIA"]
    # 即使只有两个焊盘也不把分叉总长或覆铜当作单一传输路径。
    comparable = bool(
        stable
        and not route["planes"]
        and route["lines"]
        and len(pads) == 2
        and nominal["pad_path"]
        and nominal["components"] == 1
        and stress["pad_path"]
        and stress["components"] == 1
        and abs(readback - length) <= 0.01
        and all("travel_mil" in x for x in spans)
        and all(
            u["layers"] == v["layers"] and u["ring_complete"] and v["ring_complete"]
            for u, v in zip(nominal["barrels"], stress["barrels"], strict=True)
        )
    )
    return {
        "net": net,
        "counts": dict(observed),
        "pads": [
            [pid, p["ref"], p["pin"], p["layer"], *p["xy"]] for pid, p in pads.items()
        ],
        "length_mil": round(length, 8),
        "api_mil": readback,
        "length_gap_mil": round(abs(readback - length), 8),
        "line_sum_only": bool(
            route["planes"] or not path["matched_ends"] or not comparable
        ),
        "center": path,
        "nominal": nominal,
        "shrunken": stress,
        "stable": stable,
        "via_span_sum_mil": round(math.fsum(v["travel_mil"] for v in spans), 6)
        if comparable
        else None,
    }


def _verify_lines(groups, receipt):
    """将直接读数与文档中的同一图元逐一比对。相邻图元只保留实际查询到的子集。"""
    if receipt is None:
        return None
    require(
        isinstance(receipt, dict)
        and set(receipt) == {"list", "links"}
        and all(isinstance(collection, list) for collection in receipt.values()),
        "走线回读格式无效",
    )
    actual = {
        key: item
        for items in groups.values()
        for kind, key, item in items
        if kind == "LINE"
    }
    vias = {
        key: item
        for items in groups.values()
        for kind, key, item in items
        if kind == "VIA"
    }
    visited = set()
    diff = 0
    for row in receipt["list"]:
        require(isinstance(row, list) and len(row) == 9, "走线回读须有九列")
        uid, net, layer, x, y, X, Y, w, locked = row
        require(uid in actual and uid not in visited, "多出或重复的走线回读")
        visited.add(uid)
        d = actual[uid]
        require(
            type(layer) is int
            and type(locked) is bool
            and locked is d["locked"]
            and net == d["netName"]
            and layer == d["layerId"],
            "网络、层或锁定状态不一致",
        )
        for v, k in zip(
            (x, y, X, Y, w), ("startX", "startY", "endX", "endY", "width"), strict=True
        ):
            diff = max(diff, abs(number(v, k) - number(d[k], k)))
            require(diff <= 1e-6, "走线坐标或线宽不一致")
    require(visited == actual.keys(), "缺少指定走线的独立回读")
    links = {}
    for uid, neighbors in receipt["links"]:
        require(
            uid in actual and uid not in links and isinstance(neighbors, list),
            "相邻查询归属不符",
        )
        seen = set()
        for adj, kind, net in neighbors:
            pair = (kind, adj)
            table = {"Line": actual, "Via": vias}.get(kind, {})
            require(
                adj in table
                and pair not in seen
                and not (kind == "Line" and adj == uid)
                and table[adj]["netName"] == net == actual[uid]["netName"],
                "相邻图元不在同网快照内",
            )
            seen.add(pair)
        links[uid] = neighbors
    return {
        "checked": len(visited),
        "max_error_mil": diff,
        "queried": len(links),
        "neighbors": links,
    }


def analyze(
    layout,
    text,
    stack,
    lengths,
    targets,
    *,
    poured_scale=None,
    reference=None,
    line_snapshot=None,
):
    """lengths 为独立 getNetLength 读数。坐标及叠层为 mil，目标网名精确区分大小写。"""
    require(
        isinstance(targets, list)
        and targets
        and all(name(t, "目标网") for t in targets)
        and len(set(targets)) == len(targets),
        "缺少或重复目标网",
    )
    nets = set(targets)
    require(isinstance(lengths, dict) and nets <= lengths.keys(), "指定网络缺长度回读")
    z, groups, pours = _table(text, layout.placed.uuid, stack, nets)
    direct = _verify_lines(groups, line_snapshot)
    pads = defaultdict(dict)
    vias = defaultdict(dict)
    for k, p in layout.placed.pads.items():
        if p["net"] in nets:
            pads[p["net"]][k] = p
    for k, v in layout.drills.items():
        if v["net"] in nets or v["net"] == reference:
            vias[v["net"]][k] = v
    ref = None
    if reference is not None:
        from shapely import STRtree
        from shapely.geometry import Point

        name(reference, "参考网")
        ids = sorted(k for k, row in vias[reference].items() if "owner" not in row)
        require(ids and reference not in nets, "无独立参考网过孔")
        ref = (STRtree([Point(vias[reference][k]["xy"]) for k in ids]), ids)
    result = []
    for net in sorted(nets):
        try:
            result.append(
                _one(
                    layout,
                    z,
                    groups[net],
                    pours,
                    net,
                    pads[net],
                    vias[net],
                    poured_scale,
                    lengths[net],
                    ref,
                )
            )
        except ValueError as ex:
            raise ValueError(f"{net} · {ex}") from ex
    return {
        "unit": "mil",
        "board": layout.placed.uuid,
        "centers": z,
        "reference": reference,
        "sweep_degrees": [4, 2],
        "pad_step": layout.step,
        "uncertainty_mil": layout.uncertainty,
        "records": result,
        "line_check": direct,
        "release": False,
    }
