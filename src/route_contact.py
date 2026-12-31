"""同一网络的名义铜箔接触图。先扣钻孔，再拆连通片，只合并有面积的接触。"""

import math
from collections import defaultdict
from dataclasses import dataclass

from native_checks import number, require


@dataclass(frozen=True)
class Piece:
    key: tuple
    layer: int
    shape: object


def _polygons(shape):
    if shape.is_empty or shape.area <= 1e-9:
        return
    if shape.geom_type == "Polygon":
        yield shape
    elif hasattr(shape, "geoms"):
        for item in shape.geoms:
            yield from _polygons(item)


def _fragments(pieces, bores, erosion):
    """同一图元被钻孔截成两段时，绝不靠原图元 ID 接回。"""
    from shapely import STRtree
    from shapely.ops import unary_union

    tree = STRtree(list(bores.values()))
    for hole in bores.values():
        require(
            len(tree.query(hole, predicate="intersects")) == 1,
            "钻孔相交，不能推断连续孔壁",
        )
    groups = defaultdict(list)
    gone = []
    for piece in pieces:
        region = piece.shape
        require(region.is_valid and region.area > 0, "原始铜形无效")
        near = tree.query(region, predicate="intersects")
        if len(near):
            region = region.difference(unary_union(tree.geometries.take(near)))
        if erosion:
            region = region.buffer(-erosion)
        frags = list(_polygons(region))
        if not frags:
            gone.append([*piece.key, piece.layer])
        for part in frags:
            groups[piece.layer].append((piece.key, part))
    return groups, gone


def _components(groups, bores):
    from shapely import STRtree

    roots = []
    ends = defaultdict(list)
    wet = defaultdict(set)
    active = defaultdict(set)

    def find(i):
        while i != roots[i]:
            roots[i] = roots[roots[i]]
            i = roots[i]
        return i

    def merge(i, j):
        roots[find(i)] = find(j)

    for layer, parts in groups.items():
        start = len(roots)
        tree = STRtree([region for _, region in parts])
        for idx, (key, shape) in enumerate(parts):
            here = start + idx
            roots.append(here)
            if key in bores:
                require(layer not in wet[key], "孔环破碎，无法用单一孔壁跨层")
                wet[key].add(layer)
                if ends[key]:
                    merge(here, ends[key][0])
            ends[key].append(here)
            for j in tree.query(shape, predicate="intersects"):
                if j >= idx:
                    continue
                other, target = parts[j]
                if shape.intersection(target).area <= 1e-9:
                    continue
                merge(here, start + int(j))
                for node in (key, other):
                    if node in bores and key != other:
                        active[node].add(layer)

    labels = {key: sorted({find(i) for i in values}) for key, values in ends.items()}
    return {find(i) for i in range(len(roots))}, labels, active, wet


def solve(pieces, bores, pads, z, *, erosion=0):
    """bores 为镀通孔图元键到孔口形状的映射。z 按叠层顺序给出铜层中心位置。"""
    require(number(erosion, "边界收缩量") >= 0, "负收缩会制造虚假接触")
    require(len(pads) >= 2 and len(set(pads)) == len(pads), "至少需要两个不同实体焊盘")
    require(
        len(z) >= 2
        and all(type(k) is int for k in z)
        and all(
            number(b, "层深") > number(a, "层深")
            for a, b in zip(list(z.values()), list(z.values())[1:])
        ),
        "层深表不完整",
    )
    observed = defaultdict(dict)
    for p in pieces:
        require(p.layer in z and p.layer not in observed[p.key], "未知层或重复图元")
        observed[p.key][p.layer] = p.shape
    require(
        set(pads) <= observed.keys() and bores.keys() <= observed.keys(),
        "缺少焊盘或孔环",
    )
    for key, hole in bores.items():
        require(
            hole.is_valid
            and hole.area > 0
            and observed[key].keys() == z.keys()
            and all(g.contains_properly(hole) for g in observed[key].values()),
            "钻孔未在每层留有完整铜环",
        )
    for key, items in observed.items():
        require(key in bores or len(items) == 1, "非金属孔不可跨层")
    groups, gone = _fragments(pieces, bores, erosion)
    groups_seen, labels, active, wet = _components(groups, bores)
    connected = [labels.get(k, []) for k in pads]
    span = []
    for key in sorted(bores):
        touch = sorted(active[key], key=z.get)
        info = {
            "key": list(key),
            "layers": touch,
            "ring_complete": wet[key] == z.keys(),
        }
        if len(touch) == 2 and info["ring_complete"]:
            # 中心层差值仅用于筛选，不含器件引脚、镀层补偿与背钻工艺。
            a, b = map(z.get, touch)
            info.update(
                travel_mil=round(b - a, 6),
                outer_reach_mil=[
                    round(a - min(z.values()), 6),
                    round(max(z.values()) - b, 6),
                ],
            )
        span.append(info)
    touched = {k for key in pads for k in labels.get(key, [])}
    return {
        "pad_path": len(touched) == 1 and all(len(c) == 1 for c in connected),
        "components": len(groups_seen),
        "floating_components": len(groups_seen - touched),
        "pad_groups": connected,
        "vanished": gone,
        "barrels": span,
        "shrink_mil": erosion,
        "release": False,
    }


def centers(stack):
    depth = 0
    z = {}
    for uid, kind, t, *_ in stack:
        require(type(uid) is int and number(t, "层厚") >= 0, "叠层格式异常")
        if kind == "copper":
            require(uid not in z and t > 0, "铜层重复或空层")
            z[uid] = round(depth + t / 2, 8)
        depth = math.fsum((depth, t))
    require(
        len(z) >= 2 and next(iter(z)) == 1 and next(reversed(z)) == 2, "缺少顶底铜层"
    )
    return z
