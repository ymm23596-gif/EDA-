"""核对嘉立创专业版工程库、已放置焊盘与 PAD_NET 三处读回值。

sources 为 lib_Footprint.getDocumentSource(uuid, 'project') 的结果映射。
placements 的每行是 [位号, 封装 UUID, 实例 ID, X, Y, 板面, 角度, 焊盘行]。
焊盘行依次为编号、网络、层、X、Y、角度、外形、图元 ID、孔、金属化、孔偏移 X/Y。
全部尺寸按 mil。只读检查，不改工程，不把几何一致当作可装配结论。
"""

import math
from collections import Counter

from controller import loads
from native_checks import compound, name, number, records, require


def _source(uid, text):
    pads = {}
    vias = {}
    circles = []
    origin = None
    headers = 0
    seen = set()
    lines = name(text, "封装源").rstrip().splitlines()
    for n, line in enumerate(lines):
        header, sep, body = line.partition("||")
        require(sep and (body.endswith("|") or n == len(lines) - 1), "封装源被截断")
        h = loads(header)
        kind = name(h.get("type"), "封装记录类型")
        if not n:
            require(kind == "DOCHEAD", "封装首行无文档头")
        if kind == "RULE_SELECTOR" and body == "|":
            continue
        q = loads(body.removesuffix("|"))
        require(isinstance(q, dict), "封装记录不完整")
        if kind == "DOCHEAD":
            require(
                q.get("docType") == "FOOTPRINT" and q.get("uuid") == uid, "封装来源不符"
            )
            headers += 1
        if kind == "CANVAS":
            require(origin is None, "封装基准重复")
            origin = (
                number(q.get("originX"), "基准 X"),
                number(q.get("originY"), "基准 Y"),
            )
        if kind not in ("PAD", "VIA", "FILL"):
            continue
        ident = name(h.get("id"), "封装图元 ID")
        require(ident not in seen, "封装几何图元重复")
        seen.add(ident)
        if kind == "PAD":
            require(
                type(q.get("layerId")) is int
                and q.get("layerId") in (1, 12)
                and q.get("padType") == "NORMAL"
                and not q.get("specialPad"),
                "不支持该焊盘类型",
            )
            pads[ident] = q
        elif kind == "VIA":
            require(q.get("viaType") == "NORMAL", "不支持该封装过孔")
            vias[ident] = q
        elif q.get("layerId") == 12:
            p = q.get("path")
            if isinstance(p, list) and len(p) == 1:
                p = p[0]
            require(
                q.get("fillStyle") == "SOLID"
                and isinstance(p, list)
                and len(p) == 4
                and p[0] == "CIRCLE",
                "多层填充并非单个圆形，请人工核对",
            )
            require(number(p[3], "圆半径") > 0, "圆孔尺寸无效")
            circles.append((ident, p[1], p[2], p[3] * 2))
    require(
        headers and origin and (pads or vias or circles),
        "工程库缺少文档头、基准或几何数据",
    )
    return origin, pads, vias, circles


def _coords(origin, pose):
    x, y, side, angle = pose
    require(type(side) is int and side in (1, 2), "仅支持正反面元件")
    sign = 1 if side == 1 else -1
    rad = math.radians(number(angle, "角度"))
    c, s = math.cos(rad), math.sin(rad)

    def point(a, b):
        u = number(a, "局部 X") - origin[0]
        v = (number(b, "局部 Y") - origin[1]) * sign
        return (
            number(x, "位置 X") + u * c - v * s,
            number(y, "位置 Y") + u * s + v * c,
        )

    return point, sign


def _polygon(tokens, transform):
    from shapely.geometry import Polygon

    require(
        isinstance(tokens, list)
        and len(tokens) >= 7
        and len(tokens) % 2 == 1
        and tokens[2] == "L",
        "只支持无弧的单轮廓焊盘",
    )
    pts = [transform(*tokens[:2])]
    for i in range(3, len(tokens), 2):
        pts.append(transform(tokens[i], tokens[i + 1]))
    require(math.dist(pts[0], pts[-1]) < 1e-6, "异形焊盘轮廓未闭合")
    poly = Polygon(pts)
    require(poly.is_valid and poly.area > 0, "异形焊盘边界无效")
    return poly


def _dim(d):
    require(number(d, "外形尺寸") > 0, "外形尺寸须为正")
    return d


def _shape(spec, actual, point):
    require(
        isinstance(actual, list) and actual and actual[0] == spec["padType"],
        "焊盘形状不符",
    )
    if actual[0] == "POLYGON":
        require(len(actual) == 2, "异形焊盘轮廓缺失")
        a = _polygon(spec["path"], point)
        b = _polygon(actual[1], lambda x, y: (number(x, "X"), number(y, "Y")))
        require(
            a.symmetric_difference(b).area <= 1e-5 and a.hausdorff_distance(b) <= 1e-6,
            "异形焊盘边界不同",
        )
        return 0
    require(actual[0] in ("RECT", "ELLIPSE", "OVAL"), "不支持的焊盘形状")
    dims = [_dim(spec["width"]), _dim(spec["height"])]
    if actual[0] == "RECT":
        dims.append(number(spec.get("radius", 0), "圆角"))
    require(len(dims) == len(actual) - 1, "焊盘尺寸维度不符")
    _dim(actual[1])
    _dim(actual[2])
    return max(abs(number(v, "尺寸") - d) for v, d in zip(actual[1:], dims))


def _drill(spec, actual):
    if spec is None:
        return actual is None
    typ = spec["holeType"]
    dims = sorted([_dim(spec["width"]), _dim(spec["height"])])
    require(typ in ("ROUND", "SLOT"), "孔型不支持")
    if typ == "ROUND":
        require(dims[0] == dims[1], "圆孔尺寸矛盾")
        dims = dims[:1]
    return (
        isinstance(actual, list)
        and len(actual) == len(dims) + 1
        and actual[0] == typ
        and all(
            abs(a - b) < 1e-6 for a, b in zip(sorted(_dim(d) for d in actual[1:]), dims)
        )
    )


