"""LED 限流与电阻功耗。"""

from engineering import exact, fields, interval, num, outcome, pos


def check(data):
    fields(data, "supply_v vf_v resistor_ohm tolerance_pct allowed_ma power_limit_mw")
    lo, hi = map(exact, interval(data["supply_v"], 1e-15))
    a, b = map(exact, interval(data["vf_v"], 1e-15))
    low, high = map(exact, interval(data["allowed_ma"]))
    r = exact(pos(data["resistor_ohm"]))
    tol = exact(num(data["tolerance_pct"], 0, 99.99)) / 100
    minimum = max(0, lo - b) * 1000 / (r * (1 + tol))
    maximum = max(0, hi - a) * 1000 / (r * (1 - tol))
    power = maximum * max(0, hi - a)
    left = exact(pos(data["power_limit_mw"])) - power
    issues = []
    if minimum < low or maximum > high:
        issues.append("指示电流超出窗口")
    if left < 0:
        issues.append("限流电阻功耗超限")
    return outcome(
        {
            "current_ma": [float(minimum), float(maximum)],
            "peak_mw": float(power),
            "power_margin_mw": float(left),
        },
        issues,
    )
