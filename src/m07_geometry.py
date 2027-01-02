"""按铜层和显式端点重建走线。单位 mm，圆弧方向按数学正角。"""

import math
from collections import defaultdict
from itertools import combinations, pairwise

from shapely import LineString, Point, STRtree, union_all

from m02 import number, text_value
from m05 import positive
from m06_geometry import polygon, xy
from routing_style import defects

MIL = 0.0254
EPS = 1e-7


def segment(t):
    a, b = complex(*xy(t["a"])), complex(*xy(t["b"]))
    chord = b - a
    angle = math.radians(float(number(t.get("angle", 0), "圆弧角", minimum=None)))
    if abs(chord) < EPS or abs(angle) > math.pi:
        raise ValueError("零长度或超过半圆的图元，须拆分")
    positive(t["width"], "线宽")
    if not angle:
        return LineString([t["a"], t["b"]]), abs(chord), None, (chord, -chord)
    center = (a + b) / 2 + 0.5j * chord / math.tan(angle / 2)
    r = abs(a - center)
    steps = max(2, math.ceil(abs(angle) / math.sqrt(0.002 / r)))
    pts = [
        center + (a - center) * complex(math.cos(angle * i / steps), math.sin(angle * i / steps))
        for i in range(steps + 1)
    ]
    pts[0], pts[-1] = a, b
    return (
        LineString([(p.real, p.imag) for p in pts]),
        r * abs(angle),
        r,
        ((a - center) * 1j * angle, -(b - center) * 1j * angle),
    )


def fast(spec):
    return bool(
        spec.get("high_speed")
        or spec.get("controlled")
        or spec.get("pair")
        or spec["kind"] in ("rf", "differential")
    )


def node(layer, point):
    return (layer, *xy(point))


def parallel_run(a, b):
    # 投影到 a 的单位轴，返回有向余弦与重叠长度。
    origin, end = (complex(*p) for p in a.coords)
    u = (end - origin) / a.length
    c, d = ((complex(*p) - origin) / u for p in b.coords)
    cos = (d - c).real / b.length
    overlap = max(0, min(a.length, max(c.real, d.real)) - max(0, min(c.real, d.real)))
    return cos, overlap


def nearby(left, right, radius):
    """只比较可能有间距或耦合关系的图元。"""
    if not right:
        return
    tree = STRtree([item[1] for item in right])
    for i, a in enumerate(left):
        for j in sorted(tree.query(a[1].envelope.buffer(radius))):
            if left is not right or j > i:
                yield a, right[j]


