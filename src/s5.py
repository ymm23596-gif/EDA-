"""K22 柔性板预检。几何单位 mm，铜厚和对准偏差使用 μm。"""
from math import cos, sin, radians, isfinite, hypot
from collections import defaultdict

EPS = 1e-7


def require(ok, reason):
    if not ok:
        raise ValueError("S5 " + reason)


def num(x, signed=False):
    require(type(x) in (int, float) and isfinite(x) and (signed or x > 0), f"数值无效 {x}")
    return x


def refs(row, names):
    for k in names.split():
        v = row.get(k)
        require(isinstance(v, str) and v.strip(), "缺复核记录 " + k)


def plan(source, pcb):
    process = source["process"]
    p = pcb.get("s5", {})
    tags = [process.get("board_type", ""), pcb.get("board_type", ""), *process.get("special", [])]
    types = {"FPC": "FPC", "柔性板": "FPC", "软板": "FPC", "RIGID-FLEX": "rigid-flex",
             "刚挠结合板": "rigid-flex", "软硬结合板": "rigid-flex", "刚挠板": "rigid-flex"}
    tags=[str(t).strip().upper().replace("_","-").replace(" ","-") for t in tags]
    types.update({"RIGIDFLEX":"rigid-flex","FLEX":"FPC","柔性电路板":"FPC"})
    declared = {types[t] for t in tags if t in types}
    if not declared and "s5" not in pcb:
        return {}
    kind = p.get("kind")
    require(kind in ("FPC", "rigid-flex") and declared <= {kind}, "板型或柔性参数缺失、冲突")
    refs(p, "material_ref stack_assembly_ref impedance_ref")
    require(p.get("foil") == "RA" and p.get("coverlay") == "PI+胶", "压延铜或覆盖膜不符")
    thickness = num(p["thickness_mm"])
    layers = p["layers"]
    stack = pcb["stack"]["layers"]
    require(layers and all(type(i) is int and 1 <= i <= len(stack) for i in layers)
            and layers == list(range(layers[0], layers[-1]+1)), "软层编号须连续")
    copper = [num(stack[i-1]["copper_mm"]) * 1000 for i in layers]
    require(sum(copper) < thickness * 1000, "软板厚度未容纳介质")
    if kind == "rigid-flex":
        require(layers[0] > 1 and layers[-1] < len(stack) and layers[0]+layers[-1] == len(stack)+1,
                "软层未居中")
        require(0.8 <= num(process["thickness_mm"]) <= 1, "刚板厚度")
        core = sum(num(g) for g in pcb["stack"]["gaps_mm"][layers[0]-1:layers[-1]-1])
        require(core + sum(copper)/1000 <= thickness + EPS < process["thickness_mm"], "软层厚度冲突")
        require(p.get("joints"), "缺结合部")
        for joint in p["joints"]:
            require(num(joint["transition_mm"]) >= 3, "过渡区不足 3 mm")
        refs(p, "edge_stiffener_ref transition_model_ref panel_ref")
        limits = {"106": (2, 2), "1080": (3, 3.5), "2116": (5.6, 5.6)}
        require(p.get("prepreg") in limits, "低流胶型号")
        lo, hi = limits[p["prepreg"]]
        require(lo <= num(p["prepreg_mil"]) <= hi, "低流胶厚度")
    else:
        require(len(layers) == len(stack) and abs(thickness-process["thickness_mm"]) <= EPS
                and not p.get("joints"), "FPC 叠层或板厚冲突")
    require(p.get("bends"), "缺弯折区定义")
    factor = {1: 6, 2: 12}.get(len(layers), 24)
    minima = []
    for b in p["bends"]:
        require(type(b.get("dynamic")) is bool, "缺动静态定义")
        num(b["axis_deg"], True)
        if max(copper) >= 35 - EPS:
            require(not b["dynamic"] and p.get("pi_stiffener") is True, "厚铜须静态且 PI 补强")
        if b["dynamic"] and any(abs(v-12) > EPS for v in copper):
            refs(p, "dynamic_foil_ref")
        limit = max(1.6, thickness * factor)
        if b["dynamic"]:
            refs(b,"dynamic_radius_ref")
            limit=max(limit,num(b["dynamic_min_mm"]))
        require(num(b["radius_mm"]) + EPS >= limit, f"弯折半径不足 {limit:g} mm")
        minima.append(round(limit, 6))
    return {**p, "min_radius_mm": minima, "copper_um": copper}


