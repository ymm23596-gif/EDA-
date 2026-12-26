"""M15 多级降压电源。内部单位 V、A、Ω、Hz、µF、µs、℃。"""

import itertools
import math
import random
from graphlib import TopologicalSorter

from m05 import prerequisites
from m10 import digest
from m15_spice import deck, simulate


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def pos(x):
    require(type(x) in (int, float) and math.isfinite(x) and x > 0, "参数须为有限正数")
    return float(x)


def tree(sch, manual, plan):
    h = sch["handoff"]
    gate = prerequisites({**sch, "handoff": {**h, "next_module": "M05"}}, {})
    require(
        not gate
        and not sch.get("issues")
        and manual["review_ready"] is True
        and not manual.get("issues"),
        "M03/M04 尚未放行",
    )
    require(
        sch["data_kind"] == plan["data_kind"] == manual["data_kind"]
        and manual["proposal_id"] == h["proposal_id"]
        and plan["fingerprint"] == sch["fingerprint"],
        "上游版本不符",
    )
    pins = h["pin_nets"]

    def net(site):
        ref, pin = site.rsplit(".", 1)
        value = pins[ref][pin]
        require(value in h["networks"], site + " 无网络")
        return value

    sources = {}
    for site,v in plan["sources"].items():
        rail=net(site)
        voltage=pos(v)
        require(rail not in sources or sources[rail]==voltage,rail+" 同网输入电压互相矛盾")
        sources[rail]=voltage
    stages = {}
    pg = {}
    for a in plan["stages"]:
        ref = a["ref"]
        note = manual["handoff"]["M04"][a["code"]]
        require(
            note["summary"]
            and note["mpn"] == a["mpn"]
            and manual["library_checks"][a["code"]]["ok"] is True,
            ref + " 手册或库校验缺失",
        )
        vin, sw, en, good = [net(ref + "." + a[k]) for k in ("vin", "sw", "en", "pg")]
        ends = list(pins[a["inductor"]].values())
        require(len(ends) == 2 and ends.count(sw) == 1, ref + " 开关节点与电感不符")
        ends.remove(sw)
        out = ends[0]
        require(
            out
            and out not in stages
            and out not in sources
            and good not in pg
            and h["networks"][out]["kind"] in ("power", "adc_supply"),
            "电源输出或 PGOOD 重复或不明",
        )
        pg[good] = out
        stages[out] = dict(
            a, vin_net=vin, en_net=en, pg_net=good, loads=[], manual=note["summary"]
        )
    require(
        stages and sources and len({s["ref"] for s in stages.values()}) == len(stages),
        "缺电源级或位号重复",
    )
    declared = {
        n
        for n, spec in h["networks"].items()
        if spec["kind"] in ("power", "adc_supply")
    }
    require(declared == set(sources) | set(stages), "存在未覆盖电源网或非电源输入")
    graph = {}
    for rail, a in stages.items():
        vin = a["vin_net"]
        enable = a["en_net"]
        require(vin in stages or vin in sources, rail + " 无上游")
        require(enable == vin or enable in pg, rail + " EN 来源未知")
        deps = {vin} if vin in stages else set()
        if enable != vin:
            deps.add(pg[enable])
        graph[rail] = deps
    order = list(TopologicalSorter(graph).static_order())
    volts = sources.copy()
    sites = set()
    for load in plan["loads"]:
        rail = net(load["site"])
        require(rail in stages and load["site"] not in sites, "负载未归属或重复")
        sites.add(load["site"])
        stages[rail]["loads"].append(load)
    for rail in order:
        a = stages[rail]
        vin = volts[a["vin_net"]]
        volts[rail] = pos(a["voltage"])
        require(
            vin > volts[rail] and pos(a["efficiency"]) <= 1, "仅支持降压且效率不超过 1"
        )
        a["input_v"] = vin
        a["dependencies"] = sorted(graph[rail])
        if h["rigor_level"] != "L1":
            require(
                a["reverse_blocked"] is True and a["reverse_basis"].strip(),
                rail + " 倒灌防护依据缺失",
            )
            a["ready_ms"] = max(
                (stages[d]["ready_ms"] for d in graph[rail]), default=0
            ) + pos(a["startup_ms"])
            require(a["ready_ms"] <= pos(a["deadline_ms"]), rail + " 上电超时")
    for rail in reversed(order):
        a = stages[rail]
        require(a["loads"], rail + " 缺负载")
        peak = sum(pos(l["max_a"]) for l in a["loads"])
        delta = sum(pos(l["step_a"]) for l in a["loads"])
        require(
            all(l["step_a"] <= l["max_a"] for l in a["loads"]), rail + " 阶跃超过负载"
        )
        a.update(max_a=peak, step_a=delta)
        if a["vin_net"] in stages:
            ratio = volts[rail] / (a["input_v"] * a["efficiency"])
            stages[a["vin_net"]]["loads"].append(
                {
                    "site": a["ref"] + "." + a["vin"],
                    "max_a": peak * ratio,
                    "step_a": delta * ratio,
                }
            )
    return [(r, stages[r]) for r in order]


