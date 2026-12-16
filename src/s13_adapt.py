"""跨板端口校核、受控参数重算和局部摆位。单位为 V、A、Hz、Ω、nF、mm。"""

import re
from math import dist

from m02 import text_value
from m10 import digest
from s12 import calculate, number
from s13_source import need


def interfaces(ports, target):
    names, margins = {}, {}
    need(ports.keys() == target.keys(), "移植端口不齐")
    for name, p in ports.items():
        t = target[name]
        net = t["net"]
        need(
            text_value(net)
            and net not in names.values()
            and p["kind"] == t["kind"]
            and text_value(p["basis"])
            and text_value(t["basis"]),
            name + " 类型、依据或端口映射不符",
        )
        names[name] = net
        if p["kind"] == "supply":
            lo, hi = map(number, t["range_v"])
            need(0 < lo <= hi, "供电范围不合法")
            margins[net] = {
                "供电下限余量 V": lo - number(p["min_v"]),
                "供电上限余量 V": number(p["max_v"]) - hi,
            }
        elif p["kind"] == "control":
            need(
                number(t["vol_max"]) < number(t["voh_min"]) <= number(t["max_v"])
                and number(p["vil_max"]) < number(p["vih_min"]) <= number(p["max_v"]),
                name + " 电平上下界矛盾",
            )
            need(
                p["protocol"] == t["protocol"] and p["active"] == t["active"],
                name + " 协议或有效极性改变，需补充适配电路",
            )
            margins[net] = {
                "高电平余量 V": number(t["voh_min"]) - number(p["vih_min"]),
                "低电平余量 V": number(p["vil_max"]) - number(t["vol_max"]),
                "输入耐压余量 V": number(p["max_v"]) - number(t["max_v"]),
            }
        elif p["kind"] == "output":
            need(
                number(p["min_v"]) <= number(t["target_v"]) <= number(p["max_v"]),
                name + " 输出轨超出允许范围",
            )
        else:
            need(p["kind"] in ("ground", "signal"), "未知接口类型")
    need(all(v >= 0 for group in margins.values() for v in group.values()), "供电或控制电平不兼容")
    return names, {
        key: {name: round(v, 10) for name, v in group.items()} for key, group in margins.items()
    }


def protection(rule, conditions, rail, catalog, original):
    working = number(rail["range_v"][1], True)
    pulse, limit = (number(conditions[k], True) for k in ("pulse_a", "limit_v"))
    need(text_value(conditions["waveform"]) and text_value(conditions["basis"]), "缺少浪涌依据")
    options = []
    for code in rule["choices"]:
        p = catalog[code]
        if (
            p["waveform"] != conditions["waveform"]
            or p["footprint"] != original["footprint"]
            or p["polarity"] != original["polarity"]
            or p["lifecycle"] != "active"
        ):
            continue
        # 取同波形下不小于目标峰值的手册钳位上界，禁止外推。
        v, i, c = (number(p[k], True) for k in ("standoff_v", "rated_a", "clamp_v"))
        if working < v <= c < limit and i >= pulse:
            options.append((c, v, code))
    need(options, rule["ref"] + " 无同波形、同极性且有足够裕量的保护件")
    clamp, stand, code = min(options)
    return code, {
        "ref": rule["ref"],
        "kind": "protection",
        "basis": conditions["basis"] + " / " + catalog[code]["datasheet"],
        "formula": f"VRWM > {working:g} V，IPP ≥ {pulse:g} A，VC < {limit:g} V",
        "rationale": "同封装及脉冲波形内选钳位上界最低的合格件",
        "headroom_v": limit - clamp,
        "standoff_margin_v": stand - working,
        "pulse_margin_a": catalog[code]["rated_a"] - pulse,
    }


def place(t, components):
    from shapely import Point, box, union_all

    from m06 import ZONES
    from m06_geometry import polygon, xy

    board = polygon(t["outline"])
    zones = {k: polygon(v) for k, v in t["zones"].items()}
    need(all(k in ZONES and board.covers(v) for k, v in zones.items()), "分区越界或名称不符合 M06")
    need(
        all(a == b or not zones[a].intersection(zones[b]).area for a in zones for b in zones),
        "分区重叠",
    )
    occupied = [polygon(v) for v in t["occupied"] + t["keepouts"]]
    occupied += [
        Point(xy(h["center"])).buffer(number(h["diameter_mm"], True) / 2 + 1) for h in t["holes"]
    ]
    gap, step = number(t["gap_mm"], True), number(t["step_mm"], True)
    anchor = xy(t["anchor"])
    bodies, layout = {}, {}
    for ref, p in components.items():
        zone = zones[p["zone"]]
        w, h = (number(n, True) / 2 for n in p["body_mm"])
        left, bottom, right, top = zone.bounds
        nx, ny = int((right - left) / step) + 1, int((top - bottom) / step) + 1
        need(nx * ny <= 250000, "请缩小搜索分区或调整摆位栅格")
        shared = [
            s.centroid.coords[0]
            for r, s in bodies.items()
            if (set(p["pins"].values()) & set(components[r]["pins"].values())) - {None}
        ]

        def score(point, shared=shared):
            return (sum(dist(point, center) for center in shared) + dist(point, anchor), point)

        points = ((left + j * step, bottom + k * step) for j in range(nx) for k in range(ny))
        for x, y in sorted(points, key=score):
            body = box(x - w, y - h, x + w, y + h)
            if (
                zone.covers(body)
                and body.distance(board.boundary) >= 1.5
                and all(body.distance(o) >= gap for o in occupied)
            ):
                break
        else:
            raise ValueError("S13 " + ref + " 在当前分区与栅格下无可用位置")
        bodies[ref] = body
        occupied.append(body)
        pads = {k: [x + dx, y + dy] for k, (dx, dy) in ((k, xy(v)) for k, v in p["pads"].items())}
        need(all(body.covers(Point(q)) for q in pads.values()), ref + " 焊盘中心超出声明包络")
        layout[ref] = {
            "zone": p["zone"],
            "role": p["role"],
            "body": list(body.bounds),
            "package": p["package"],
            "pads": pads,
            "center": [x, y],
        }
    area = union_all(list(bodies.values())).envelope.area
    return layout, {
        "envelope_mm2": round(area, 5),
        "fill_pct": round(100 * sum(s.area for s in bodies.values()) / area, 2),
    }


