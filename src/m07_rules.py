"""K8/K9 规则与 K14 起点，按模块给定工况检查。"""

import math

from m02 import number, text_value
from m05 import positive, protocol_ohms
from m07_geometry import EPS, MIL, fast

AMPS = (0.2, 0.5, 0.8, 1, 1.2, 1.5, 1.8, 2, 2.2, 2.5, 2.8, 3)
WIDTHS = (
    (4, 6, 11, 15, 20, 26, 35, 39, 45, 54, 63, 70),
    (5, 20, 38, 52, 67, 91, 118, 136, 155, 185, 217, 237),
)


def min_width(amps, inner):
    amps = positive(amps, "载流")
    return next((width * MIL * 1.3 for a, width in zip(AMPS, WIDTHS[inner]) if a >= amps), None)


def power(n, route, source, issues):
    load = route["load"]
    amps = positive(load["amps"], "工作电流")
    drop = float(number(load["drop_pct"], "压降"))
    if (
        drop > positive(load["limit_pct"], "允许压降")
        or load["limit_pct"] > 5
        or not text_value(load["ref"])
    ):
        issues.append(f"{n} 压降超限或缺证据")
    layers = source["stack"]["layers"]
    for t in route["tracks"]:
        idx = t["layer"]
        inner = idx not in (1, len(layers))
        limit = min_width(amps, inner)
        copper = layers[idx - 1]["copper_mm"]
        if (
            limit is None
            or abs(copper - (0.0175 if inner else 0.035)) > EPS
            or load["rise_c"] != (20 if inner else 10)
        ):
            limit = positive(load["verified_width_mm"], "专项核算线宽")
            if not text_value(load.get("calculation_ref")):
                issues.append(f"{n} 超出载流表条件，缺专项核算")
        if t["width"] + EPS < limit:
            issues.append(f"{n} 载流线宽不足，至少 {limit:.5f} mm")
    banks = {}
    for v in route["vias"]:
        capacity = next(
            (
                a
                for h, d, a in ((16, 32, 1.3), (12, 24, 1), (10, 20, 0.8))
                if v["pad_mm"] + EPS >= d * MIL and v["drill_mm"] + EPS >= h * MIL
            ),
            0,
        )
        banks.setdefault(v["bank"], []).append(capacity)
    for capacities in banks.values():
        rating = min(capacities)
        if (
            not rating
            or len(capacities) < 2 * math.ceil(amps / rating)
            or not text_value(load.get("sharing_ref"))
        ):
            issues.append(f"{n} 电源过孔不足或未复核均流")


