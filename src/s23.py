"""LED 限流与电阻功耗。"""

from engineering import exact, fields, interval, num, outcome, pos


def check(data):
    fields(
        data,
        "supply_v vf_v resistor_ohm tolerance_pct allowed_ma power_limit_mw",
        "driver_v from_ldo",
    )
    lo, hi = map(exact, interval(data["supply_v"], 1e-15))
    a, b = map(exact, interval(data["vf_v"], 1e-15))
    low, high = map(exact, interval(data["allowed_ma"]))
    driver_low, driver_high = map(exact, interval(data.get("driver_v", [0, 0])))
    lo -= driver_high
    hi -= driver_low
    r = exact(pos(data["resistor_ohm"]))
    tol = exact(num(data["tolerance_pct"], 0, 99.99)) / 100
    minimum = max(0, lo - b) * 1000 / (r * (1 + tol))
    maximum = max(0, hi - a) * 1000 / (r * (1 - tol))
    power = maximum * max(0, hi - a)
    left = exact(pos(data["power_limit_mw"])) - power
    peak_v = max(0, hi - a)
    lower = max(
        peak_v * 1000 / high if high else 0,
        peak_v**2 * 1000 / exact(data["power_limit_mw"]),
    ) / (1 - tol)
    upper = max(0, lo - b) * 1000 / (low * (1 + tol)) if low else None
    feasible = not (
        (high == 0 and peak_v > 0)
        or (upper is not None and (upper <= 0 or lower > upper))
    )
    issues = []
    if minimum < low or maximum > high:
        issues.append("指示电流超出窗口")
    if left < 0:
        issues.append("限流电阻功耗超限")
    return outcome(
        {
            "nominal_window_ohm": [
                float(lower),
                float(upper) if upper is not None else None,
            ]
            if feasible
            else None,
            "current_ma": [float(minimum), float(maximum)],
            "peak_mw": float(power),
            "power_margin_mw": float(left),
        },
        issues,
    )


def link_issues(checks, results):
    from engineering import require

    cfg = checks["S23"]
    require(type(cfg.get("from_ldo", False)) is bool, "from_ldo 必须为布尔值")
    if not cfg.get("from_ldo"):
        return []
    if "S22" not in checks or not results["S22"]["ok"]:
        return ["上游 S22 缺失或未通过"]
    source = checks["S22"]
    lo, hi = cfg["supply_v"]
    a, b = source["vout_v"]
    issues = []
    if lo > a or hi < b:
        issues.append("LED 输入未覆盖 S22 输出区间")
    if results["S23"]["values"]["current_ma"][1] > source["load_ma"]:
        issues.append("LED 电流大于 S22 总负载预算")
    return issues
