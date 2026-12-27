"""只读投影相邻参考层的实际覆铜结果。只评估中心线下方的几何覆盖，不作电气判定。"""

import math

from native_checks import number, require


def _points(path, scale, step):
    require(isinstance(path, (list, tuple)) and len(path) >= 4, "路径格式错误")
    i = 0

    def point():
        nonlocal i
        require(i + 1 < len(path), "坐标不成对")
        x, y = number(path[i], "X") * scale, number(path[i + 1], "Y") * scale
        i += 2
        return number(x, "换算 X"), number(y, "换算 Y")

    out = [point()]
    linear = False
    while i < len(path):
        op = path[i]
        if op == "ARC":
            i += 1
            require(i < len(path), "缺少弧角")
            a = number(path[i], "弧角")
            require(0 < abs(a) < 360, "无效弧角")
            i += 1
            x, y = out[-1]
            X, Y = end = point()
            require(end != out[-1], "零长弧")
            rot = math.radians(a)
            fac = 2 * math.tan(rot / 2)
            require(fac != 0, "弧角精度不足")
            cx = number((x + X) / 2 - (Y - y) / fac, "圆心 X")
            cy = number((y + Y) / 2 + (X - x) / fac, "圆心 Y")
            steps = max(2, math.ceil(abs(a) / step))
            for j in range(1, steps):
                th = rot * j / steps
                c, s = math.cos(th), math.sin(th)
                out.append(
                    (
                        number(cx + (x - cx) * c - (y - cy) * s, "弧 X"),
                        number(cy + (x - cx) * s + (y - cy) * c, "弧 Y"),
                    )
                )
            out.append(end)
            linear = False
        else:
            if op == "L":
                i += 1
                linear = True
            require(linear, "路径只支持 L 和 ARC，弧后须显式 L")
            out.append(point())
    return out


def geometry(fills, *, scale, step=1.0):
    """输入同一覆铜对象的 pourFill。scale 指源坐标单位换算成 mil 的倍数。"""
    from shapely.geometry import LineString, Polygon
    from shapely.ops import unary_union

    require(
        number(scale, "单位换算") > 0 and 0.1 <= number(step, "角步进") <= 5,
        "比例或弧步进不支持",
    )
    solids, strokes = [], []
    require(isinstance(fills, list) and fills, "未取得已重建覆铜")
    for row in fills:
        require(
            isinstance(row, dict) and type(row.get("fill")) is bool, "覆铜子项不明确"
        )
        paths = row.get("path")
        require(isinstance(paths, list) and paths, "未取得覆铜轮廓")
        w = number(row.get("strokeWidth"), "描边宽度") * scale
        if row["fill"]:
            require(w == 0, "不支持有边宽的实体轮廓")
            rings = []
            for tokens in paths:
                pts = _points(tokens, scale, step)
                require(
                    len(pts) >= 4 and math.dist(pts[0], pts[-1]) <= 1e-6,
                    "实体轮廓未闭合",
                )
                pts[-1] = pts[0]
                rings.append(pts)
            part = Polygon(rings[0], rings[1:])
            require(part.is_valid and part.area > 0, "覆铜边界无效或孔洞不在实体内")
            solids.append(part)
        else:
            require(w > 0, "空描边")
            for tokens in paths:
                line = LineString(_points(tokens, scale, step))
                require(line.is_valid and line.length > 0, "描边路径无效")
                strokes.append(line.buffer(w / 2, quad_segs=math.ceil(90 / step)))
    require(solids, "缺少参考面实体")
    return unary_union(solids), unary_union(strokes)


def _pieces(shape):
    if shape.is_empty:
        return []
    if shape.geom_type == "LineString":
        return [list(map(list, shape.coords))]
    if shape.geom_type in {"Point", "MultiPoint"}:
        return []
    require(
        shape.geom_type in {"MultiLineString", "GeometryCollection"}, "投影结果异常"
    )
    return [row for part in shape.geoms for row in _pieces(part)]


def project(route, layer, plane, *, terminals=()):
    """terminals 仅分列确实落在所查线端的反焊盘圆，保留原始数据和每条未覆盖片段。"""
    from shapely.geometry import Point
    from shapely.ops import unary_union

    from series_pair import _path

    require(type(layer) is int and layer > 0, "走线层不明")
    solid, strokes = plane
    require(
        solid.geom_type in ("Polygon", "MultiPolygon")
        and solid.is_valid
        and solid.area > 0,
        "缺失面铜",
    )
    require(
        strokes.is_empty
        or (strokes.geom_type in ("Polygon", "MultiPolygon") and strokes.is_valid),
        "描边无效",
    )
    parts, _ = _path(route)
    segments = [line for k, line, _ in parts if k == layer]
    require(segments, "指定层没有直线")
    ends = {pt for line in segments for pt in line.coords}
    terminals = list(terminals)
    tips = []
    for x, y, r in terminals:
        pt = number(x, "端点 X"), number(y, "端点 Y")
        require(
            pt in ends and sum(pt in seg.coords for seg in segments) == 1,
            "标记点不在本层线端",
        )
        require(number(r, "标识半径") > 0, "标识半径无效")
        tips.append(Point(pt).buffer(r, quad_segs=96))
    path = unary_union(segments)
    bare = path.difference(solid)
    holes = bare.difference(strokes)
    other = holes.difference(unary_union(tips))
    return {
        "length_mil": path.length,
        "outside_solid_mil": bare.length,
        "outside_with_spokes_mil": holes.length,
        "at_terminals_mil": holes.length - other.length,
        "residual_mil": other.length,
        "all_gaps": _pieces(holes),
        "residual": _pieces(other),
        "terminal_windows": list(terminals),
        "release": False,
    }
