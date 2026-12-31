"""从同版工程库恢复实放焊盘和独立钢网图形，输出几何证据。输入坐标均为 mil。"""

import math
from collections import defaultdict
from dataclasses import dataclass

from controller import loads
from native_checks import name, number, require
from placed_copper import _equal
from plane_projection import _points


def footprint(uid, source):
    """只解析所需图元，保留工程库原点，拒绝截断、重复和跨库引用。"""
    data = {t: {} for t in ("PAD", "FILL", "VIA", "CANVAS")}
    head = False
    lines = name(source, "封装源码").strip().splitlines()
    for index, ln in enumerate(lines, 1):
        if not ln.strip():
            continue
        h, sep, b = ln.partition("||")
        require(sep and (b.endswith("|") or index == len(lines)), "封装行不完整")
        item = loads(h)
        require(isinstance(item, dict), "无效的封装记录头")
        kind, key = item["type"], item.get("id")
        payload = b.removesuffix("|")
        if not payload and kind == "RULE_SELECTOR":
            continue
        body = loads(payload)
        require(isinstance(body, dict), "无效的封装记录")
        if kind == "DOCHEAD":
            doc = body
            require(
                doc.get("docType") == "FOOTPRINT" and doc["uuid"] == uid,
                "工程库 UUID 不符",
            )
            head = True
        elif kind in data:
            require(head and key not in data[kind], "封装缺少文档头或图元重复")
            if kind != "CANVAS":
                name(key, "封装图元 ID")
            data[kind][key] = body
        elif kind in ("POLY", "LINE", "ARC", "STRING", "REGION"):
            require(
                body.get("layerId") not in (7, 8), "封装含非 FILL 的助焊层，需另查开口"
            )
    require(head and len(data["CANVAS"]) == 1, "封装原点不明")
    c = next(iter(data.pop("CANVAS").values()))
    data["origin"] = tuple(number(c["origin" + k], "原点") for k in "XY")
    return data


def affine(component, origin):
    """原点归零，底层先以局部 X 轴为镜像轴，再按实放角度旋转。"""
    _, _, _, x, y, layer, angle, _ = component
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    sign = 1 if layer == 1 else -1
    a, b, d, e = c, -sign * s, s, sign * c
    ox, oy = origin
    return [a, b, d, e, x - a * ox - b * oy, y - d * ox - e * oy]


def _xy(raw, mat):
    a, b, d, e, x, y = mat
    u, v = [number(raw[k], "封装坐标") for k in ("centerX", "centerY")]
    return a * u + b * v + x, d * u + e * v + y


def _polygon(path, step):
    from shapely.geometry import Polygon

    pts = _points(path, 1, step)
    require(len(pts) >= 4 and math.dist(pts[0], pts[-1]) < 1e-5, "轮廓未闭合")
    pts[-1] = pts[0]
    q = Polygon(pts)
    require(q.is_valid and q.area > 0, "无效或自交轮廓")
    return q


def _land(raw, pad, mat, step):
    from shapely.affinity import affine_transform, rotate
    from shapely.geometry import LineString, Point, box

    x, y = _xy(raw, mat)
    for a, b in zip((x, y), pad["xy"]):
        _equal(a, b, "实放中心", 0.050001)
    shape = raw["defaultPad"]
    kind = shape["padType"]
    target = pad["shape"]
    require(
        target and kind == target[0] and not raw.get("specialPad"),
        "形状不符或存在特殊层",
    )
    if kind == "POLYGON":
        require(len(target) == 2, "多边形元数据异常")
        geo = affine_transform(_polygon(shape["path"], step), mat)
        observed = _polygon(target[1], step)
        require(geo.hausdorff_distance(observed) < 0.101, "多边形轮廓与回读不符")
        return observed, False
    require(
        kind in ("RECT", "ELLIPSE", "OVAL")
        and len(target) == (4 if kind == "RECT" else 3),
        "尚未建模的焊盘",
    )
    w, h = (number(shape[k], "焊盘尺寸") for k in ("width", "height"))
    require(min(w, h) > 0, "空焊盘")
    _equal(w, target[1], "实放宽度", 0.050001)
    _equal(h, target[2], "实放高度", 0.050001)
    bound = False
    segs = math.ceil(90 / step)
    if kind == "RECT":
        radius = shape.get("radius", 0)
        _equal(radius, target[3], "圆角")
        require(radius >= 0, "圆角为负")
        # 非零圆角先用外接矩形圈定候选，禁止按完整矩形声称孔口在盘内。
        bound = radius > 0
        area = box(x - w / 2, y - h / 2, x + w / 2, y + h / 2)
    elif w == h:
        area = Point(x, y).buffer(w / 2, quad_segs=segs)
    else:
        require(kind == "OVAL", "暂不支持非圆椭圆")
        u, v = max((w - h) / 2, 0), max((h - w) / 2, 0)
        area = LineString([(x - u, y - v), (x + u, y + v)]).buffer(
            min(w, h) / 2, quad_segs=segs
        )
    return rotate(area, pad["angle"], origin=(x, y)), bound


