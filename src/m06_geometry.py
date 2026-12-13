"""毫米平面几何。器件外形使用已经过旋转、映射到板坐标系的多边形。"""

from itertools import combinations
import math
import os

from shapely import LineString, Point, Polygon, box, line_merge, union_all

from m02 import ROOT
from m05 import positive


def xy(coords):
    if len(coords) != 2 or not all(type(n) in (int, float) and math.isfinite(n) for n in coords):
        raise ValueError("坐标须是两个有限数字")
    return tuple(coords)


def polygon(coords):
    if len(coords) == 4 and isinstance(coords[0], (int, float)):
        low, high = xy(coords[:2]), xy(coords[2:])
        if low[0] >= high[0] or low[1] >= high[1]:
            raise ValueError("矩形边界顺序错误")
        return box(*coords)
    result = Polygon([xy(point) for point in coords])
    if not result.is_valid or not result.area:
        raise ValueError("轮廓自交或面积为零")
    return result


def load_dxf(path, layer):
    """读取一个指定图层上的单一闭合外框，按 DXF 单位换算成毫米。"""
    os.environ["XDG_CACHE_HOME"] = str(ROOT / ".local" / "cache")
    import ezdxf
    from ezdxf.path import make_path
    from ezdxf.units import MM, conversion_factor

    try:
        doc = ezdxf.readfile(path)
        if not doc.units:
            raise ValueError("DXF 缺少单位，需先确认比例")
        factor = conversion_factor(doc.units, MM)
        lines = []
        for entity in doc.modelspace():
            if entity.dxf.layer != layer:
                continue
            if entity.dxftype() not in {"LWPOLYLINE", "POLYLINE", "LINE", "ARC", "CIRCLE"}:
                raise ValueError(f"板框层存在未支持对象 {entity.dxftype()}")
            vertices = make_path(entity).flattening(0.005 / factor)
            points = [(round(p.x * factor, 7), round(p.y * factor, 7)) for p in vertices]
            lines.append(LineString(points))
    except ezdxf.DXFError as exc:
        raise ValueError(f"DXF 无效：{exc}") from exc
    merged = line_merge(union_all(lines))
    if merged.geom_type != "LineString" or not merged.is_ring:
        raise ValueError("板框层须为单一闭合轮廓，孔和内槽应单独登记")
    return polygon(merged.coords)


def plan_edges(board, width, obstacles, inset):
    """从轮廓内缩后选分散的三个候选 Mark，左右添加工艺边。"""
    x0, y0, x1, y1 = board.bounds
    rails = [[x0-width, y0, x0, y1], [x1, y0, x1+width, y1]]
    interior = board.buffer(-inset)
    free = interior.difference(obstacles.buffer(inset))
    if free.is_empty or free.area == 0:
        return rails, []
    ring = free.convex_hull.exterior
    coords = list(ring.coords)[:-1]
    if len(coords) > 48:
        coords = [coords[i * len(coords) // 48] for i in range(48)]
    triangle = max(combinations(coords, 3), key=lambda pts: Polygon(pts).area)
    return rails, [list(point) for point in triangle]


def spread(shapes):
    distances = [a.distance(b) for a, b in combinations(shapes, 2)]
    return {"sources": len(shapes),
            "min_gap_mm": round(min(distances), 4) if distances else None,
            "mean_gap_mm": round(sum(distances)/len(distances), 4) if distances else None}


def route_probe(path, board, clearance, obstacles):
    """只评估候选中心线的几何通道。"""
    points = [xy(p) for p in path["points"]]
    line = LineString(points)
    if not line.is_simple or line.length <= 0:
        raise ValueError("预布通路径需为非零且无自交的折线")
    copper = line.buffer(positive(path["width_mm"], "预布线宽") / 2)
    margin = board.boundary.distance(copper)
    return {"length_mm": round(line.length, 4), "edge_mm": round(margin, 4),
            "required_edge_mm": clearance, "points": points,
            "clear": board.covers(copper) and margin + 1e-8 >= clearance
                     and not copper.intersects(obstacles)}