def phase(gain, p1, p2):
    require(gain > 1, "无有效环路交越")
    lo, hi = 0, gain * min(p1, p2)
    for _ in range(64):
        f = (lo + hi) / 2
        if math.hypot(1, f / p1) * math.hypot(1, f / p2) < gain:
            lo = f
        else:
            hi = f
    return 180 - math.degrees(math.atan(f / p1) + math.atan(f / p2))


def sweep(a, option, tool):
    v = a["voltage"]
    step = a["step_a"]
    loop = option["loop"]
    gain = pos(loop["dc_gain"])
    require(loop["basis"].strip(), "缺补偿网络依据")
    p1, p2 = [1 / (2 * math.pi * pos(r) * pos(c) * 1e-9) for r, c in loop["rc_ohm_nf"]]
    caps = option["caps"]
    require(caps and len({c["ref"] for c in caps}) == len(caps), "去耦器件缺失或重复")
    cap = sum(pos(c["effective_uf"]) for c in caps) * 1e-6
    esr = 1 / sum(1 / pos(c["esr"]) for c in caps)
    r = pos(a["reg_ohm"])
    limit = pos(a["limit_a"])
    tol = pos(a["tolerance"])
    require(tol < 1, "容差越界")
    rng = random.Random(1501)
    cases = [(0, 0, 0), *itertools.product((-1, 1), repeat=3)]
    cases.extend(tuple(rng.uniform(-1, 1) for _ in range(3)) for _ in range(8))
    rows = []
    for x, y, z in cases:
        c = cap * (1 + x * tol)
        e = esr * (1 + y * tol)
        pole = p2 * (1 + z * tol)
        drop = step * r * (1 - r / (r + e) * math.exp(-5e-6 / ((r + e) * c)))
        recovery = (
            (r + e)
            * c
            * max(
                0,
                math.log(
                    step
                    * r
                    * (1 - math.exp(-5e-6 / ((r + e) * c)))
                    * r
                    / (r + e)
                    / (v * 0.001)
                ),
            )
        )
        row = {
            "phase_deg": phase(gain, p1, pole),
            "drop_mv": drop * 1000,
            "recovery_us": recovery * 1e6,
        }
        if tool and a.get("model") == "incremental-rc-v1":
            netlist = deck(v, step, r, c, e, limit, gain, p1, pole)
            row = simulate(tool, netlist)
            row["deck_id"] = digest(netlist)
        row.update(c_uf=c * 1e6, esr=e, pole_hz=pole)
        rows.append(row)
    checks = {
        "环路相位裕量": lambda w: w["phase_deg"] < 45,
        "负载阶跃跌落": lambda w: w["drop_mv"] > pos(a["max_drop_mv"]),
        "恢复时间": lambda w: (
            w["recovery_us"] > pos(a["max_recovery_us"])
            or ("tool" in w and w["recovery_us"] >= 494)
        ),
        "启动或短路恢复": lambda w: (
            "tool" in w
            and max(abs(w[k] - v) for k in ("startup_v", "restart_v")) > 0.01 * v
        ),
        "短路限流": lambda w: (
            "tool" in w
            and (w["short_a"] > pos(a["short_max_a"]) or w["short_v"] > 0.05 * v)
        ),
    }
    failures = {
        name: [i for i, w in enumerate(rows) if fail(w)]
        for name, fail in checks.items()
    }
    return {
        "rows": rows,
        "failures": {k: v for k, v in failures.items() if v},
        "worst_drop_mv": max(w["drop_mv"] for w in rows),
        "worst_recovery_us": max(w["recovery_us"] for w in rows),
        "min_phase_deg": min(w["phase_deg"] for w in rows),
        "evidence": rows[0].get("tool", "解析估算"),
        "option": option,
    }
