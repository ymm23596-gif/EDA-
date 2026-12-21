"""I²C 并联上拉、容差及补充电阻的可行窗口。"""

from engineering import exact, fields, num, outcome, pos, require, seq


def conductance(spec):
    ohm, tol = seq(spec, 2)
    r = exact(pos(ohm))
    t = exact(num(tol, 0, 99.99)) / 100
    return 1 / (r * (1 + t)), 1 / (r * (1 - t))


def check(data):
    fields(
        data,
        "vdd_max_v vol_max_v sink_ma bus_max_pf rise_limit_ns pullups",
        "parallel_options",
    )
    span = exact(pos(data["vdd_max_v"])) - exact(num(data["vol_max_v"]))
    require(span > 0, "低电平极限必须小于供电电压")
    sink = exact(pos(data["sink_ma"]))
    time = exact(pos(data["rise_limit_ns"]))
    factor = exact(0.8473) * exact(pos(data["bus_max_pf"])) / 1000
    g_min = g_max = 0
    for spec in seq(data["pullups"]):
        lo, hi = conductance(spec)
        g_min += lo
        g_max += hi
    lower = 1000 * span / sink
    upper = time / factor
    rise = factor / g_min
    current = 1000 * span * g_max
    issues = []
    if lower > upper:
        issues.append("当前条件下上拉窗口为空")
    if current > sink:
        issues.append("灌电流超限")
    if rise > time:
        issues.append("上升时间超限")
    options = []
    if "parallel_options" in data:
        for spec in seq(data["parallel_options"], 64):
            lo, hi = conductance(spec)
            rise_left = time - factor / (g_min + lo)
            sink_left = sink - 1000 * span * (g_max + hi)
            options.append(
                {
                    "addition": spec,
                    "rise_margin_ns": float(rise_left),
                    "sink_margin_ma": float(sink_left),
                    "feasible": min(rise_left, sink_left) >= 0,
                }
            )
    return outcome(
        {
            "allowed_ohm": [float(lower), float(upper)],
            "actual_ohm": [float(1 / g_max), float(1 / g_min)],
            "rise_ns": float(rise),
            "rise_margin_ns": float(time - rise),
            "sink_margin_ma": float(sink - current),
            "max_bus_pf": float(1000 * time * g_min / exact(0.8473)),
            "parallel_options": options,
        },
        issues,
    )
