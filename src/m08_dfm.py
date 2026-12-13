"""以 M07 的几何输入复核覆铜、钢网、阻焊和丝印，长度单位 mm。"""

from collections import defaultdict

from shapely import Point, STRtree, box, union_all

from m02 import text_value
from m05 import positive
from m06_geometry import polygon, xy
from m07_geometry import MIL, segment

EPS = 1e-7


def nearby(items, gap):
    tree = STRtree([row[1] for row in items])
    for i, row in enumerate(items):
        for j in sorted(tree.query(row[1].buffer(gap).envelope)):
            if j > i:
                yield row, items[j]


def rect(point, w, h):
    x, y = point
    return box(x - w / 2, y - h / 2, x + w / 2, y + h / 2)


def stencil(size, process):
    x, y = xy(size)
    t = positive(process["thickness_mm"], "钢网厚度")
    if min(x, y) <= 0:
        raise ValueError("钢网开口须为正")
    return x * y / (2 * t * (x + y)), x * y * t


def pad_scan(s, r, add):
    features, windows, holes, apertures = [], [], [], []
    volumes = {}
    seen = set()
    stencil_spec = r["stencil"]
    if (
        not 0 < stencil_spec["min_ratio"]
        or not 0 < stencil_spec["min_web_mm"]
        or not text_value(stencil_spec.get("ref"))
    ):
        raise ValueError("钢网阈值缺失")
    for n, net in s["routes"].items():
        for p in net["pads"]:
            name = p["ref"] + "." + p["pin"]
            seen.add(name)
            a = r["pads"][name]
            loc = xy(p["xy"])
            layer = p["layer"]
            w, h = p["width"], positive(a["length_mm"], "焊盘长度")
            body = rect(loc, w, h)

            def flag(code, name=name, loc=loc, n=n):
                add(code, name, Point(loc), n)

            if a["mount"] == "THT":
                hole = positive(a["hole_mm"], "插件孔径")
                if hole + EPS < positive(a["lead_mm"], "引脚直径") + 0.2 or min(w, h) + EPS < hole + 0.4:
                    flag("插件孔或外环不足")
                holes.append((name, Point(loc), hole, n))
                layers = [1, len(s["stack"]["layers"])]
            elif a["mount"] == "SMT":
                layers = [layer]
                opening = a["aperture_mm"]
                ar, vol = stencil(opening, stencil_spec)
                volumes[name] = {"ratio": round(ar, 6), "volume_mm3": round(vol, 8)}
                lo, hi = xy(a["volume_mm3"])
                if not 0 < lo <= hi:
                    raise ValueError("锡量区间无效")
                if ar + EPS < stencil_spec["min_ratio"]:
                    flag("钢网面积比")
                if not lo - EPS <= vol <= hi + EPS:
                    flag("锡量越界")
                if opening[0] > w + EPS or opening[1] > h + EPS:
                    flag("开口超焊盘")
                apertures.append((name, rect(loc, *opening), layer, n))
                if a.get("shadow") is True:
                    flag("波峰焊阴影")
            else:
                raise ValueError("未知焊装类型")
            expansion = a["mask_mm"]
            if a.get("defined"):
                if expansion >= 0 or not text_value(a.get("defined_ref")):
                    flag("阻焊定义缺工艺依据")
            elif expansion < 0.1 - EPS:
                flag("阻焊开窗不足")
            if min(w, h) + 2 * expansion <= 0:
                flag("开窗被覆盖")
            if a.get("pitch_mm", 1) <= 0.4 and not text_value(a.get("bridge_ref")):
                flag("细间距缺桥连评估")
            if a.get("thermal") and (
                not text_value(a.get("thermal_ref"))
                or a.get("drill_mm") != 0.3
                or a.get("via_count", 0) < 2
            ):
                flag("热焊盘阵列或开窗")
            for i in layers:
                features.append((name, body, i, n))
                windows.append((name, body.buffer(expansion, join_style="mitre"), i, n))
        for j, v in enumerate(net["vias"]):
            name = f"{n}/V{j + 1}"
            center = Point(xy(v["xy"]))
            holes.append((name, center, v["drill_mm"], n))
            vi = r["via_mask"].get(name)
            if vi not in ("tent", "open"):
                add("过孔阻焊缺失", name, center, n)
            for i in range(v["span"][0], v["span"][1] + 1):
                body = center.buffer(v["pad_mm"] / 2)
                features.append((name, body, i, n))
                if vi == "open":
                    windows.append((name, body.buffer(0.1), i, n))
    if set(r["pads"]) != seen:
        add("焊盘清单不一致", "DFM")
    if len(set(r["via_mask"].values())) > 1:
        add("过孔盖油不统一", "阻焊")
    for name, items, minimum in (
        ("阻焊桥不足", windows, 4 * MIL),
        ("钢网桥连", apertures, stencil_spec["min_web_mm"]),
    ):
        for (a, p, i, n), (b, q, j, m) in nearby(items, minimum):
            if i == j and p.distance(q) + EPS < minimum:
                add(name, a + "/" + b, p.centroid, n + "/" + m)
    max_distance = max((h[2] for h in holes), default=0) + 0.3
    for (a, p, d, n), (b, q, e, m) in nearby(holes, max_distance):
        if p.distance(q) + EPS < (d + e) / 2 + 0.3:
            add("孔距不足", a + "/" + b, p, n + "/" + m)
    for pair in r["balances"]:
        a, b = pair["pads"]
        first, second = [volumes[k]["volume_mm3"] for k in (a, b)]
        if (
            not 0 <= pair["max_dev_pct"] <= 100
            or 100 * abs(first - second) > max(first, second) * pair["max_dev_pct"] + EPS
            or pair["symmetric"] is not True
        ):
            feature = next(f for f in features if f[0] == a)
            add("立碑风险", a + "/" + b, feature[1].centroid, feature[3])
    return features, windows, volumes


