"""有负载与双向漏电的分压区间复核。"""

from itertools import product

from engineering import exact, fields, interval, outcome, require


def check(data):
    fields(data, "vin_v top_ohm bottom_ohm load_ohm allowed_v", "leakage_ua")
    vin = interval(data["vin_v"])
    resistors = [
        interval(data[key], 1e-15) for key in ("top_ohm", "bottom_ohm", "load_ohm")
    ]
    require(vin[1] > 0, "缺少有效输入电压")
    low, high = map(exact, interval(data["allowed_v"]))
    leakage = interval(data["leakage_ua"], -1e15) if "leakage_ua" in data else (0,)
    points = []
    # 正电流从分压节点流出。固定其它变量时电压对单一电阻为分式线性，极值在端点。
    for v, a, b, r, ua in product(vin, *resistors, leakage):
        node = (exact(v) / exact(a) - exact(ua) / 1000000) / (
            1 / exact(a) + 1 / exact(b) + 1 / exact(r)
        )
        current = (exact(v) - node) / exact(a)
        points.append(
            (
                node,
                {
                    "output_v": float(node),
                    "input_ma": float(current * 1000),
                    "vin_v": v,
                    "top_ohm": a,
                    "bottom_ohm": b,
                    "load_ohm": r,
                    "leakage_ua": ua,
                },
            )
        )
    minimum = min(points, key=lambda p: p[0])
    maximum = max(points, key=lambda p: p[0])
    margin = min(minimum[0] - low, high - maximum[0])
    return outcome(
        {
            "min_corner": minimum[1],
            "max_corner": maximum[1],
            "corner_count": len(points),
            "min_input_ma": min(row["input_ma"] for _, row in points),
            "max_input_ma": max(row["input_ma"] for _, row in points),
            "margin_v": float(margin),
        },
        [] if margin >= 0 else ["分压范围超出输入窗口"],
    )
