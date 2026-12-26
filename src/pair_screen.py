"""显式差分对与点到点长度复核。输入仅来自同版编辑器快照，长度为 mil。"""

import json
import math
from collections import defaultdict

from native_checks import number, require


def audit_pairs(rows, board, lengths, references):
    groups = defaultdict(dict)
    used = set()
    for kind, key, item in rows:
        if kind != "NET" or not item.get("differentialName"):
            continue
        pair = item["differentialName"]
        net = json.loads(key)[1]
        sign = item.get("isPositiveNet")
        require(
            net and net not in used and type(sign) is bool and sign not in groups[pair],
            "差分成员或极性重复",
        )
        used.add(net)
        groups[pair][sign] = net
    require(groups and not references.keys() - groups.keys(), "缺失指定差分对")
    endpoints = defaultdict(list)
    for ref, pins in board["pins"].items():
        for pin, n in pins.items():
            if n:
                endpoints[n].append(f"{ref}.{pin}")

    def metric(net):
        route = board["routes"].get(net, {})
        lines = route.get("lines", [])
        value = lengths.get(net)
        if value is not None:
            require(number(value, net) >= 0, "负长度")
        pure = not route.get("arcs") and not route.get("planes")
        planar = sum(math.hypot(x - X, y - Y) for _, x, y, X, Y, _ in lines)
        ok = bool(
            value
            and lines
            and pure
            and len(endpoints[net]) == 2
            and abs(planar - value) <= 0.01
        )
        return {
            "net": net,
            "terminals": sorted(endpoints[net]),
            "mil": value,
            "lines_mil": round(planar, 5),
            "layers": sorted({l[0] for l in lines}),
            "vias": len(route.get("vias", [])),
            "comparable": ok,
        }

    out = []
    for pair, table in sorted(groups.items()):
        require(set(table) == {True, False}, "差分对缺少成员")
        p, n = metric(table[True]), metric(table[False])
        ref = references.get(pair)
        if ref is not None:
            require(number(ref, pair) > 0, "无效参考值")
        delta = (
            abs(p["mil"] - n["mil"]) if p["comparable"] and n["comparable"] else None
        )
        out.append(
            {
                "pair": pair,
                "positive": p,
                "negative": n,
                "delta_mil": delta,
                "reference": ref,
                "over": delta > ref if ref is not None and delta is not None else None,
                "via_mismatch": p["vias"] != n["vias"],
                "release": False,
            }
        )
    return out


def lane_spans(lengths, groups):
    """按调用者给出的分组逐一比较，缺线、零长保持待核。"""
    results = []
    for name, signal, ref, limit in groups:
        require(
            signal and ref and not set(signal) & set(ref) and number(limit, name) > 0,
            "检查分组",
        )
        missing = sorted(
            n
            for n in signal + ref
            if lengths.get(n) is None or number(lengths[n], n) <= 0
        )
        row = {"group": name, "missing": missing, "reference": limit, "over": None}
        if not missing:
            d, a, b = max(
                (abs(lengths[a] - lengths[b]), a, b) for a in signal for b in ref
            )
            row.update(delta_mil=d, endpoints=[a, b], over=d > limit)
        results.append(row)
    return results