def copper_scan(s, r, features, add):
    board = polygon(s["keepouts"]["outline"])
    layers = len(s["stack"]["layers"])
    exclusions = [polygon(k["polygon"]) for k in s["keepouts"]["areas"] if "copper" in k["block"]]
    tracks = []
    for n, net in s["routes"].items():
        for t in net["tracks"]:
            tracks.append((n, t["layer"], segment(t)[0].buffer(t["width"] / 2)))
    by_layer = defaultdict(list)
    ground = set()
    names = set()
    clearance = max(0.3, s["rules"]["space_mm"])
    for area in r["copper"]:
        key, n, layer = area["id"], area["net"], area["layer"]
        if key in names or type(layer) != int or not 1 <= layer <= layers:
            raise ValueError("铜区编号重复或层号无效")
        names.add(key)
        shape = polygon(area["outline"])
        for void in area.get("voids", []):
            shape = shape.difference(polygon(void))
        if shape.is_empty:
            add("覆铜为空", key, net=n)
            continue

        def flag(code, pt=None, key=key, shape=shape, n=n):
            add(code, key, shape.representative_point() if pt is None else pt, n)

        if area["tool"] != "polygon" or area["islands"] is not False:
            flag("非多边形或保留孤岛")
        if not board.covers(shape) or board.boundary.distance(shape) + EPS < s["rules"]["edge_mm"]:
            flag("铜皮板边不足")
        if any(shape.intersects(ex) for ex in exclusions):
            flag("侵入天线禁铜区")
        if any(
            shape.distance(Point(h["center"])) < h["diameter_mm"] / 2 for h in s["keepouts"]["holes"]
        ):
            flag("铜皮侵入安装孔")
        kind = s["networks"][n]["kind"]
        if kind == "ground":
            ground.add(layer)
        elif kind != "power":
            flag("非电源或地铺铜")
        if shape.area >= r["large_area_mm2"] and not text_value(area.get("vent_ref")):
            flag("大铜面缺散热孔依据")
        for part in getattr(shape, "geoms", [shape]):
            contacted = False
            for ref, p, i, m in features:
                if layer != i:
                    continue
                if n != m and part.distance(p) + EPS < s["rules"]["space_mm"]:
                    flag("铜皮接近异网焊盘或孔", p.centroid)
                if n == m and part.intersection(p).area > EPS:
                    contacted = True
                    if ref in r["pads"]:
                        pad = r["pads"][ref]
                        mode = "solid" if pad.get("thermal") or pad.get("high_current") else "cross"
                        if pad.get("connection") != mode:
                            add("焊盘铜连接方式", ref, p.centroid, n)
            if not contacted:
                flag("孤立铜岛或缺同网锚点", part.representative_point())
        for m, i, path in tracks:
            if n != m and layer == i and shape.distance(path) + EPS < clearance:
                flag("异网走线间距不足")
        for m, other in by_layer[layer]:
            if n != m and shape.distance(other) + EPS < clearance:
                flag("异网铜区冲突")
        by_layer[layer].append((n, shape))
    if not ground or {a["net"] for a in r["copper"]} != set(s["pours"]):
        add("铺铜网络不符", "铜区")
    if layers == 2 and (ground != {1, 2} or not text_value(r.get("stitching_ref"))):
        add("双面板地铜或过孔阵列不足", "铜区")
    return {
        str(i): round(100 * union_all([g for n, g in items]).area / board.area, 4)
        for i, items in by_layer.items()
    }


def silk_scan(s, r, obstacles, add):
    board = polygon(s["keepouts"]["outline"])
    refs = set()
    rotations = set()
    required = {"version", "logo", "date"}
    marks = set()
    tree = STRtree([p for _, p, _, _ in obstacles])
    previous = []
    for t in r["silk"]:
        txt = t["text"]
        geo = polygon(t["box"])
        side = t["side"]
        layer = 1 if side == "top" else len(s["stack"]["layers"])
        if (
            not text_value(txt)
            or t["height_mm"] < 1.2
            or t["stroke_mm"] < 6 * MIL - EPS
            or abs(t["stroke_mm"] * 5 - t["height_mm"]) > EPS
        ):
            add("丝印字高或笔画比例", txt, geo.centroid)
        if (
            side not in ("top", "bottom")
            or t["mirror"] is not (side == "bottom")
            or not board.covers(geo)
        ):
            add("丝印方向或越界", txt, geo.centroid)
        if t["role"] == "ref":
            refs.add(txt)
            rotations.add(t["rotation"])
        if t["role"] == "polarity":
            marks.add(t["ref"])
        required.discard(t["role"])
        for idx in sorted(tree.query(geo, predicate="intersects")):
            key, p, i, n = obstacles[idx]
            if layer == i:
                add("丝印压焊盘或孔", txt + "/" + key, p.centroid, n)
        previous.append((txt, geo, layer))
    for (txt, geo, i), (other, g, j) in nearby(previous, EPS):
        if i == j and geo.intersects(g):
            add("同面丝印重叠", txt + "/" + other, geo.centroid)
    if set(s["parts"]) - refs or len(rotations) != 1 or required or set(r["polarized"]) - marks:
        add("位号、极性或版本标识缺失", "丝印")
    if any(not text_value(r["silk_actions"].get(item)) for item in s["silkscreen"]):
        add("M07 丝印待办未结", "丝印")
