"""使用毫米坐标建模。板底为器件 Z 坐标的参考面。"""

import math

from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.gp import gp_Pnt, gp_Vec
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from shapely import LineString, Point, Polygon, box

from m05 import positive
from m06_geometry import polygon, xy

WALL = 2.0
GAP = 0.5
FIT = 0.2


def prism(points, vector):
    wire = BRepBuilderAPI_MakePolygon()
    for coords in points:
        wire.Add(gp_Pnt(*coords))
    wire.Close()
    face = BRepBuilderAPI_MakeFace(wire.Wire()).Face()
    return BRepPrimAPI_MakePrism(face, gp_Vec(*vector)).Shape()


def slab(area, z0, z1):
    if z1 <= z0 or area.is_empty or area.geom_type != "Polygon" or area.interiors:
        raise ValueError("挤出轮廓或高度无效")
    return prism([(x, y, z0) for x, y in list(area.exterior.coords)[:-1]], (0, 0, z1 - z0))


def op(ctor, a, b):
    result = ctor(a, b)
    if not result.IsDone():
        raise ValueError("实体布尔运算失败")
    result.SimplifyResult()
    return result.Shape()


def volume(shape):
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    return props.Mass()


def solid(shape):
    it = TopExp_Explorer(shape, TopAbs_SOLID)
    if not it.More():
        raise ValueError("模型为空")
    body = it.Current()
    it.Next()
    if it.More() or not BRepCheck_Analyzer(body).IsValid() or volume(body) <= 0:
        raise ValueError("外壳未形成单一有效实体")
    return body


def add(body, extra):
    return op(BRepAlgoAPI_Fuse, body, extra)


def remove(body, tool):
    return op(BRepAlgoAPI_Cut, body, tool)


def collision(body, tool):
    return volume(op(BRepAlgoAPI_Common, body, tool)) > 1e-6


def cut_open(body, tool, name):
    if not collision(body, tool):
        raise ValueError(name + " 未穿过壳面")
    return remove(body, tool)


def closure(base, lid, outer, roof, kind):
    x0, y0, x1, y1 = outer.bounds
    mid = (x0 + x1) / 2
    if kind == "rail":
        for y, sgn in ((y0, -1), (y1, 1)):

            def strip(a, b, y=y, sgn=sgn):
                return box(x0, min(y + sgn * a, y + sgn * b), x1, max(y + sgn * a, y + sgn * b))

            base = add(base, slab(strip(-WALL, WALL), roof - WALL, roof))
            base = add(base, slab(strip(FIT, WALL), roof, roof + WALL + FIT + 1.4))
            base = add(base, slab(strip(-1.2, WALL), roof + WALL + FIT, roof + WALL + FIT + 1.4))
        base = add(base, slab(box(x0 - 2, y0, x0 + 0.5, y1), roof - WALL, roof))
        base = add(base, slab(box(x0 - 2, y0, x0 - FIT, y1), roof, roof + WALL))
        return base, lid
    # 侧壁基准取外框边界，外置紧固结构保留内部板卡空间。
    for side, sgn in ((y0, -1), (y1, 1)):
        hits = outer.intersection(
            LineString([(mid, side - 10 * (y1 - y0)), (mid, side + 10 * (y1 - y0))])
        )
        edge = hits.bounds[1 if sgn < 0 else 3]

        def pad(u, v, width, edge=edge, sgn=sgn):
            return box(
                mid - width / 2,
                min(edge + sgn * u, edge + sgn * v),
                mid + width / 2,
                max(edge + sgn * u, edge + sgn * v),
            )

        if kind == "screw":
            ear = pad(-1, 7, 9)
            center = Point(mid, edge + sgn * 3.5)
            base = add(base, slab(ear, 0, roof))
            base = remove(base, slab(center.buffer(1.25), 2, roof + 1))
            lid = add(lid, slab(ear, roof, roof + WALL))
            lid = remove(lid, slab(center.buffer(1.7), roof - 1, roof + WALL + 1))
        elif kind == "snap":

            def wedge(profile, width, edge=edge, sgn=sgn):
                return prism([(mid - width / 2, edge + sgn * a, z) for a, z in profile], (width, 0, 0))

            base = add(
                base, wedge([(-0.6, roof - 4), (1.2, roof - 4), (1.2, roof - 3.7), (-0.6, roof - 2)], 6)
            )
            lid = add(lid, slab(pad(-0.8, 3.4, 8), roof, roof + WALL))
            lid = add(lid, slab(pad(1.2 + FIT, 3.4, 8), roof - 6, roof + 0.1))
            lid = add(lid, wedge([(0.4, roof - 4 - FIT), (1.6, roof - 4 - FIT), (1.6, roof - 6)], 6))
        else:
            raise ValueError("未知固定方式")
    return base, lid