class Geometry:
    def __init__(self, source, issues):
        self.s, self.issues = source, issues
        self.by_layer = defaultdict(list)
        self.vias = []
        self.bga_vias = set()
        self.coupled = defaultdict(float)
        self.layers = source["stack"]["layers"]
        k = source["keepouts"]
        self.board = polygon(k["outline"])
        holes = [
            Point(xy(h["center"])).buffer(h["diameter_mm"] / 2 + k["hole_margin_mm"]) for h in k["holes"]
        ]
        self.forbidden = union_all(
            holes + [polygon(a["polygon"]) for a in k["areas"] if "copper_void_side" not in a]
        )
        self.crystals = [polygon(a["polygon"]) for a in k["areas"] if "copper_void_side" in a]

    def add(self, n, layer, path, width, kind, ends, arc=False):
        spec = self.s["networks"][n]
        if type(layer) != int or not 1 <= layer <= len(self.layers):
            raise ValueError("铜层编号无效")
        rules = self.s["keepouts"]["edge_mm"]
        margin = max(
            rules["default"],
            rules["sensitive"] if spec.get("sensitive") or spec["kind"] == "analog" else 0,
            rules["high_speed"] if fast(spec) else 0,
        )
        copper = path.buffer(width / 2)
        if not self.board.covers(copper) or self.board.boundary.distance(copper) + EPS < margin:
            self.issues.append(f"{n} 板边距离不足")
        if copper.intersects(self.forbidden):
            self.issues.append(f"{n} 侵入孔边或局部禁布区")
        for area in self.crystals:
            if copper.intersects(area):
                allowed = [
                    Point(p[1:]).buffer(width / 2 + EPS)
                    for p in ends
                    if n in self.s["guard_nets"] and area.boundary.distance(Point(p[1:])) < EPS
                ]
                if kind == "via" or not union_all(allowed).covers(copper.intersection(area)):
                    self.issues.append(f"{n} 侵入晶振净空")
        self.by_layer[layer].append((n, path, width, kind, ends, arc))

    def net(self, n, net):
        spec, rules = self.s["networks"][n], self.s["rules"]
        issues = self.issues
        pins = {(r, p) for r, pins in self.s["pin_nets"].items() for p, v in pins.items() if v == n}
        pads, adj, rays = {}, defaultdict(set), defaultdict(list)
        widths, total = set(), 0
        parent = {}

        def root(k):
            parent.setdefault(k, k)
            while parent[k] != k:
                parent[k] = parent[parent[k]]
                k = parent[k]
            return k

        def link(a, b, parallel=False):
            if root(a) == root(b) and not parallel:
                issues.append(f"{n} 自环或重复走线")
            parent[root(a)] = root(b)
            adj[a].add(b)
            adj[b].add(a)

        for p in net["pads"]:
            ref, pin = p["ref"], p["pin"]
            k = node(p["layer"], p["xy"])
            if k in pads or (ref, pin) not in pins:
                raise ValueError(f"{n} 焊盘坐标重复或引脚不符")
            pins.remove((ref, pin))
            part = self.s["parts"][ref]
            anchor = part.get("pads", {}).get(pin)
            if anchor is not None and xy(anchor) != k[1:]:
                issues.append(f"{n} 焊盘偏离 M06")
            pads[k] = p
            root(k)
            self.add(n, k[0], Point(k[1:]), positive(p["width"], "盘宽"), "pad", {k})
        straight, curves, via_nodes = [], [], set()
        for t in net["tracks"]:
            layer = t["layer"]
            a, b = [node(layer, t[key]) for key in ("a", "b")]
            path, length, radius, dirs = segment(t)
            w = t["width"]
            row = [layer, *a[1:], *b[1:], w]
            if radius is None:
                straight.append(row)
            else:
                curves.append([*row, float(t["angle"])])
            neck = t.get("neck")
            if neck:
                ref = neck["ref"]
                part = self.s["parts"][ref]
                target = next((pads[k] for k in (a, b) if k in pads and pads[k]["ref"] == ref), None)
                valid = (
                    target
                    and text_value(neck.get("ref_doc"))
                    and radius is None
                    and length <= 2 * target["width"] + EPS
                    and not fast(spec)
                )
                if part.get("bga"):
                    valid = (
                        valid
                        and 4 * MIL - EPS <= w <= 6 * MIL + EPS
                        and 15 <= neck["taper_deg"] <= 30
                        and neck["pad_via_gap_mm"] >= 8 * MIL - EPS
                    )
                elif part["role"] != "connector":
                    valid = False
                if not valid:
                    issues.append(f"{n} 扇出颈线缺依据或超限")
            else:
                widths.add(w)
            total += length
            link(a, b)
            self.add(n, layer, path, w, "track", {a, b}, radius is not None)
            rule = rules["impedance"].get(n)
            if (
                w < rules["trace_mm"]
                or (rule and abs(w - rule["width_mm"]) > EPS)
                or self.layers[layer - 1]["role"] != "SIG"
                and spec["kind"] not in ("ground", "power")
            ):
                issues.append(f"{n} 违反 M05 线宽")
            if radius is not None:
                if radius <= 3 * w + EPS:
                    issues.append(f"{n} 弧半径不足")
            elif (
                min(abs(dirs[0].real), abs(dirs[0].imag), abs(abs(dirs[0].real) - abs(dirs[0].imag)))
                > EPS
            ):
                issues.append(f"{n} 非 45 度栅格")
            for k, d in zip((a, b), dirs):
                rays[k].append(d / abs(d))
                if k in pads:
                    pad = pads[k]
                    if w > pad["width"] + EPS:
                        issues.append(f"{n} 出线宽于焊盘")
                    if self.s["parts"][pad["ref"]]["role"] == "connector" and (
                        radius is not None or min(abs(d.real), abs(d.imag)) > EPS
                    ):
                        issues.append(f"{n} 连接器非中心正交出线")
                    if pad.get("long_side") and length - pad["width"] / 2 < 6 * MIL - EPS:
                        issues.append(f"{n} 长边出线不足 6mil")
            if a in pads and b in pads and pads[a]["ref"] == pads[b]["ref"]:
                issues.append(f"{n} 同器件同网焊盘直连待拆分")
        if len(widths) > 1 or (net["tracks"] and not widths):
            issues.append(f"{n} 线宽突变")
        planar = {k: root(k) for k in parent}
        banks = {}
        for v in net["vias"]:
            lo, hi = v["span"]
            if not 1 <= lo < hi <= len(self.layers):
                raise ValueError("过孔跨度无效")
            typ = v["kind"]
            d, hole = positive(v["pad_mm"], "过孔外径"), positive(v["drill_mm"], "孔径")
            if not any(
                all(v[k] == row[k] for k in ("kind", "pad_mm", "drill_mm")) for row in self.s["vias"]
            ):
                issues.append(f"{n} 未登记过孔")
            # 仅对经过 S3 坐标复核且板厂明确批准的 HDI 扇出采用 M05 专用环宽。
            qualified = (typ != "PTH" and text_value(self.s["factory"].get("exceptions", {}).get("ring_mm"))
                         and (n, tuple(v["xy"]), lo, hi) in self.bga_vias)
            ring_limit = rules["ring_mm"] if qualified else max(0.15, rules["ring_mm"])
            if (d - hole) / 2 + EPS < ring_limit or hole < self.s["factory"][
                "min_drill_mm"
            ][typ]:
                issues.append(f"{n} 孔径或环宽不合格")
            if typ == "PTH" and (lo, hi) != (1, len(self.layers)):
                issues.append(f"{n} 通孔未贯穿")
            center = Point(xy(v["xy"]))
            self.vias.append((n, v, center))
            touched = []
            for i in range(lo, hi + 1):
                k = node(i, v["xy"])
                self.add(n, i, center, d, "via", {k})
                if k in pads or k in rays:
                    via_nodes.add(k)
                    touched.append(k)
            if len(touched) < 2:
                issues.append(f"{n} 悬空过孔")
            # 已审查均流的并联孔组仅合并同一对铜区，普通走线环仍拒绝。
            for a, b in pairwise(touched):
                parallel = False
                if spec["kind"] in ("power", "ground") and text_value(v.get("bank")):
                    key = (v["bank"], a[0], b[0])
                    if key in banks:
                        c, d = banks[key]
                        parallel = (
                            planar[a] == planar[c]
                            and planar[b] == planar[d]
                            and text_value(net["load"].get("sharing_ref"))
                        )
                    banks[key] = a, b
                link(a, b, parallel)

        connected = bool(pads) and not pins and len({root(k) for k in pads}) == 1
        if not connected:
            issues.append(f"{n} 网表未布通或缺焊盘")
        components = {root(k) for k in pads}
        if any(root(k) not in components for k in adj):
            issues.append(f"{n} 悬空走线")
        for k, neighbours in adj.items():
            if len(neighbours) == 1 and k not in pads:
                issues.append(f"{n} STUB 桩线")
            if len(neighbours) > 2 and (fast(spec) or spec["kind"] in ("clock", "crystal")):
                issues.append(f"{n} 关键线 T 形分支")
            for a, b in combinations(rays[k], 2):
                dot = (a * b.conjugate()).real
                if dot > EPS or (
                    len(neighbours) == 2 and (dot >= -EPS or (fast(spec) and dot > -1 + EPS))
                ):
                    issues.append(f"{n} 直角、锐角或高速转角不相切")
        for issue in defects(n, straight, curves, terminals=set(pads) | via_nodes):
            issues.append(f"{n} L{issue['layer']} ({issue['x']},{issue['y']}) {issue['problem']}")
        return connected, total

    def spacing(self, routes):
        max_width = max((item[2] for items in self.by_layer.values() for item in items), default=0)
        radius = max_width * 10 + max(
            [self.s["rules"]["space_mm"]]
            + [v.get("spacing_mm", 0) * 1.1 for v in self.s["rules"]["impedance"].values()]
        )
        for layer, items in self.by_layer.items():
            for a, b in nearby(items, items, radius):
                n, p, w, kind, ends, arc = a
                m, q, v, other, tips, bend = b
                distance = p.distance(q)
                if n == m:
                    if not ends & tips and distance < (w + v) / 2 - EPS:
                        self.issues.append(f"{n} 同层意外相接，须拆分交点或消除自环")
                    continue
                gap = distance - (w + v) / 2
                if gap + EPS < self.s["rules"]["space_mm"]:
                    self.issues.append(f"{n}/{m} 异网短接或净距不足")
                if kind != "track" or other != "track" or arc or bend:
                    continue
                cos, overlap = parallel_run(p, q)
                sa, sb = (self.s["networks"][i] for i in (n, m))
                if abs(cos) < 1 - EPS or overlap <= EPS:
                    continue
                if sa.get("pair") == m:
                    spacing = self.s["rules"]["impedance"][n]["spacing_mm"]
                    if cos < 0 or abs(gap - spacing) > 0.1 * spacing + EPS:
                        self.issues.append(f"{n}/{m} 差分方向或等距超限")
                    else:
                        self.coupled[tuple(sorted([n, m]))] += overlap
                else:
                    mult = max(
                        max(
                            4 if s.get("sensitive") or s["kind"] == "analog" else 3,
                            s.get("parallel_w", 3),
                        )
                        for s in (sa, sb)
                    )
                    if distance + EPS < mult * max(w, v):
                        self.issues.append(f"{n}/{m} 平行间距小于 {mult}W")
            for a, b in nearby(items, self.by_layer.get(layer + 1, []), radius):
                n, p, w, kind, _, arc = a
                m, q, v, other, _, bend = b
                if (
                    kind != "track"
                    or arc
                    or other != "track"
                    or bend
                    or m == n
                    or p.distance(q) > 3 * max(w, v)
                ):
                    continue
                if abs(parallel_run(p, q)[0]) > EPS and not text_value(routes[n].get("isolation_ref")):
                    self.issues.append(f"{n}/{m} 相邻层非正交且无隔离记录")
        for (_, a, p), (_, b, q) in combinations(self.vias, 2):
            if p.distance(q) + EPS < max(
                1, (a["pad_mm"] + b["pad_mm"]) / 2 + self.s["rules"]["trace_mm"]
            ):
                self.issues.append("过孔中心距或孔间通道不足")