def adapt(req, asset):
    t, catalog = req["target"], req["catalog"]
    need(all(code == p["code"] for code, p in catalog.items()), "目录料号不一致")
    names, margins = interfaces(asset["ports"], t["ports"])
    refs = t["refs"]
    need(
        set(refs) == set(asset["topology"])
        and len(set(refs.values())) == len(refs)
        and not set(refs.values()) & set(t["existing_refs"])
        and all(re.fullmatch("[A-Za-z]+[1-9][0-9]*", v) for v in refs.values()),
        "位号冲突或缺失",
    )
    need(
        text_value(t["namespace"])
        and t["requirements_baseline"]
        and text_value(t["version"])
        and text_value(t["board"])
        and text_value(t["project"]),
        "缺少目标板身份或基线",
    )
    internal = {
        n for p in asset["topology"].values() for n in p["pins"].values() if n and n not in names
    }
    for net in sorted(internal):
        new = t["namespace"] + "_" + net
        need(new not in names.values() and new not in t["existing_nets"], "内部网络与目标冲突")
        names[net] = new
    changes, parts = [], asset["parts"].copy()
    rules = asset["rules"]
    changed = {r["ref"] for r in rules}
    need(
        len(changed) == len(rules)
        and not any(r.get("fixed") in changed or r.get("chip") in changed for r in rules),
        "重算依赖冲突",
    )
    for rule in rules:
        ref, kind = rule["ref"], rule["kind"]
        old = parts[ref]
        port = t["ports"][rule["port"]]

        def attached(r):
            return set(asset["topology"][r]["pins"].values()) - {None}

        grounds = {n for n, p in asset["ports"].items() if p["kind"] == "ground"}
        if kind == "protection":
            need(
                port["kind"] == "supply"
                and rule["port"] in attached(ref)
                and attached(ref) & grounds,
                "保护件未跨接指定电源与地",
            )
            code, row = protection(rule, t["conditions"][ref], port, catalog, old)
        else:
            need(kind in ("divider", "filter_C", "filter_R"), "未覆盖的外围拓扑")
            common = (attached(ref) & attached(rule["fixed"]) & attached(rule["chip"])) - set(
                asset["ports"]
            )
            need(len(common) == 1, "分压或滤波节点未接入指定芯片")
            upper, lower = (rule["fixed"], ref) if kind == "filter_C" else (ref, rule["fixed"])
            need(
                rule["port"] in attached(upper) and attached(lower) & grounds,
                "外围与指定端口或地不符",
            )
            if kind == "divider":
                need(port["kind"] == "output", "反馈目标不是输出轨")
                goal = port["target_v"]
            else:
                goal = t["conditions"][ref]["cutoff_hz"]
            code, row = calculate(dict(rule, target=goal), parts[rule["chip"]], parts, catalog)
        new = catalog[code]
        need(
            new["footprint"] == old["footprint"]
            and new["pads"] == old["pads"]
            and new["package"] == old["package"],
            "跨封装更改需先完成 S12",
        )
        parts[ref] = new
        changes.append(dict(row, before=old["code"], after=code, target_ref=refs[ref]))
    components = {}
    for ref, part in parts.items():
        need(
            part["lifecycle"] == "active"
            and text_value(part["datasheet"])
            and text_value(part["library_ref"])
            and part == catalog[part["code"]],
            ref + " 选型或库依据失效",
        )
        pins = {k: names[n] if n else None for k, n in asset["topology"][ref]["pins"].items()}
        components[refs[ref]] = dict(part, pins=pins, zone=t["zones_by_ref"][ref])
    # 按原始规则明确的优先级安放主件，不能依赖 JSON 字段的迭代顺序。
    order = t["placement_order"]
    need(set(order) == set(refs) and len(order) == len(refs), "摆位顺序不完整")
    layout, metrics = place(t, {refs[k]: components[refs[k]] for k in order})
    result = {
        "data_kind": req["data_kind"],
        "asset_id": digest(asset),
        "source_grade": asset["grade"],
        "host_digest": digest(req.get("host")),
        "grade": "参考级",
        "name": asset["name"],
        "target": t,
        "components": components,
        "net_map": names,
        "layout": layout,
        "metrics": metrics,
        "margins": margins,
        "calculations": changes,
    }
    return dict(result, id=digest(result))