def design(spec, kind):
    board = polygon(spec["outline"])
    inner = board.buffer(GAP, join_style="mitre")
    outer = inner.buffer(WALL, join_style="mitre")
    if kind == "rail":
        outer = box(*outer.bounds)
    thick = positive(spec["pcb_mm"], "板厚")
    parts = spec["parts"]
    if not parts:
        raise ValueError("缺少器件高度")
    bodies = {}
    for ref, p in parts.items():
        geo = polygon(p["body"])
        height = positive(p["height_mm"], "器件高度")
        if not inner.covers(geo) or p["side"] not in ("top", "bottom"):
            raise ValueError(ref + " 器件位置或面别需复核")
        bodies[ref] = geo
    lower = max([p["height_mm"] for p in parts.values() if p["side"] == "bottom"] + [0])
    pcb_z = WALL + max(2.0, lower + GAP)
    roof = (
        pcb_z + thick + max([p["height_mm"] for p in parts.values() if p["side"] == "top"] + [0]) + GAP
    )
    base = remove(slab(outer, 0, roof), slab(inner, WALL, roof + 1))
    lid = slab(outer, roof, roof + WALL)
    for h in spec["mounts"]:
        point = Point(xy(h["xy"]))
        if not board.covers(point.buffer(h["diameter_mm"] / 2)):
            raise ValueError("安装孔越界")
        pilot = positive(h["pilot_mm"], "底座导孔")
        if pilot >= positive(h["diameter_mm"], "板孔"):
            raise ValueError("底座导孔大于板孔")
        foot = point.buffer(h["diameter_mm"] / 2 + 1)
        if not inner.covers(foot):
            raise ValueError("支柱侵入侧壁")
        base = add(base, slab(foot, WALL - 0.2, pcb_z))
        base = remove(base, slab(point.buffer(pilot / 2), 1, pcb_z + 1))
    if not spec["mounts"]:
        ledge = remove(slab(inner, WALL - 0.1, pcb_z), slab(board.buffer(-1.2), WALL - 0.2, pcb_z + 1))
        base = add(base, ledge)
    base, lid = closure(base, lid, outer, roof, kind)
    windows = []
    keep = []
    edges = [LineString([a, b]) for a, b in zip(outer.exterior.coords, list(outer.exterior.coords)[1:])]
    for ref, p in parts.items():
        geo = bodies[ref]
        if p["role"] not in ("connector", "led", "button"):
            continue
        port = p["opening"]
        center = Point(xy(port["xy"]))
        if not geo.buffer(FIT).covers(center):
            raise ValueError(ref + " 开孔定位偏离器件")
        width = positive(port["width_mm"], "孔宽") + 2 * FIT
        height = positive(port["height_mm"], "孔高") + 2 * FIT
        if port["face"] == "top":
            area = (
                center.buffer(width / 2)
                if port.get("shape") == "round"
                else box(
                    center.x - width / 2,
                    center.y - height / 2,
                    center.x + width / 2,
                    center.y + height / 2,
                )
            )
            if p["side"] != "top" or not inner.covers(area):
                raise ValueError(ref + " 顶孔越界")
            keep.append(area.buffer(1))
            lid = cut_open(lid, slab(area, roof - 0.1, roof + WALL + 0.1), ref)
        elif port["face"] == "edge":
            edge = min(edges, key=center.distance)
            a, b = [complex(*q) for q in edge.coords]
            axis = (b - a) / abs(b - a)
            pt = edge.interpolate(edge.project(center))
            c = complex(pt.x, pt.y)
            reach = center.distance(pt) + WALL + FIT
            area = Polygon(
                [
                    ((z := c + axis * u + 1j * axis * v).real, z.imag)
                    for u, v in [
                        (-width / 2, -reach),
                        (width / 2, -reach),
                        (width / 2, reach),
                        (-width / 2, reach),
                    ]
                ]
            )
            z = pcb_z + float(port["center_z_mm"])
            if z - height / 2 < WALL or z + height / 2 > roof:
                raise ValueError(ref + " 侧孔高度越界")
            if edge.project(pt) < width / 2 or edge.length - edge.project(pt) < width / 2:
                raise ValueError(ref + " 开孔跨越板角")
            base = cut_open(base, slab(area, z - height / 2, z + height / 2), ref)
        else:
            raise ValueError("开孔面无效")
        windows.append(ref)
    vents = []
    for ref, p in parts.items():
        if not p.get("hot"):
            continue
        zone = bodies[ref]
        x0, y0, x1, y1 = zone.bounds
        slots = 0
        for i in range(math.floor((y1 - y0) / 2.4)):
            y = y0 + 1 + i * 2.4
            slot = box(x0 + 0.6, y - 0.5, x1 - 0.6, y + 0.5)
            if x1 - x0 < 2.4 or not zone.covers(slot) or any(slot.intersects(k) for k in keep):
                continue
            lid = cut_open(lid, slab(slot, roof - 0.1, roof + WALL + 0.1), ref)
            keep.append(slot.buffer(0.5))
            slots += 1
        if not slots:
            raise ValueError(ref + " 缺可用散热孔位置")
        vents.append({"ref": ref, "slots": slots})
    style = spec["silkscreen"]
    if not style["ref"].strip() or not style["mark"]:
        raise ValueError("缺丝印风格依据或标记")
    for coords in style["mark"]:
        mark = polygon(coords)
        if not inner.covers(mark) or any(mark.intersects(k) for k in keep):
            raise ValueError("风格标记与开孔或边缘冲突")
        lid = cut_open(lid, slab(mark, roof + WALL - 0.35, roof + WALL + 0.1), "标记")
    base, lid = solid(base), solid(lid)
    if collision(base, lid):
        raise ValueError("底壳与盖板干涉")
    for ref, p in parts.items():
        z = pcb_z + thick if p["side"] == "top" else pcb_z - p["height_mm"]
        body = slab(bodies[ref], z, z + p["height_mm"])
        if collision(base, body) or collision(lid, body):
            raise ValueError(ref + " 与外壳干涉")
    if collision(base, slab(board, pcb_z, pcb_z + thick)) or collision(
        lid, slab(board, pcb_z, pcb_z + thick)
    ):
        raise ValueError("PCB 与外壳干涉")
    return {"Base": base, "Lid": lid}, {
        "style": kind,
        "pcb_bottom_mm": pcb_z,
        "lid_inside_mm": roof,
        "wall_mm": WALL,
        "clearance_mm": GAP,
        "fit_per_side_mm": FIT,
        "openings": windows,
        "vents": vents,
        "silkscreen_ref": style["ref"],
    }
