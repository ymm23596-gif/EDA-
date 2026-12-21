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
    factors = sorted(math.log(float((b - a) / (b - v))) for v in (low, high))
    first, last = (r * c * f / 1000 for r, c, f in zip(rs, cs, factors, strict=True))
    margin = min(first - limits[0], limits[1] - last)
    return outcome(
        {"first_us": first, "last_us": last, "margin_us": margin},
        ["穿越时间超出窗口"] if margin < 0 else [],
    )