def placement(p, layout, board):
    from m06_geometry import polygon, xy
    from shapely import LineString, Point
    flex = polygon(p["flex_outline"])
    require(board.covers(flex), "柔性区超板框")
    if p["kind"] == "FPC":
        require(board.equals(flex), "FPC 柔性区与板框不一致")
    for j in p.get("joints", []):
        seam = LineString([xy(pt) for pt in j["line"]])
        require(seam.length > EPS and flex.boundary.covers(seam)
                and not board.boundary.intersects(seam.interpolate(0.5, normalized=True)), "结合部位置")
    for b in p["bends"]:
        zone = polygon(b["outline"])
        require(flex.covers(zone), "弯折区超出柔性区")
        for ref, part in layout["parts"].items():
            require(not zone.intersects(polygon(part["body"])) and
                    all(not zone.covers(Point(xy(pt))) for pt in part["pads"].values()), ref + " 占用弯折区")
        for hole in layout["holes"]:
            require(zone.distance(Point(xy(hole["center"]))) > num(hole["diameter_mm"])/2, "弯折区安装孔")
        for mark in layout["marks"]:
            require(zone.distance(Point(xy(mark))) > num(layout["s5"]["mark_mm"])/2, "弯折区对位标记")
    r = layout["s5"]
    require(num(r["mark_mm"]) >= 1 and {r["inner"], r["outer"]} == {"cross", "circle"}, "对位标记")
    require(abs(num(r["alignment_um"], True)) <= 25, "层间对准超差")
    refs(r, "mark_ref alignment_ref")


def routing(p, record):
    from m06_geometry import polygon, xy
    from m07_geometry import segment
    from shapely import LineString, Point
    seams = [(LineString(j["line"]), j["transition_mm"]) for j in p.get("joints", [])]
    flex = polygon(p["flex_outline"])
    zones = [(polygon(b["outline"]), radians(b["axis_deg"]), defaultdict(set)) for b in p["bends"]]
    for net, route in record["routes"].items():
        for item in route["pads"] + route["vias"]:
            point = Point(xy(item["xy"]))
            radius = num(item["pad_mm"] if "pad_mm" in item else item["width"])/2
            require(all(z.distance(point) > radius for z, _, _ in zones), net + " 弯折区焊盘或过孔")
        for via in route["vias"]:
            pt = Point(xy(via["xy"]))
            for seam, transition in seams:
                dist = pt.distance(seam)
                require(dist + EPS >= 50 * 0.0254, net + " 过孔距结合部不足 50 mil")
                if dist <= transition and via["kind"] == "PTH":
                    refs(record.get("s5", {}), "pth_exception_ref")
            if seams and flex.covers(pt):
                require(via["kind"] == "buried" and set(via["span"]) <= set(p["layers"]), net + " 软层埋孔")
        for t in route["tracks"]:
            path, _, radius, _ = segment(t)
            w = t["width"]
            if path.intersects(flex):
                require(t["layer"] in p["layers"], net + " 走线所在层未延伸至柔性区")
                if radius is not None:
                    require(radius + EPS >= 3*w, net + " 圆弧半径不足 3W")
            for zone, angle, groups in zones:
                if path.distance(zone) > w/2:
                    continue
                x, y = t["a"]
                dx, dy = t["b"][0]-x, t["b"][1]-y
                u, v = cos(angle), sin(angle)
                require(radius is None and abs(dx*u+dy*v) <= EPS*hypot(dx, dy), net + " 未垂直弯曲轴")
                groups[t["layer"]].add((round(x*u+y*v, 7), round(w, 7)))
    for _, _, groups in zones:
        for rows in groups.values():
            line = sorted(rows)
            require(len({w for _, w in rows}) == 1, "弯折区线宽不一致")
            gaps = [b[0]-a[0] for a, b in zip(line, line[1:])]
            require(not gaps or max(gaps)-min(gaps) <= EPS, "弯折区间距不一致")
    refs(record.get("s5", {}), "flex_impedance_ref")
    if seams:
        refs(record.get("s5", {}), "rigid_impedance_ref transition_ref")


def finish(p, record, routes):
    from m06_geometry import polygon
    from m08_dfm import rect
    zones = [polygon(b["outline"]) for b in p["bends"]]
    for route in routes.values():
        for pad in route["pads"]:
            key = pad["ref"] + "." + pad["pin"]
            body = rect(pad["xy"], num(pad["width"]), num(record["pads"][key]["length_mm"]))
            require(not any(body.intersects(z) for z in zones), key + " 焊盘轮廓进入弯折区")
    for area in record["copper"]:
        copper = polygon(area["outline"])
        for void in area.get("voids", []):
            copper = copper.difference(polygon(void))
        require(not any(copper.intersection(z).area > EPS for z in zones), "弯折区覆铜")
    refs(record.get("s5", {}), "print_support_ref placement_support_ref reflow_support_ref no_pressure_ref")


def verification(record):
    result = {}
    for name in ("flex_test", "assembled_impedance"):
        row = record.get("s5", {}).get(name)
        if row is None:
            result[name] = {"status": "待实测"}
            continue
        refs(row, "report_ref")
        require(row.get("passed") is True, name + " 未通过")
        if name == "flex_test":
            require(type(row.get("cycles")) is int and row["cycles"] >= 100000 and
                    all(row.get(k) is False for k in ("open", "short", "delamination")), "挠曲次数或失效项")
        else:
            refs(row, "measured_values_ref")
        result[name] = {**row, "status": "已登记，待核验证据"}
    return result