def audit_footprints(pcb_source, placements, sources):
    """比较中心、角度、层、形状、孔与网络。0.05 mil 为读取 0.1 mil 坐标的半个末位。"""
    attrs = {}
    binding = {}
    nets = {}
    components = {}
    for k, uid, q in records(pcb_source):
        if k == "COMPONENT":
            components[uid] = (q["x"], q["y"], q["layerId"], q["angle"])
        if k == "ATTR" and q["key"] in ("Designator", "Footprint"):
            target = attrs if q["key"] == "Designator" else binding
            parent = name(q["parentId"], "属性归属")
            require(parent not in target, "位号或封装属性重复")
            target[parent] = name(q["value"], "位号或封装属性")
        if k == "PAD_NET":
            cid, pin, local = compound(uid, k, 4)
            token = (name(cid, "器件"), name(local, "焊盘"))
            require(
                token not in nets and isinstance(q["padNet"], str),
                "焊盘映射重复或网络无效",
            )
            nets[token] = (name(pin, "脚号"), q["padNet"])
    require(
        components
        and attrs.keys() == components.keys()
        and binding.keys() <= components.keys(),
        "位号或封装归属不全",
    )
    require(len(set(attrs.values())) == len(attrs), "位号重复")
    compiled = {uid: _source(uid, text) for uid, text in sources.items()}
    placements = list(placements)
    seen = set()
    covered = set()
    issues = []
    counters = Counter()
    via_rows = []
    drills = []
    implicit = []
    max_position = max_size = 0
    for ref, uid, cid, x, y, side, angle, pins in placements:
        require(
            uid in compiled and cid not in seen and attrs.get(cid) == ref,
            "实例重复、无库或位号不符",
        )
        require(isinstance(pins, list) and binding.get(cid, uid) == uid, "封装绑定不符")
        if cid not in binding:
            implicit.append(ref)
        seen.add(cid)
        reference = components[cid]
        require(
            reference[2] == side
            and math.dist(reference[:2], (number(x, "X"), number(y, "Y"))) < 1e-6
            and abs(math.remainder(reference[3] - number(angle, "旋转"), 360)) < 1e-6,
            "板上中心或方向变化",
        )
        origin, pads, vias, circles = compiled[uid]
        point, sign = _coords(origin, (x, y, side, angle))
        expected = {cid + i: i for i in pads}
        require(len(expected) == len(pins), "库与画布焊盘数量不同")
        for p in pins:
            require(len(p) == 12 and p[7] in expected, "重复、缺失或意外的焊盘标识")
            i = expected.pop(p[7])
            q = pads[i]
            require(
                p[0] == q["num"] and (p[0], p[1]) == nets.get((cid, i)),
                "位号引脚与网络映射不一致",
            )
            covered.add((cid, i))
            counters["pads"] += 1
            require(
                type(p[2]) is int
                and p[2] == (12 if q["layerId"] == 12 else side)
                and type(p[9]) is bool
                and p[9] is q["plated"],
                "焊盘层或金属化不一致",
            )
            require(
                abs(
                    math.remainder(
                        number(p[5], "方向")
                        - angle
                        - sign * number(q["padAngle"], "局部方向"),
                        360,
                    )
                )
                < 1e-6,
                "焊盘旋转角不符",
            )
            pos = point(q["centerX"], q["centerY"])
            shift = max(abs(number(b, "焊盘中心") - a) for a, b in zip(pos, p[3:5]))
            size = _shape(q["defaultPad"], p[6], point)
            require(
                max(shift, size) <= 0.050001,
                f"{ref}.{p[0]} 焊盘中心或尺寸超出回读舍入范围",
            )
            max_position = max(max_position, shift)
            max_size = max(max_size, size)
            if q.get("hole") is not None:
                counters[q["hole"]["holeType"]] += 1
                require(
                    all(
                        abs(number(p[j], "孔偏移") - number(q[key], "库孔偏移")) < 1e-6
                        for j, key in [(10, "padOffsetX"), (11, "padOffsetY")]
                    ),
                    "孔偏移不符",
                )
            if p[6][0] == "POLYGON":
                counters["polygons"] += 1
            if not _drill(q["hole"], p[8]):
                issues.append(
                    {
                        "ref": ref,
                        "pin": p[0],
                        "id": i,
                        "library": q["hole"],
                        "api": p[8],
                        "xy": pos,
                    }
                )
        for i, q in vias.items():
            link = nets.get((cid, i))
            require(link and link[0] == i, "封装内过孔未独立映射")
            covered.add((cid, i))
            via_rows.append(
                {
                    "ref": ref,
                    "id": i,
                    "xy": point(q["centerX"], q["centerY"]),
                    "net": link[1],
                    "hole": _dim(q["holeDiameter"]),
                    "diameter": _dim(q["viaDiameter"]),
                }
            )
        for i, u, v, d in circles:
            drills.append({"ref": ref, "id": i, "xy": point(u, v), "diameter": d})
    require(seen == components.keys() and covered == nets.keys(), "器件或焊盘映射漏项")
    return {
        "instances": len(seen),
        "libraries": len({row[1] for row in placements}),
        "pad_net": len(covered),
        "counts": dict(counters),
        "max_center_mil": max_position,
        "max_size_mil": max_size,
        "implicit_binding": sorted(implicit),
        "embedded_vias": via_rows,
        "multilayer_circles": drills,
        "drill_conflicts": issues,
        "release": False,
    }
