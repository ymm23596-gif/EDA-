"""I²C 并联上拉与时序裕量。"""

from engineering import fields, num, outcome, pos, require, seq


def check(data):
    fields(data, "vdd_max_v vol_max_v sink_ma bus_max_pf rise_limit_ns pullups")
    span = pos(data["vdd_max_v"]) - num(data["vol_max_v"])
    require(span > 0, "低电平极限必须小于供电电压")
    sink = pos(data["sink_ma"])
    time = pos(data["rise_limit_ns"])
    factor = 0.8473 * pos(data["bus_max_pf"]) / 1000
    g_min = g_max = 0
    for spec in seq(data["pullups"]):
        ohm, tol = seq(spec, 2)
        r = pos(ohm)
        t = num(tol, 0, 99.99) / 100
        g_min += 1 / (r * (1 + t))
        g_max += 1 / (r * (1 - t))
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
    return outcome(
        {
            "allowed_ohm": [lower, upper],
            "actual_ohm": [1 / g_max, 1 / g_min],
            "rise_ns": rise,
            "rise_margin_ns": time - rise,
            "sink_margin_ma": sink - current,
        },
        issues,
    )
