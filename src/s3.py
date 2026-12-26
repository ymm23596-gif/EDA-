"""K20。所有几何计算使用毫米，检查显式声明的扇出与原生读回交接。"""

import controller
import json
import math
from itertools import combinations
from pathlib import Path

MIL = 0.0254
EPS = 1e-7
CASE = Path(__file__).resolve().parents[1] / "tests/case-20-s3-bga"
PLANS = {
    1: ("对角", ("PTH",), 2, 4),
    0.8: ("对角", ("blind", "PTH"), 4, 6),
    0.65: ("狗骨", ("blind", "buried"), 6, 8),
    0.5: ("狗骨", ("laser",), 8, None),
    0.4: ("盘中孔", ("laser",), None, None),
    0.35: ("盘中孔", ("laser",), 8, None),
}


def require(ok, msg):
    if not ok:
        raise ValueError("S3 " + msg)


def number(x):
    require(type(x) in (int, float) and math.isfinite(x) and x >= 0, "尺寸无效")
    return x


def positive(x):
    require(number(x) > 0, "尺寸须为正值")
    return x


def text(x):
    return isinstance(x, str) and bool(x.strip())


def plan(source, pcb):
    from unicodedata import normalize
    specs = pcb.get("bga", {})
    require(isinstance(specs,dict),"BGA 球距表须按位号索引")
    detected = {
        ref for ref, name in source["packages"].items() if "BGA" in normalize("NFKC",str(name)).upper().replace(" ","")
    }
    require(
        detected <= set(specs) and set(specs) <= set(source["packages"]),
        "BGA 位号与球距表不符",
    )
    return {ref: device(ref, spec, source, pcb) for ref, spec in specs.items()}


def device(ref, d, source, pcb):
    pitch = positive(d["pitch_mm"])
    pad = positive(d["pad_mm"])
    require(
        pad < pitch and text(d["datasheet"]) and text(d["factory_ref"]),
        ref + " 缺焊盘或板厂依据",
    )
    tier = min(1, pitch)
    require(tier in PLANS, ref + " 球距没有 K20 档位，请单独评审")
    mode, kinds, lo, hi = PLANS[tier]
    layers = pcb["stack"]["layers"]
    count = len(layers)
    process = source["process"]
    require(
        count == process["layers"]
        and count >= 2
        and (not lo or count >= lo)
        and (not hi or count <= hi),
        ref + " 层数不符",
    )
    require(mode == d["mode"], ref + " 扇出方式不符")
    ix = d["via_index"]
    require(type(ix) is int and 0 <= ix < len(pcb["vias"]), ref + " 过孔规格索引无效")
    v = pcb["vias"][ix]
    kind = v["kind"]
    require(kind in kinds and kind in pcb["factory"]["via_types"], ref + " 孔型不匹配")
    if kind != "PTH":
        require(
            "HDI" in process["special"] and source["rigor_level"] != "L1",
            ref + " 未确认 HDI 或分级不支持",
        )
    if pitch == 0.4:
        # 焊盘尺寸由本器件手册、盘中孔外径、相邻净距和板厂能力共同限定。
        require(d.get("hdi_order") == 1, ref + " 需一阶 HDI 记录")
    r = pcb["rules"]
    via = positive(v["pad_mm"])
    hole = positive(v["drill_mm"])
    ring = (via - hole) / 2
    require(
        ring + EPS >= positive(r["ring_mm"])
        and hole >= positive(pcb["factory"]["min_drill_mm"][kind]),
        ref + " 孔环或钻孔不符",
    )
    space = positive(r["space_mm"])
    width = positive(r["trace_mm"])
    require(pitch - pad + EPS >= space, ref + " 相邻焊盘净距不足")
    inpad = mode == "盘中孔"
    require(bool(v.get("in_pad")) == inpad, ref + " 盘中孔配置不符")
    gap = 0 if inpad else pitch / math.sqrt(2) - (pad + via) / 2
    if ring + EPS < 0.15:
        factory = pcb["factory"]
        require(
            kind != "PTH"
            and text(factory.get("exceptions", {}).get("ring_mm"))
            and ring + EPS >= positive(factory["min"]["ring_mm"]),
            ref + " 小孔环缺板厂依据",
        )
    if inpad:
        require(via <= pad + EPS, ref + " 过孔外径放不进焊盘")
    else:
        require(gap + EPS >= space, ref + " 孔环无法放入对角通道")
        if mode == "狗骨":
            require(
                gap + EPS >= 8 * MIL
                and width <= 6 * MIL + EPS
                and pitch / math.sqrt(2) <= 2 * pad + EPS,
                ref + " 颈线或 8mil 净距无法满足",
            )
    stub = number(d["stub_limit_mil"])
    require(stub < 10 and text(d["stub_ref"]), ref + " 残桩限制或依据不符")
    fill = None
    if inpad:
        fill = d["fill"]
        require(
            fill in ("填树脂", "填铜")
            and fill in pcb["factory"].get("fills", [])
            and all(
                v.get(k) is True for k in ("sequential", "filled_plated", "planarized")
            ),
            ref + " 顺序压合、填孔电镀或平整化缺失",
        )
    if pitch == 0.35:
        signals = [i + 1 for i, l in enumerate(layers) if l["role"] == "SIG"]
        require(
            len(signals) >= 2
            and d["escape_layers"] == signals[:2]
            and text(d["island_review"]),
            ref + " 需核实 SIG1/SIG2 和中心孤岛",
        )
        for layer in signals[:2]:
            i = layers[layer - 1]["reference"]
            require(
                type(i) is int
                and abs(i - layer) == 1
                and 1 <= i <= count
                and layers[i - 1]["role"] == "GND"
                and layers[i - 1]["continuous"] is True,
                ref + " 非连续地参考",
            )
    goal = 2 if pitch >= 1 else 1
    capacity = max(0, math.floor((pitch - pad - space + EPS) / (width + space)))
    requested = d["between"]
    require(
        type(requested) is int and 0 <= requested <= min(goal, capacity),
        ref + " 线宽与间距无法容纳计划出线数",
    )
    pins = source["pin_nets"][ref]
    require(
        set(d["balls"]) == {pin for pin, net in pins.items() if net},
        ref + " 已接球位未全部声明",
    )
    require(
        all(x in ("direct", "via") for x in d["balls"].values()),
        ref + " 球位出线标记无效",
    )
    return {
        **d,
        "via": v,
        "ring_mm": round(ring, 6),
        "gap_mm": round(gap, 6),
        "goal": goal,
        "capacity": capacity,
        "fill": fill,
    }


