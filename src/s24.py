"""RC 阈值到达时间。"""

import math

from engineering import exact, fields, interval, num, outcome, require


def check(data):
    fields(data, "from_v to_v threshold_v r_ohm c_nf window_us")
    a, b = map(exact, [num(data["from_v"], -1e15), num(data["to_v"], -1e15)])
    low, high = map(exact, interval(data["threshold_v"], -1e15))
    require(min(a, b) < low <= high < max(a, b), "阈值不可达")
    rs = interval(data["r_ohm"], 1e-15)
    cs = interval(data["c_nf"], 1e-15)
    limits = interval(data["window_us"])

    def factor(value):
        ratio = (value - a) / (b - a)
        return (
            -math.log1p(-float(ratio)) if ratio <= 0.5 else -math.log(float(1 - ratio))
        )

    factors = sorted(factor(v) for v in (low, high))
    r_low = limits[0] * 1000 / (cs[0] * factors[0])
    r_high = limits[1] * 1000 / (cs[1] * factors[1])
    first, last = (r * c * f / 1000 for r, c, f in zip(rs, cs, factors, strict=True))
    margin = min(first - limits[0], limits[1] - last)
    return outcome(
        {
            "edge": "rising" if a < b else "falling",
            "allowed_r_ohm": [r_low, r_high]
            if 0 < r_high and r_low <= r_high
            else None,
            "first_us": first,
            "last_us": last,
            "margin_us": margin,
        },
        ["穿越时间超出窗口"] if margin < 0 else [],
    )
