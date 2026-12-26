"""跨串阻两侧的差分线筛查。只统计连续 LINE 中心线，不折算孔、器件或传播时间。"""

import math
from collections import defaultdict

from native_checks import number, require


def _path(route):
    from shapely.geometry import LineString

    require(
        route["lines"] and not route["arcs"] and not route["planes"],
        "缺少直线或存在未建模的弧与铺铜",
    )
    graph = defaultdict(set)
    layers = defaultdict(set)
    parts = []

    def edge(a, b):
        require(a != b and b not in graph[a], "重复或零长段")
        graph[a].add(b)
        graph[b].add(a)

    for layer, x, y, X, Y, w in route["lines"]:
        require(
            type(layer) is int and layer > 0 and number(w, "线宽") > 0, "无效铜层或线宽"
        )
        a, b = (number(x, "X"), number(y, "Y")), (number(X, "X"), number(Y, "Y"))
        edge((layer, *a), (layer, *b))
        layers[a].add(layer)
        layers[b].add(layer)
        line = LineString([a, b])
        for other, shape, _ in parts:
            if layer == other and line.intersects(shape):
                require(
                    line.touches(shape) and bool({a, b} & set(shape.coords)),
                    "同层自交、搭接或支线",
                )
        parts.append((layer, line, w))
    for x, y, _, _, kind in route["vias"]:
        at = layers[(x, y)]
        require(kind == "NORMAL" and len(at) == 2, "未建模孔型或过孔未连接两层线端")
        lo, hi = sorted(at)
        edge((lo, x, y), (hi, x, y))
    tips = [a for a, n in graph.items() if len(n) == 1]
    require(len(tips) == 2 and all(len(n) <= 2 for n in graph.values()), "非单一路径")
    seen = set()
    stack = tips[:1]
    while stack:
        v = stack.pop()
        if v not in seen:
            seen.add(v)
            stack.extend(graph[v] - seen)
    require(len(seen) == len(graph), "路径断开或存在独立环路")
    return parts, tips


def series_pair(board, legs, *, ground, max_delta, max_length, return_limit):
    """legs 是两个 (串阻位号, 上游网名, 下游网名)。要求调用者事先确认串阻的装配与功能。"""
    require(
        len(legs) == 2
        and len({r for r, _, _ in legs}) == 2
        and len({n for _, a, b in legs for n in (a, b)}) == 4,
        "重复位号或网络",
    )
    for limit in (max_delta, max_length, return_limit):
        require(number(limit, "阈值") > 0, "阈值须大于零")
    routes = board["routes"]
    require(ground and all(ground not in (a, b) for _, a, b in legs), "参考网无效")
    returns = [
        (x, y)
        for x, y, _, _, tp in routes.get(ground, {}).get("vias", [])
        if tp == "NORMAL"
    ]
    results = []
    geometry = []
    for ref, a, b in legs:
        pins = board["pins"].get(ref, {})
        require(len(pins) == 2 and set(pins.values()) == {a, b}, "串阻端点不符")
        info = []
        lines = []
        via_rows = []
        for net in (a, b):
            route = routes.get(net)
            require(route is not None, "缺失指定路由")
            segments, tips = _path(route)
            lines += segments
            pads = sorted(
                f"{r}.{p}"
                for r, m in board["pins"].items()
                for p, n in m.items()
                if n == net
            )
            require(len(pads) >= 2, "缺少对端")
            for x, y, *_ in route["vias"]:
                gap = min((math.dist((x, y), v) for v in returns), default=None)
                via_rows.append(
                    {
                        "xy": [x, y],
                        "nearest_return_mil": gap,
                        "review": gap is None or gap >= return_limit,
                    }
                )
            info.append(
                {
                    "net": net,
                    "line_mil": math.fsum(s.length for _, s, _ in segments),
                    "widths": sorted({w for _, _, w in segments}),
                    "pads": pads,
                    "tips": tips,
                }
            )
        total = math.fsum(m["line_mil"] for m in info)
        results.append(
            {
                "series": ref,
                "sections": info,
                "vias": via_rows,
                "total_mil": total,
                "over_length": total > max_length,
            }
        )
        geometry.append(lines)
    delta = abs(results[0]["total_mil"] - results[1]["total_mil"])
    main = abs(
        results[0]["sections"][0]["line_mil"] - results[1]["sections"][0]["line_mil"]
    )
    gaps = defaultdict(list)
    for layer, x, w in geometry[0]:
        for other, y, v in geometry[1]:
            if layer == other:
                gaps[layer].append(x.distance(y) - (w + v) / 2)
    return {
        "legs": results,
        "first_delta": main,
        "total_delta": delta,
        "over_delta": delta > max_delta,
        "min_edge_gap_mil": {layer: min(d) for layer, d in gaps.items()},
        "limits_mil": [max_delta, max_length, return_limit],
        "release": False,
    }