def signals(n, route, g, issues):
    s = g.s
    spec = s["networks"][n]
    vias, tracks = route["vias"], route["tracks"]
    kind = spec["kind"]
    if kind in ("ground", "power") and tracks:
        power(n, route, s, issues)
    if kind in ("clock", "reset", "analog", "rf", "crystal") and (
        not text_value(route.get("isolation_ref")) or not text_value(route.get("length_ref"))
    ):
        issues.append(f"{n} 缺少隔离或短路径复核")
    if kind == "reset" and not text_value(route.get("rc_ref")):
        issues.append(f"{n} 缺少复位 RC 记录")
    crystal = kind == "crystal" or (
        kind not in ("power", "ground")
        and any(s["parts"][p["ref"]]["role"] == "crystal" for p in route["pads"])
    )
    if crystal and (
        any(not 8 * MIL <= t["width"] <= 12 * MIL for t in tracks)
        or route.get("clearance_mm", 0) < 3
        or number(route.get("skew_mil", 51), "晶振偏差") > 50
        or any(v.get("stub_mil") != 0 for v in vias)
        or (spec.get("mhz", s["timing"]["max_mhz"]) > 50 and not spec.get("controlled"))
    ):
        issues.append(f"{n} 晶振线宽、净空或等长不符")
    if n in s["guard_nets"] or kind in ("clock", "rf") or crystal:
        guard = route.get("guard", {})
        pitch = positive(guard.get("pitch_mm", 1), "地孔间距")
        if (
            not text_value(guard.get("ref"))
            or guard.get("both_sides") is not True
            or pitch > (100 if crystal else 500) * MIL + EPS
            or (crystal and pitch < 50 * MIL - EPS)
            or pitch >= positive(guard.get("wavelength_mm", 1), "波长") / 20
            or guard.get("gap_mm", 0) < 4 * max((t["width"] for t in tracks), default=0)
        ):
            issues.append(f"{n} 包地间距或双侧地孔不符")
    if "meander" in route:
        m = route["meander"]
        w = max((t["width"] for t in tracks), default=0)
        if (
            not w
            or not text_value(m.get("timing_ref"))
            or m["amplitude_mm"] < 3 * w
            or m["pitch_mm"] < 4 * w
            or m.get("within_pair_first") is not True
        ):
            issues.append(f"{n} 蛇形补偿不合规")
    if "finger" in route:
        f = route["finger"]
        if (
            f["window"] != "full"
            or f["void"] != "all"
            or f["edge_mm"] < 3
            or abs(f["width_ratio"] - 1.1) > EPS
            or not text_value(f.get("ref"))
        ):
            issues.append(f"{n} 金手指不合规")
    for via in vias:
        if via["kind"] != "PTH" and not text_value(via.get("span_ref")):
            issues.append(f"{n} 盲埋孔缺层跨度复核")
    if not fast(spec):
        return
    if len(vias) > 2:
        issues.append(f"{n} 高速换层超过两次")
    if not text_value(route.get("plane_ref")):
        issues.append(f"{n} 缺参考平面复核")
    for idx in {t["layer"] for t in tracks}:
        ref = g.layers[idx - 1].get("reference")
        if (
            not ref
            or g.layers[ref - 1]["role"] != "GND"
            or not g.layers[ref - 1].get("continuous")
            or not g.layers[idx - 1].get("high_speed")
        ):
            issues.append(f"{n} 无连续地参考层")
    if route["split"] is not False:
        bridge = route.get("bridge", {})
        if (
            spec.get("pair")
            or sorted(bridge.get("nf", [])) != [10, 100]
            or bridge.get("spacing_mm", 99) > 12.7
            or not text_value(bridge.get("ref"))
        ):
            issues.append(f"{n} 跨分割或桥接不合规")
    for net, v, p in g.vias:
        if net != n:
            continue
        if not any(
            s["networks"][m]["kind"] == "ground"
            and q.distance(p) < 50 * MIL - EPS
            and a["span"][0] <= v["span"][0]
            and a["span"][1] >= v["span"][1]
            for m, a, q in g.vias
        ):
            issues.append(f"{n} 换层缺近邻回流孔")
        stub = number(v["stub_mil"], "残桩")
        if stub >= 10 or (
            spec.get("rate_gbps", s["timing"]["rate_gbps"]) >= 5
            and v["kind"] == "PTH"
            and (not text_value(v.get("backdrill_ref")) or "背钻" not in s["process"]["special"])
        ):
            issues.append(f"{n} 高速过孔残桩或背钻不合规")
    rule = s["rules"]["impedance"].get(n)
    if not rule:
        issues.append(f"{n} 缺阻抗要求")
        return
    protocol = spec.get("protocol")
    target = rule["target_ohm"]
    expected = protocol_ohms(protocol) if spec.get("pair") else None
    if (
        not spec.get("pair")
        and target != 50
        or expected
        and expected != target
        or protocol == "PCIe"
        and not 85 <= target <= 100
        or abs(positive(route["ohm"], "阻抗") / target - 1) * 100 > min(10, rule["tolerance_pct"]) + EPS
        or not text_value(route.get("impedance_ref"))
    ):
        issues.append(f"{n} 阻抗超限或缺依据")
    if any(t["layer"] != rule["layer"] for t in tracks) and not text_value(
        route.get("layer_impedance_ref")
    ):
        issues.append(f"{n} 换层后缺新层阻抗复核")


def differential(g, routes, lengths, issues):
    skew = {}
    for n, spec in g.s["networks"].items():
        m = spec.get("pair")
        if not m:
            if spec["kind"] == "differential":
                issues.append(f"{n} 缺少差分配对")
            continue
        if m == n or g.s["networks"].get(m, {}).get("pair") != n:
            raise ValueError("差分配对不互指")
        if n > m:
            continue
        a, b = routes[n], routes[m]
        name = n + "/" + m
        delta = abs(lengths[n] - lengths[m]) / MIL
        skew[name] = round(delta, 6)
        if delta > 5 + EPS:
            issues.append(f"{name} 差分偏差超过 5mil")
        if not lengths[n] or g.coupled[n, m] + EPS < 0.6 * max(lengths[n], lengths[m]):
            issues.append(f"{name} 可核实的同向耦合不足 60%")

        def sequence(r):
            layers = [t["layer"] for t in r["tracks"]]
            return [x for i, x in enumerate(layers) if not i or x != layers[i - 1]]

        if (
            sequence(a) != sequence(b)
            or [v["span"] for v in a["vias"]] != [v["span"] for v in b["vias"]]
            or (a["vias"] and not text_value(a.get("symmetry_ref")))
        ):
            issues.append(f"{name} 层序或过孔对称性不符")
    return skew
