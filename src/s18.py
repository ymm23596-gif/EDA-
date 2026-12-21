"""带负载分压与容差边界。"""

from engineering import fields, interval, outcome, require


def check(data):
    from itertools import product

    fields(data, "vin_v top_ohm bottom_ohm load_ohm allowed_v")
    vin = interval(data["vin_v"])
    resistors = [
        interval(data[key], 1e-15) for key in ("top_ohm", "bottom_ohm", "load_ohm")
    ]
    require(vin[1] > 0, "缺少有效输入电压")
    low, high = interval(data["allowed_v"])
    points = []
    for v, a, b, r in product(vin, *resistors):
        leg = 1 / (1 / b + 1 / r)
        i = v / (a + leg)
        points.append(
            {
                "output_v": i * leg,
                "input_ma": i * 1000,
                "vin_v": v,
                "top_ohm": a,
                "bottom_ohm": b,
                "load_ohm": r,
            }
        )
    minimum = min(points, key=lambda p: p["output_v"])
    maximum = max(points, key=lambda p: p["output_v"])
    margin = min(minimum["output_v"] - low, high - maximum["output_v"])
    return outcome(
        {
            "min_corner": minimum,
            "max_corner": maximum,
            "max_input_ma": max(p["input_ma"] for p in points),
            "margin_v": margin,
        },
        [] if margin >= 0 else ["分压范围超出输入窗口"],
    )
