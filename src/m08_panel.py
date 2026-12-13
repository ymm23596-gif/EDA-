"""L2/L3 拼板约束。板边、基准点、孔的坐标均使用拼板左下原点。"""

import math
from itertools import combinations

from shapely import Point, box

from m02 import text_value
from m05 import positive
from m06_geometry import xy

EPS = 1e-7


def inspect_panel(p, thickness, add):
    w, h = xy(p["size"])
    if not (50 <= w <= 460 and 50 <= h <= 400 and max(w, h) <= 1.5 * min(w, h)):
        add("拼板尺寸", "外框")
        if min(w, h) <= 0:
            return
    if not (200 <= w <= 250 and 150 <= h <= 200) and not text_value(p.get("size_ref")):
        add("稳定区外缺工艺复核", "外框")
    if thickness < 0.8 and max(w, h) > 250:
        add("薄板拼幅过大", "外框")
    for key in (
        "closed",
        "opposite_support",
        "symmetric",
        "heat_balanced",
        "bad_board_mark",
        "rail_copper",
    ):
        if p.get(key) is not True:
            add("拼板结构", key)
    rail = positive(p["rail_mm"], "工艺边")
    if (
        rail < 3
        or not 1 <= p["radius_mm"] <= 2
        or p["opening_hole_gap_mm"] < 0.5
        or not 5 <= rail <= 8
        and not text_value(p.get("rail_ref"))
    ):
        add("工艺边", "拼板")
    if p.get("wave") and p["wave_edge_mm"] <= 5:
        add("波峰焊件边距", "拼板")
    if p["method"] == "vcut":
        cut = p["cut"]
        if (
            not cut["straight_through"] is True
            or cut["trace_mm"] < 0.4
            or thickness <= 0.8
            and cut["tab_mm"] < 5
            or (thickness < 0.6 or thickness > 2.4 or p["high_reliability"])
            and not text_value(cut.get("exception_ref"))
        ):
            add("V-CUT", "分板线")
    elif p["method"] == "mouse_bites":
        tab = p["tab"]
        if (
            not 5 <= tab["count"] <= 8
            or tab["plated"] is not False
            or abs(tab["diameter_mm"] - 0.6) > EPS
            or not 0.30 <= tab["edge_gap_mm"] <= 0.4
            or tab["gap_mm"] < 1.2
            or not 0.8 <= tab["bridge_mm"] <= 3
            or tab["groups"] < 2
            or not 50 <= tab["step_mm"] <= 60
            or tab["inward"] is not True
            or tab["symmetric"] is not True
            or p["high_reliability"]
            and not tab["reinforced"]
        ):
            add("邮票孔", "连接筋")
        if (
            tab["edge_gap_mm"] < 0.35 or tab["gap_mm"] not in (1.6, 2) or tab["bridge_mm"] != 1.6
        ) and not text_value(tab.get("exception_ref")):
            add("非标准连接筋缺依据", "连接筋")
    else:
        add("分板方式", "拼板")
    boundary = box(0, 0, w, h)
    features = []
    for key, diameter in (("holes", 2), ("marks", 1)):
        rows = p[key]
        if (key == "holes" and len(rows) != 4) or (key == "marks" and len(rows) < 3):
            add("数量", key)
        corners = set()
        for i, r in enumerate(rows):
            loc = f"{key}/{i + 1}"
            x, y = xy(r["xy"])
            pt = Point(x, y)
            corners.add((x > w / 2, y > h / 2))
            gap = boundary.boundary.distance(pt)
            features.append((loc, pt, diameter / 2, key))
            if not boundary.covers(pt) or gap < diameter / 2 or r["diameter_mm"] != diameter:
                add("基准几何", loc, pt)
            if key == "marks":
                if (
                    gap + EPS < 3.85
                    or r["clear_mm"] < 2
                    or r["exposed"] is not True
                    or r["finish"] not in ("bare", "ENIG")
                ):
                    add("Mark 净空或开窗", loc, pt)
            elif r["plated"] is not False or not 0 <= r["tolerance_mm"] <= 0.05:
                add("定位孔", loc, pt)
            if not math.isclose(math.dist(xy(r["nominal"]), (x, y)), r["offset_mm"], abs_tol=EPS):
                add("防呆偏移坐标", loc, pt)
        if len(corners) < (4 if key == "holes" else 3) or sorted(r["offset_mm"] for r in rows) != [0] * (
            len(rows) - 1
        ) + [5]:
            add("对角分布或防呆错位", key)
    for (a, x, r, k), (b, y, t, l) in combinations(features, 2):
        if x.distance(y) + EPS < r + t + (2 if "marks" in (k, l) else 0.3):
            add("基准点干涉", a + "/" + b, x)
