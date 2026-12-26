"""M06 布局几何复核与布线交接，输入单位为 mm。"""

import argparse
import hashlib
from itertools import combinations
import json
from pathlib import Path
import subprocess
import sys

from m02 import ROOT, read_json, text_value
from m05 import positive
from m06_eda import positions
from shapely import LineString, Point, Polygon, union_all
from shapely.errors import ShapelyError

from m06_geometry import load_dxf, plan_edges, polygon, route_probe, spread, xy


ZONES = ("输入保护", "开关电源", "数字控制", "模拟采样", "通信接口")
VISUAL = ("分区清晰", "器件密度", "对称性", "散热布局", "丝印初排")


def fingerprint(layout, upstream, board):
    data = {k: v for k, v in layout.items() if k not in ("visual", "review", "assembly")}
    raw = json.dumps([data, upstream, board.normalize().wkt], sort_keys=True,
                     ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class Review:
    def __init__(self):
        self.rows = []
        self.distances = []

    def flag(self, where, reason, basis, severity="缺陷", evidence="layout.json"):
        self.rows.append({"level": severity, "location": where, "finding": reason,
                          "basis": basis, "evidence": evidence})

    def distance(self, where, rule, actual, limit, relation=">="):
        limit = positive(limit, rule)
        passed = {">=": actual + 1e-8 >= limit, "<=": actual <= limit + 1e-8,
                  "<": actual < limit - 1e-8}[relation]
        self.distances.append({"location": where, "rule": rule, "actual_mm": round(actual, 5),
                               "relation": relation, "limit_mm": limit, "passed": passed})
        if not passed:
            self.flag(where, rule, f"{relation} {limit} mm", evidence=f"轮廓或焊盘间距 {actual:.5f} mm")


def check_zones(layout, board, bodies, review):
    zones = {k: polygon(v) for k, v in layout["zones"].items()}
    parts = layout["parts"]
    for name in ZONES:
        if name not in zones or not any(p["zone"] == name for p in parts.values()):
            review.flag(name, "缺少分区轮廓或器件", "K7.2", "缺失")
    for name, shape in zones.items():
        if not board.covers(shape):
            review.flag(name, "分区越出板框", "K7.2")
    for a, b in combinations(zones, 2):
        if zones[a].intersection(zones[b]).area > 1e-8:
            review.flag(f"{a}/{b}", "功能区重叠", "K7.2")
    for ref, body in bodies.items():
        zone = parts[ref]["zone"]
        if zone not in zones or not zones[zone].covers(body):
            review.flag(ref, "器件未落在指定分区", "K7.2")
    return {k: round(100 * v.area / board.area, 3) for k, v in zones.items()}


def check_mechanics(layout, board, bodies, holes, review):
    parts = layout["parts"]
    vcuts = [LineString([xy(p) for p in segment]) for segment in layout["vcut"]]
    for line in vcuts:
        if not line.length or not board.boundary.buffer(1e-7).covers(line):
            review.flag("V-CUT", "V-CUT 边未对齐外形", "K7.8")
    heights = [(polygon(area["box"]), positive(area["max_mm"], "限高"))
               for area in layout["height_limits"]]
    shadows = union_all([polygon(box) for box in layout["wave_shadows"]])
    pads = union_all([polygon(box) for box in layout["tht_pads"]])
    smt_sides = set()
    for ref, body in bodies.items():
        part = parts[ref]
        if not board.covers(body) or body.intersects(holes):
            review.flag(ref, "越出板框或与安装孔干涉", "K7.7")
        edge = body.distance(board.boundary)
        review.distance(ref, "器件离板边", edge, 1.5)
        if vcuts:
            review.distance(ref, "器件离 V-CUT", min(body.distance(v) for v in vcuts), 3)
        if part["role"] == "connector":
            review.distance(ref, "连接器靠边", edge, layout["limits"]["connector_mm"], "<=")
        if part["mount"] == "SMT":
            smt_sides.add(part["side"])
            if body.intersects(pads):
                review.flag(ref, "SMD 与插件焊盘投影重叠", "K7.7")
        if part["mount"] not in ("THT", "SMT") or part["side"] not in ("top", "bottom"):
            review.flag(ref, "装配属性无效", "K7.8")
        if part.get("size") == "0402" and body.intersects(shadows):
            review.flag(ref, "0402 位于波峰焊阴影区", "K7.7")
        height = positive(part["height_mm"], "器件高度")
        if any(body.intersects(region) and height > limit for region, limit in heights):
            review.flag(ref, "器件超出区域限高", "K7.7")
    if len(smt_sides) > 1:
        review.flag("SMT", "贴片器件跨面", "K7.8")
    for a, b in combinations(bodies, 2):
        pa, pb = parts[a], parts[b]
        gap = bodies[a].distance(bodies[b])
        if pa["side"] == pb["side"] and gap == 0:
            review.flag(f"{a}/{b}", "同面器件外形相交", "K7.7")
        for ref, other in ((pa, pb), (pb, pa)):
            if ref.get("bga") and other.get("size") in ("0402", "0603"):
                review.distance(f"{a}/{b}", "BGA 间距", gap, 5 if other["size"] == "0402" else 3)
            if ref.get("debug"):
                review.distance(f"{a}/{b}", "调试拆焊间隙", gap, layout["limits"]["rework_mm"])
            if ref["role"] in ("adc", "opamp") and other["role"] in ("inductor","transformer","mosfet"):
                review.distance(f"{a}/{b}", "模拟隔离", gap, layout["limits"]["analog_mm"])
            if ref.get("thermal_sensitive") and other["role"] in ("mosfet","ldo","transformer"):
                review.distance(f"{a}/{b}", "热敏隔离", gap, layout["limits"]["thermal_mm"])


def check_critical(layout, bodies, board, source, review):
    parts = layout["parts"]
    keepouts, guard = [], set()
    pin_nets = source["pin_nets"]
    for ref, part in parts.items():
        role = part["role"]
        nearby = {"crystal": "mcu", "transceiver": "connector"}
        if role in nearby:
            mate = part.get("mate")
            if parts.get(mate, {}).get("role") != nearby[role]:
                review.flag(ref, "缺少邻近目标器件", "K7.4", "缺失")
            else:
                review.distance(f"{ref}/{mate}", "关键器件近置", bodies[ref].distance(bodies[mate]),
                                layout["limits"][role+"_mm"], "<=")
        if role == "decoupling":
            target, target_pin = part["target"]
            pin = part["power_pin"]
            pad = xy(part["pads"][pin])
            anchor = xy(parts[target]["pads"][target_pin])
            connected = pin_nets[target][target_pin]
            if (not connected or connected != pin_nets[ref][pin]
                    or source["networks"][connected]["kind"] != "power"
                    or not bodies[ref].covers(Point(pad)) or not bodies[target].covers(Point(anchor))):
                review.flag(ref, "去耦焊盘坐标或连接网络不符", "K7.4")
            limit = 2 if part.get("size") == "0402" else layout["limits"]["decoupling_mm"]
            limit = min(limit, source.get("S11", {}).get(target, {}).get("decouple_mm", limit))
            review.distance(f"{ref}/{target}.{target_pin}", "去耦贴脚", Point(pad).distance(Point(anchor)),
                            limit, "<")
        if role == "crystal":
            nets = part.get("guard_nets", [])
            if (not nets or not set(nets) <= set(pin_nets[ref].values())
                    or not set(nets) <= set(pin_nets.get(mate, {}).values()) or not part.get("ground_via_ref")):
                review.flag(ref, "缺晶振包地网络或地孔依据", "K7.4", "缺失")
            guard.update(nets)
            keepouts.append({"ref": ref, "layers": "all", "block": ["signal","power"],
                             "copper_void_side": part["side"], "polygon": list(bodies[ref].exterior.coords)})
        if role == "antenna":
            area = polygon(part["keepout"])
            if not board.covers(area) or not area.covers(bodies[ref]):
                review.flag(ref, "天线禁布区越界或未覆盖天线", "K7.4")
            if part.get("clear_layers") != list(range(1, len(source["stack"]["layers"])+1)):
                review.flag(ref, "天线区须全层禁铜禁线", "K7.4")
            if any(area.intersects(b) for r, b in bodies.items() if r != ref):
                review.flag(ref, "天线禁布区有其他器件", "K7.4")
            keepouts.append({"ref": ref, "layers": "all", "block": ["copper","tracks"],
                             "polygon": list(area.exterior.coords)})
        if role == "rf" and not text_value(part.get("shield_pad_ref")):
            review.flag(ref, "缺屏蔽罩焊盘", "K7.4", "缺失")
        if part.get("heat_source"):
            if (bodies[ref].distance(board.boundary) > layout["limits"]["hot_edge_mm"]
                    and not part.get("heatsink_ref")) or not part.get("cooling_channel_ref"):
                review.flag(ref, "缺热源靠边、散热区或散热通道依据", "K7.4")
    for a, b in combinations(parts, 2):
        for key in ("current_a", "voltage_v", "frequency_mhz"):
            if key in parts[a] and key in parts[b]:
                values = [positive(parts[r][key], key) for r in (a, b)]
                if max(values) >= 10 * min(values):
                    review.distance(f"{a}/{b}", f"{key} 数量级隔离", bodies[a].distance(bodies[b]),
                                    layout["limits"]["isolation_mm"])
                    if not layout.get("ground_barrier_ref"):
                        review.flag(f"{a}/{b}", "缺地线隔离记录", "K7.3", "缺失")
    return keepouts, sorted(guard)


def check_power(layout, bodies, source, review):
    for rule in source["placement_rules"]:
        if rule["mandatory"] and not text_value(layout["placement_refs"].get(rule["code"])):
            review.flag(rule["code"], "M03 强制摆位约束缺复核记录", "M03", "缺失")
    if source["power_review"] and not text_value(layout.get("power_constraints_ref")):
        review.flag("电源", "缺少 M15 裕量及去耦约束复核", "M15", "缺失")
    for rule in (source["power_review"] or {}).get("handoff", {}).get("M06", []):
        ref, near = rule["ref"], rule["near"]
        review.distance(f"{ref}/{near}", "M15 去耦器件边缘间距", bodies[ref].distance(bodies[near]),
                        rule["max_mm"], "<=")
    if not layout["current_path"] or not layout["signal_path"]:
        review.flag("流向", "缺电流或信号路径", "K7.1", "缺失")
    for path in (layout["current_path"], layout["signal_path"]):
        if len(path) < 2 or not set(path) <= set(bodies):
            review.flag("流向", "器件路径无效", "K7.1")
        else:
            for a, b in zip(path, path[1:]):
                mutual = set(source["pin_nets"][a].values()) & set(source["pin_nets"][b].values())
                if not any(n and source["networks"][n]["kind"] != "ground" for n in mutual):
                    review.flag(f"{a}/{b}", "路径相邻器件缺少共用的非地网络", "K7.1")
    buck = layout.get("buck")
    if buck:
        path = buck["path"]
        if ([layout["parts"][r]["role"] for r in path] != ["ceramic_in","mosfet","inductor","output_cap"]
                or not any(layout["current_path"][i:i+4] == path for i in range(len(layout["current_path"])))):
            review.flag("Buck", "功率路径顺序不符", "K7.5")
        else:
            review.distance("Buck", "输入陶瓷电容到开关管", bodies[path[0]].distance(bodies[path[1]]),
                            layout["limits"]["switch_cap_mm"], "<=")
            length = sum(bodies[a].centroid.distance(bodies[b].centroid) for a,b in zip(path, path[1:]))
            review.distance("Buck", "功率路径中心距之和", length, buck["max_path_mm"], "<=")
        feedback = LineString([xy(p) for p in buck["feedback"]])
        for ref, part in layout["parts"].items():
            if part["role"] in ("inductor", "diode"):
                review.distance(ref, "反馈与噪声源隔离", feedback.distance(bodies[ref]),
                                layout["limits"]["feedback_mm"])
        if not buck.get("copper_ref") or (buck.get("synchronous") and not buck.get("commutation_ref")):
            review.flag("Buck", "功率铜区或同步换流回路缺记录", "K7.5", "缺失")
    elif any(p["role"] == "ceramic_in" for p in layout["parts"].values()):
        review.flag("Buck", "缺少开关电源布局记录", "K7.5", "缺失")
    ground = layout["ground"]
    freq = source["timing"]["max_mhz"]
    if ((freq < 1 and ground.get("mode") != "single") or (freq > 10 and ground.get("mode") != "multi")
            or (1 <= freq <= 10 and not ground.get("wavelength_review"))):
        review.flag("接地", "缺少对应频段接地依据", "K7.6")
    if not ground.get("analog_join") or not ground.get("return_path_ref"):
        review.flag("接地", "缺少数模地连接或参考面说明", "K7.6", "缺失")


def check_routes(layout, source, routing, board, bodies, obstacles, crystals, review):
    nets = source["networks"]
    rules = routing["rules"]
    required = {n for n, v in nets.items() if v.get("critical") or v["kind"] == "power"}
    required.update(rules["impedance"])
    order = layout["priority"]
    if (not required or not required <= set(order) <= set(nets)
            or len(set(order)) != len(order)):
        review.flag("优先级", "关键网络缺失、未知或重复", "K7.11", "缺失")
    tested = set()
    pads = []
    for point in layout["test_points"]:
        name = point["net"]
        diameter = positive(point["diameter_mm"], "测试点直径")
        review.distance(name, "测试点直径", diameter, 1)
        pad = Point(xy(point["center"])).buffer(diameter/2)
        if (name not in nets or not board.covers(pad) or pad.intersects(obstacles)
                or any(pad.intersects(other) for other in [*pads, *bodies.values()])):
            review.flag(name, "测试点网络或位置无效", "K7.7")
        tested.add(name)
        pads.append(pad)
    for net in sorted(required - tested):
        review.flag(net, "缺关键测试点", "K7.7", "缺失")
    edge = max(1, rules["edge_mm"])
    margins = {"default": edge, "sensitive": max(2, edge),
               "high_speed": round(max(3 * routing["process"]["thickness_mm"], edge), 8)}
    probes = {}
    for name in order:
        path = layout["probes"].get(name)
        if not path or name not in nets:
            review.flag(name, "缺少预布通路径或网络无效", "K7.11", "缺失")
            continue
        spec = nets[name]
        controlled = rules["impedance"].get(name)
        margin = margins["sensitive"] if spec.get("sensitive") else edge
        if controlled or spec.get("high_speed") or spec.get("controlled"):
            margin = max(margin, margins["high_speed"])
        width = positive(path["width_mm"], "线宽")
        if (width < routing["factory"]["min"]["trace_mm"] or
                (controlled and width != controlled.get("width_mm", width))):
            review.flag(name, "预布线宽不符合 M05 规则", "M05")
        ends = path["ends"]
        if len(ends) != 2 or ends[0] == ends[1]:
            raise ValueError("每条候选路径需两个独立焊盘")
        for (ref, pin), index in zip(ends, [0, -1]):
            anchor = xy(layout["parts"][ref]["pads"][pin])
            if (source["pin_nets"][ref][pin] != name or xy(path["points"][index]) != anchor
                    or not bodies[ref].covers(Point(anchor))):
                review.flag(name, "预布路径端点与焊盘或网表不符", "M05")
        # 晶振焊盘可从外缘向外引出，仍禁止从器件下方穿越。
        allowed = [Point(xy(path["points"][i])).buffer(width/2 + 1e-7)
                   for (ref, pin), i in zip(ends, [0, -1])
                   if layout["parts"][ref]["role"] == "crystal"]
        blocked = obstacles.union(crystals.difference(union_all(allowed)))
        probes[name] = route_probe(path, board, margin, blocked)
        if not probes[name]["clear"]:
            review.flag(name, "候选通道触及禁布区或边距不足", "K7.8")
    return margins, probes, pads


def check_evidence(layout, digest, level, review):
    required = {"assembly": ["干涉", "限高", "连接器", "外壳公差链"]}
    if level != "L1":
        required["review"] = ["功能分区", "隔离与回流", "热与装配", "关键器件"]
    visual = layout.get("visual", {})
    if visual.get("available") is False and text_value(visual.get("reason")):
        review.flag("预览", "当前环境无法视觉自检，分区、密度、对称、散热及丝印待查看",
                    "K7.10", "风险", visual["reason"])
    elif visual.get("available") is True:
        required["visual"] = VISUAL
    else:
        review.flag("预览", "缺少预览能力或不可用原因", "K7.10", "缺失")
    for name, checks in required.items():
        record = layout.get(name, {})
        if (record.get("fingerprint") != digest or not text_value(record.get("ref"))
                or record.get("approved") is not True):
            review.flag(name, "缺少本版通过记录或指纹过期", "K7", "缺失")
        for check in checks:
            if record.get("checks", {}).get(check) is not True:
                review.flag(name, check + "未通过复核", "K7", "缺失")


def assess(upstream, layout, board=None, anchors=None):
    kind = upstream["data_kind"]
    if (upstream.get("review_ready") is not True or upstream.get("issues")
            or not upstream.get("handoff")):
        raise ValueError("M05 尚未放行")
    source = upstream["handoff"]["M06"]
    routing = upstream["handoff"]["M07"]
    for field in ("pcb_uuid","rigor_level","networks","pin_nets","stack"):
        if field in routing and routing[field]!=source.get(field):
            raise ValueError("M05 两路交接数据不一致 " + field)
    if source.get("S12"):
        from s12 import layout as check_variant_layout
        check_variant_layout(source["S12"], layout)
    if source.get("S13"):
        from s13 import placement
        placement(source["S13"], layout)
    for ref, rule in source.get("S11", {}).items():
        if "decouple_mm" in rule and not any(
            p["role"] == "decoupling" and p["target"][0] == ref for p in layout["parts"].values()
        ):
            raise ValueError("S11 "+ref+" 缺少去耦定位记录")
    level = source["rigor_level"]
    if (level not in ("L1", "L2", "L3") or kind not in ("fixture", "project")
            or kind != layout["data_kind"] or not text_value(layout["revision"])
            or not text_value(upstream["fingerprint"]) or layout["fingerprint"] != upstream["fingerprint"]
            or not text_value(source["pcb_uuid"]) or layout["pcb_uuid"] != source["pcb_uuid"]):
        raise ValueError("布局版本、来源或 PCB 标识不一致")
    parts = layout["parts"]
    if ({ref: part["package"] for ref, part in parts.items()} != source["packages"]
            or set(parts) != set(source["pin_nets"])):
        raise ValueError("位号或封装与 M05 不一致")
    if kind == "project" and (not anchors or anchors != layout["native_positions"]
                              or set(anchors) != set(parts) or not text_value(layout["calibration_ref"])):
        raise ValueError("原生位置与配准记录不符")
    if board is None:
        board = polygon(layout["outline"])
    elif layout.get("outline") and not polygon(layout["outline"]).equals(board):
        raise ValueError("DXF 与提供的坐标轮廓不符，请确认板框来源")
    if not text_value(layout.get("outline_ref")):
        raise ValueError("需要 M05 板框及结构约束核对记录")
    digest = fingerprint(layout, upstream, board)
    review = Review()
    bodies = {ref: polygon(part["body"]) for ref, part in parts.items()}
    if routing.get("S6"):
        from s6 import placement as topic_placement
        topic_placement(routing["S6"], layout)
    if routing.get("S5"):
        from s5 import placement as flex_placement
        flex_placement(routing["S5"], layout, board)
    holes = union_all([Point(xy(h["center"])).buffer(positive(h["diameter_mm"], "孔径")/2)
                       for h in layout["holes"]])
    if not holes.is_empty and not board.covers(holes):
        review.flag("安装孔", "安装孔越界", "K7.7")
    usage = check_zones(layout, board, bodies, review)
    check_mechanics(layout, board, bodies, holes, review)
    from s3 import placement
    try:
        placement(routing.get("S3", {}), parts, source["pin_nets"])
    except ValueError as exc:
        review.flag("BGA", str(exc), "K20")
    if routing.get("S4") or kind == "project":
        from s4 import plan, placement as review_interfaces
        try:
            ports = plan(source, {**routing, "s4": routing.get("S4", {})})
            review_interfaces(ports, layout)
        except ValueError as exc:
            review.flag("高速接口", str(exc), "K21")
    keepouts, guard = check_critical(layout, bodies, board, source, review)
    check_power(layout, bodies, source, review)
    for area in layout["keepouts"]:
        keepouts.append({"ref": "结构禁布", "polygon": area, "layers": "all", "block": ["tracks"]})
    forbidden = union_all([holes.buffer(1)] + [polygon(k["polygon"]) for k in keepouts
                                               if "copper_void_side" not in k])
    crystals = union_all([polygon(k["polygon"]) for k in keepouts if "copper_void_side" in k])
    margins, probes, test_pads = check_routes(layout, source, routing, board, bodies, forbidden,
                                              crystals, review)
    marks = [xy(p) for p in layout["marks"]]
    occupied = union_all([forbidden, *bodies.values(), *test_pads])
    inset = positive(layout["mark_inset_mm"], "Mark 边距")
    rails, proposed = plan_edges(board, positive(layout["rail_width_mm"], "工艺边"), occupied, inset)
    if (len(marks) != 3 or Polygon(marks).area == 0
            or not Polygon(marks).envelope.contains(board.centroid)
            or any(not board.buffer(-inset).covers(Point(p)) or
                   occupied.distance(Point(p)) + 1e-8 < inset for p in marks)):
        review.flag("Mark", "需要三处分散、不共线且无干涉的标记", "K7.8")
    check_evidence(layout, digest, level, review)
    ready = all(row["level"] == "风险" for row in review.rows)
    hot = [bodies[ref] for ref, p in parts.items() if p.get("heat_source")]
    constraints = {"outline": list(board.exterior.coords), "edge_mm": margins,
                   "holes": layout["holes"], "hole_margin_mm": 1, "areas": keepouts}
    handoff = None
    if ready:
        handoff = {"M07": {**routing, "pcb_uuid": source["pcb_uuid"], "layout_digest": digest,
                           **({"S12": source["S12"]} if source.get("S12") else {}),
                           **({"s13_id": source["S13"]["id"]} if source.get("S13") else {}),
                           "pin_nets": source["pin_nets"], "networks": source["networks"],
                           "stack": source["stack"], "timing": source["timing"], "rigor_level": level,
                           "parts": {r: {k: p[k] for k in ("pads", "role", "size", "bga") if k in p}
                                     for r, p in parts.items()},
                           "native_positions": layout.get("native_positions"),
                           "priority": layout["priority"], "guard_nets": guard,
                           "keepouts": constraints, "probes": probes, "risks": review.rows}}
    return {"data_kind": kind, "review_ready": ready, "revision": layout["revision"],
            "fingerprint": upstream["fingerprint"], "layout_digest": digest,
            "issues": review.rows, "zone_map": layout["zones"], "key_positions": review.distances,
            "proposal": {"rails": rails, "marks": proposed, "keepouts": constraints},
            "metrics": {"area_mm2": round(board.area, 5), "zone_pct": usage, "thermal_mm": spread(hot),
                        "routes": probes, "clear_count": sum(p["clear"] for p in probes.values())},
            "handoff": handoff}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("layout", type=Path, nargs="?")
    parser.add_argument("--example", type=Path, metavar="M05")
    parser.add_argument("--session")
    parser.add_argument("--client", default="lceda-pro")
    parser.add_argument("--snapshot", action="store_true")
    parser.add_argument("--dxf", type=Path)
    parser.add_argument("--layer", default="OUTLINE")
    parser.add_argument("--map", action="store_true", help="将布局分区图以 SVG 输出到标准输出")
    from workflow import arguments, record as record_stage
    args = arguments(parser)
    anchors = None
    if args.example:
        if args.session or args.snapshot:
            parser.error("离线案例不使用工程会话")
        upstream = read_json(args.example)
        if upstream["data_kind"] != "fixture":
            raise ValueError("离线交接须为 fixture")
    else:
        state = read_json(ROOT / ".eda-master/state.json")
        upstream = state["pcb_preflight"]
        if upstream.get("review_ready") is not True:
            print(json.dumps({"stage": "等待实际工程 M05 放行", "review_ready": False,
                              "handoff": None}, ensure_ascii=False))
            return 2 if args.layout or args.snapshot else 0
        source = upstream["handoff"]["M06"]
        sch = state["schematic"]
        if (upstream["data_kind"] != "project" or sch.get("data_kind") != "project"
                or sch["review_ready"] is not True or upstream["fingerprint"] != sch["fingerprint"]
                or source["rigor_level"] != state["rigor_level"]
                or sch["handoff"]["proposal_id"] != state["selection"]["confirmed_id"]
                or source["pin_nets"] != sch["handoff"]["pin_nets"]
                or (sch["handoff"]["next_module"] == "M15" and
                    (not source["power_review"] or source["power_review"] != state.get("power_review")))):
            raise ValueError("M05 交接与当前工程不匹配")
        if not args.session:
            parser.error("需要指定工程会话 --session")
        anchors = positions(args.client, args.session, source["pcb_uuid"])
        if args.snapshot:
            print(json.dumps({"pcb_uuid": source["pcb_uuid"], "native_positions": anchors},
                             ensure_ascii=False, indent=2))
            return 0
    if not args.layout:
        parser.error("需要布局记录")
    board = load_dxf(args.dxf, args.layer) if args.dxf else None
    layout = read_json(args.layout)
    if not args.example:
        from s1 import guard
        guard(state, 6, layout)
        from s2 import guard as emc_guard
        emc = emc_guard(state, 6, layout)
    result = assess(upstream, layout, board, anchors)
    if not args.example and emc:
        result["S2"] = emc
    if args.record_state:
        record_stage(ROOT, state, 6, result)
    if args.map:
        from m06_map import render
        print(render(layout, result))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    return 0 if result["review_ready"] else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError,
            IndexError, ShapelyError, subprocess.SubprocessError) as exc:
        print(f"M06 输入或接口异常：{exc}", file=sys.stderr)
        sys.exit(1)