@dataclass
class Layout:
    placed: object
    lands: dict
    apertures: dict
    drills: dict
    bounds: set
    step: float
    uncertainty: float


def construct(placed, sources, *, step=1.0, uncertainty=0.15):
    from shapely.affinity import affine_transform

    require(
        0.1 <= number(step, "角步长") <= 2 and number(uncertainty, "误差带") > 0,
        "几何精度范围无效",
    )
    require(
        {r[1] for r in placed.components.values()} == sources.keys(), "工程库集合不完整"
    )
    libs = {key: footprint(key, raw) for key, raw in sources.items()}
    lands, bounds, apertures, drills = {}, set(), defaultdict(dict), {}
    for cid, row in placed.components.items():
        lib = libs[row[1]]
        mat = affine(row, lib["origin"])
        sign = 1 if row[5] == 1 else -1
        for key, raw in lib["PAD"].items():
            pid = cid + key
            require(pid in placed.pads and pid not in lands, "封装焊盘与实放数量不符")
            p = placed.pads[pid]
            require(
                type(raw["layerId"]) is int and raw["layerId"] in (1, 12),
                "不支持跨面或内层封装焊盘",
            )
            layer = row[5] if raw["layerId"] == 1 else raw["layerId"]
            require(
                p["owner"] == cid
                and p["local"] == key
                and p["pin"] == raw["num"]
                and p["layer"] == layer,
                "焊盘位号或层次不符",
            )
            angle = row[6] + sign * number(raw["padAngle"], "局部旋转")
            _equal((p["angle"] - angle + 180) % 360, 180, "焊盘方向")
            offset = math.hypot(
                *(
                    number(raw.get(k, 0), "焊盘偏移")
                    for k in ("padOffsetX", "padOffsetY")
                )
            )
            require(offset + 0.001 <= uncertainty, "局部偏移超出误差带")
            if layer == 12:
                require(
                    raw.get("hole") and p["hole"] and raw.get("plated") == p["plated"],
                    "多层焊盘孔属性待核",
                )
                hole = raw["hole"]
                if hole.get("holeType") == "ROUND" or p["hole"][0] == "ROUND":
                    require(
                        hole["holeType"] == p["hole"][0] == "ROUND"
                        and len(p["hole"]) == 2,
                        "通孔形状不一致",
                    )
                    for key in ("width", "height"):
                        _equal(hole[key], p["hole"][1], "圆孔直径", 0.0001)
            else:
                require(
                    raw.get("hole") is None
                    and (not p["hole"] or p["shape"][0] == "POLYGON"),
                    "单层意外孔属性",
                )
            lands[pid], bound = _land(raw, p, mat, step)
            if bound:
                bounds.add(pid)
        for key, raw in lib["VIA"].items():
            vid = cid + key
            require(
                vid in placed.vias and vid not in drills and raw["viaType"] == "NORMAL",
                "封装内过孔标识冲突",
            )
            via = placed.vias[vid]
            require(
                via.get("owner") == cid and via["local"] == key, "封装内过孔归属不符"
            )
            center = _xy(raw, mat)
            require(math.dist(center, via["xy"]) <= 0.001, "封装内过孔坐标偏移")
            hole, outer = raw["holeDiameter"], raw["viaDiameter"]
            _equal(via["hole"], hole, "封装孔径", 0.050001)
            _equal(via["outer"], outer, "封装外径", 0.050001)
            require(0 < hole <= outer, "封装过孔尺寸不符")
            drills[vid] = {**via, "hole": hole, "outer": outer}
        for key, d in lib["FILL"].items():
            if d["layerId"] not in (7, 8):
                continue
            require(
                d["fillStyle"] == "SOLID"
                and len(d["path"]) == 1
                and not d.get("isBridgingCopper"),
                "助焊层复合图形需单独检查",
            )
            # 只取名义轮廓，不推断工厂钢网补偿或开窗笔宽的生产解释。
            geo = affine_transform(_polygon(d["path"][0], step), mat)
            side = row[5] if d["layerId"] == 7 else 3 - row[5]
            apertures[(cid, side)][key] = geo
    require(
        lands.keys() == placed.pads.keys()
        and drills.keys() == {i for i, v in placed.vias.items() if "owner" in v},
        "封装回读缺项",
    )
    drills.update({i: v for i, v in placed.vias.items() if "owner" not in v})
    return Layout(placed, lands, dict(apertures), drills, bounds, step, uncertainty)
