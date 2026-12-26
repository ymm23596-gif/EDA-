"""对官方只读快照做指定网络的铜区接触筛查。无写图、合网或放行操作。"""

import json
import math
import re
from collections import defaultdict

from shapely.affinity import rotate
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union


def via_inventory(rows, api, owners):
    """只有封装 ID 前缀唯一匹配时才提示归属。保留未识别、缺失和属性变化。"""
    raw = {}
    for kind, uid, v in rows:
        if kind == "VIA":
            if not uid or uid in raw:
                raise ValueError("源过孔 ID 异常")
            raw[uid] = v
    seen = set()
    embedded = []
    unknown = []
    changed = []
    for uid, net, x, y, h, d, typ in api:
        if not all(math.isfinite(a) for a in (x, y, h, d)):
            raise ValueError("无效尺寸")
        if not uid or uid in seen:
            raise ValueError("重复或空过孔 ID")
        seen.add(uid)
        if uid in raw:
            r = raw[uid]
            if (
                r["netName"] != net
                or typ != 0
                or r["viaType"] != "NORMAL"
                or any(
                    abs(a - r[k]) > 0.001
                    for a, k in zip(
                        (x, y, h, d),
                        ("centerX", "centerY", "holeDiameter", "viaDiameter"),
                    )
                )
            ):
                changed.append(uid)
            continue
        match = [
            v
            for k, v in owners.items()
            if k and uid.startswith(k) and re.fullmatch(r"e[0-9]+", uid[len(k) :])
        ]
        if len(match) != 1:
            unknown.append(uid)
        else:
            embedded.append(
                {
                    "ref": match[0],
                    "id": uid,
                    "net": net,
                    "x": x,
                    "y": y,
                    "hole": h,
                    "diameter": d,
                }
            )
    return {
        "board": len(raw),
        "api": len(seen),
        "embedded": embedded,
        "unknown": unknown,
        "missing": sorted(raw.keys() - seen),
        "changed": changed,
    }


def contour(tokens, scale):
    """只取弦多边形。对不大于半圆的弧，把弦两侧弓高范围排除。"""
    points = []
    masks = []
    i = 0
    while i < len(tokens):
        mode = tokens[i]
        if mode == "L":
            i += 1
        if mode == "ARC":
            a = abs(tokens[i + 1])
            i += 2
            if not 0 < a <= 180:
                raise ValueError("弧角范围")
        elif isinstance(mode, str) and mode != "L":
            raise ValueError("未知路径命令")
        xy = (tokens[i] * scale, tokens[i + 1] * scale)
        i += 2
        if not all(math.isfinite(c) for c in xy):
            raise ValueError("无效坐标")
        if mode == "ARC":
            chord = math.dist(points[-1], xy)
            if not chord:
                raise ValueError("未知弧半径")
            masks.append(
                LineString([points[-1], xy]).buffer(
                    chord * math.tan(math.radians(a / 4)) / 2, cap_style=3
                )
            )
        points.append(xy)
    return points, masks


def solid(paths, scale):
    outer, cut = contour(paths[0], scale)
    data = Polygon(outer)
    if not data.is_valid or not data.area:
        raise ValueError("外轮廓异常")
    for hole in paths[1:]:
        coords, arcs = contour(hole, scale)
        cut.extend(arcs)
        if len(set(coords)) >= 3:
            poly = Polygon(coords)
            if not poly.is_valid:
                raise ValueError("内轮廓异常")
            cut.append(poly)
        elif not arcs:
            raise ValueError("内孔异常")
    return data.difference(unary_union(cut))