def placement(plans, parts, pins):
    require(
        {ref for ref, p in parts.items() if p.get("bga")} == set(plans),
        "M06 的 BGA 标记与 M05 不一致",
    )
    for ref, d in plans.items():
        pads = parts[ref]["pads"]
        require(set(pads) == set(pins[ref]) and len(pads) >= 2, ref + " 球位坐标不全")
        pitch = d["pitch_mm"]
        require(
            all(
                len(p) == 2
                and all(type(x) in (float, int) and math.isfinite(x) for x in p)
                for p in pads.values()
            ),
            "球位坐标异常",
        )
        minimum = min(math.dist(a, b) for a, b in combinations(pads.values(), 2))
        require(abs(minimum - pitch) <= EPS, ref + " 实际最小球距不符")


def routing(source, routes):
    plans = source.get("S3", {})
    placement(plans, source["parts"], source["pin_nets"])
    results = []
    for ref, d in plans.items():
        for pin, method in d["balls"].items():
            net = source["pin_nets"][ref][pin]
            route = routes[net]
            site = ref + "." + pin
            pads = [p for p in route["pads"] if p["ref"] == ref and p["pin"] == pin]
            require(len(pads) == 1, site + " 焊盘缺失或重复")
            pad = pads[0]
            xy = pad["xy"]
            layer = pad["layer"]
            require(
                math.dist(xy, source["parts"][ref]["pads"][pin]) <= EPS
                and abs(positive(pad["width"]) - d["pad_mm"]) <= EPS,
                site + " 焊盘几何不一致",
            )
            tracks = [
                t
                for t in route["tracks"]
                if t["layer"] == layer and xy in (t["a"], t["b"])
            ]
            if d["pitch_mm"] == 0.35 and source["networks"][net]["kind"] not in (
                "ground",
                "power",
            ):
                spec = source["networks"][net]
                target = (
                    100 if spec.get("pair") or spec["kind"] == "differential" else 50
                )
                require(
                    source["rules"]["impedance"][net]["target_ohm"] == target
                    and route.get("split") is False
                    and route.get("center_island") is False,
                    site + " 阻抗或参考面未通过",
                )
                require(
                    any(
                        t["layer"] in d["escape_layers"] and (xy in (t["a"], t["b"]))
                        for t in route["tracks"]
                    ),
                    site + " 未在指定层出线",
                )
            if method == "direct":
                require(
                    tracks and not any(v["xy"] == xy for v in route["vias"]),
                    site + " 直接出线不符",
                )
                results.append({"site": site, "mode": "direct"})
                continue
            end = xy
            if d["mode"] != "盘中孔":
                require(len(tracks) == 1, site + " 扇出段不唯一")
                t = tracks[0]
                end = t["b"] if t["a"] == xy else t["a"]
                require(
                    not t.get("angle")
                    and all(
                        abs(abs(x - y) - d["pitch_mm"] / 2) <= EPS
                        for x, y in zip(xy, end)
                    ),
                    site + " 非对角扇出",
                )
                if d["mode"] == "狗骨":
                    neck = t.get("neck") or {}
                    require(
                        neck.get("ref") == ref
                        and text(neck.get("ref_doc"))
                        and 4 * MIL - EPS <= positive(t["width"]) <= 6 * MIL + EPS
                        and math.dist(xy, end) <= 2 * d["pad_mm"] + EPS
                        and 15 <= number(neck["taper_deg"]) <= 30,
                        site + " 颈线不符合 K20",
                    )
            vias = [v for v in route["vias"] if v["xy"] == end and layer in v["span"]]
            require(len(vias) == 1, site + " 缺少对应层的唯一过孔")
            v = vias[0]
            require(
                all(v[k] == d["via"][k] for k in ("kind", "pad_mm", "drill_mm")),
                site + " 孔型或孔径变化",
            )
            lo, hi = v["span"]
            count = len(source["stack"]["layers"])
            require(
                1 <= lo < hi <= count and layer in (1, count),
                site + " 孔跨度与贴装面不符",
            )
            if v["kind"] == "PTH":
                require((lo, hi) == (1, count), site + " 通孔未贯穿")
            else:
                require(
                    (lo, hi) != (1, count) and v["kind"] != "buried",
                    site + " 外层焊盘不能直连纯埋孔",
                )
                if d["pitch_mm"] == 0.4:
                    require(hi - lo == 1, site + " 一阶激光孔层跨度不符")
            require(number(v["stub_mil"]) <= d["stub_limit_mil"], site + " 残桩超限")
            distance = math.dist(xy, end)
            gap = distance - (pad["width"] + v["pad_mm"]) / 2
            if d["mode"] == "狗骨":
                require(
                    gap + EPS >= 8 * MIL
                    and abs(gap - number(neck["pad_via_gap_mm"])) <= 0.0001,
                    site + " 坐标净距与填报值不符",
                )
            results.append(
                {
                    "site": site,
                    "mode": d["mode"],
                    "net": net,
                    "via_xy": end,
                    "span": v["span"],
                    "offset_mm": round(distance, 6),
                    "gap_mm": round(gap, 6) if distance else None,
                    "stub_mil": v["stub_mil"],
                }
            )
    return results


def manufacture(state, record):
    plans = state["pcb_preflight"]["handoff"]["M07"].get("S3", {})
    notes = {}
    for ref, d in plans.items():
        if d["fill"]:
            require(
                record.get("bga_fill", {}).get(ref) == d["fill"],
                ref + " 制造备注缺少或写错填孔工艺",
            )
            notes[ref] = d["fill"]
    return notes


def example():
    data = controller.loads((CASE / "input.json").read_text(encoding="utf8"))
    plans = plan(data["source"], data["pcb"])
    combined = {**data["source"], **data["pcb"], "S3": plans, "parts": data["parts"]}
    rows = routing(combined, data["routes"])
    return {"来源": "合成局部扇出", "方案": plans, "球位": rows, "板厂实测": False}


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--example", action="store_true", required=True)
    parser.parse_args()
    print(json.dumps(example(), ensure_ascii=False, indent=2))