def contacts(rows, pads, expected, names, *, poured_scale=None):
    """expected 为位号.脚号到原始 PCB 网名的独立映射。调用者显式指定大小写候选。单位 mil。"""
    rows = list(rows)
    if (
        not names
        or any(not n for n in names)
        or len({n.casefold() for n in names}) != 1
        or not expected
        or set(expected.values()) - set(names)
    ):
        raise ValueError("只允许一组明确指定的候选和非空端点")
    nodes = []
    gaps = []
    seen = set()
    ends = set()

    def add(uid, net, layer, shape, end=None):
        if not uid or uid in seen:
            raise ValueError("重复图元")
        seen.add(uid)
        # 收缩抵御 API 焊盘中心/尺寸的 0.1 mil 显示量化，纯相切不算接触
        core = shape.buffer(-0.15)
        if core.is_empty or not core.is_valid or core.geom_type != "Polygon":
            gaps.append(uid)
            return
        nodes.append((uid, net, layer, core, end))

    for ref, items in pads.items():
        for pin, net, layer, x, y, angle, shape, pid in items:
            key = f"{ref}.{pin}"
            if net not in names:
                continue
            if expected.get(key) != net:
                gaps.append(key)
            if key in ends:
                gaps.append("重复逻辑端点 " + key)
            ends.add(key)
            if layer not in [1, 2] or shape[0] != "RECT" or any(shape[3:]):
                gaps.append(key)
                continue
            w, h = shape[1] / 2, shape[2] / 2
            add(
                "pad/" + ref + "/" + pid,
                net,
                layer,
                rotate(box(x - w, y - h, x + w, y + h), angle, origin=(x, y)),
                key,
            )
    gaps.extend(sorted(expected.keys() - ends))
    fills = {json.loads(uid)[1]: r for kind, uid, r in rows if kind == "POURED"}
    for kind, uid, r in rows:
        net = r.get("netName")
        if net not in names:
            continue
        layer = r.get("layerId")
        if kind == "LINE":
            region = LineString(
                [(r["startX"], r["startY"]), (r["endX"], r["endY"])]
            ).buffer(r["width"] / 2)
        elif (
            kind == "VIA"
            and r["viaType"] == "NORMAL"
            and not r.get("unusedInnerLayers")
            and 0 < r["holeDiameter"] < r["viaDiameter"]
        ):
            c = Point(r["centerX"], r["centerY"])
            region = c.buffer(r["viaDiameter"] / 2).difference(
                c.buffer(r["holeDiameter"] / 2)
            )
            layer = None
        elif kind == "FILL" and r["fillStyle"] == "SOLID":
            region = solid(r["path"], 1)
        elif kind == "POUR" and poured_scale and uid in fills:
            bounds = solid(r["path"], 1).buffer(0.25)
            for i, piece in enumerate(fills[uid]["pourFill"]):
                if not piece["fill"] or piece["strokeWidth"] != 0:
                    gaps.append(uid)
                    continue
                region = solid(piece["path"], poured_scale)
                if (
                    layer is None
                    or not bounds.covers(region)
                    or region.area < 0.001 * bounds.area
                ):
                    gaps.append(uid)
                    continue
                add(uid + "/" + str(i), net, layer, region)
            continue
        else:
            gaps.append(uid)
            continue
        if layer is None and kind != "VIA":
            raise ValueError("缺失层")
        add(uid, net, layer, region)

    def groups(strict):
        parents = list(range(len(nodes)))

        def find(n):
            while n != parents[n]:
                n = parents[n]
            return n

        links = []
        for i, (uid, net, lid, geom, _) in enumerate(nodes):
            for j, (other, label, level, obj, _) in enumerate(nodes[:i]):
                if (strict and label != net) or (
                    level is not None and lid is not None and lid != level
                ):
                    continue
                if (
                    find(i) != find(j)
                    and geom.intersects(obj)
                    and geom.intersection(obj).area > 0.01
                ):
                    parents[find(i)] = find(j)
                    links.append((uid, other))
        parts = defaultdict(list)
        for i, node in enumerate(nodes):
            if node[-1]:
                parts[find(i)].append(node[-1])
        return sorted(sorted(p) for p in parts.values()), links

    exact, _ = groups(True)
    trial, links = groups(False)
    return {
        "expected": len(expected),
        "observed": len(ends),
        "objects": len(nodes),
        "excluded": sorted(set(gaps)),
        "exact": exact,
        "trial": trial,
        "edges": links,
        "geometric_path": not gaps and trial == [sorted(expected)],
        "release": False,
    }
