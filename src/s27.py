"""PWM 周期分辨率与占空比。"""

from engineering import exact, fields, integer, interval, outcome, pos, require


def check(data):
    fields(
        data, "clock_hz divisor period_ticks high_ticks frequency_hz duty_pct min_ticks"
    )
    clock = exact(pos(data["clock_hz"]))
    div = integer(data["divisor"], 1, 2**32)
    ticks = integer(data["period_ticks"], 1, 2**32)
    high = integer(data["high_ticks"], 0, ticks)
    floor = integer(data["min_ticks"], 1, 2**32)
    lo, hi = map(exact, interval(data["frequency_hz"], 1e-15))
    a, b = map(exact, interval(data["duty_pct"]))
    require(b <= 100, "占空比超过百分之百")
    f = clock / (div * ticks)
    duty = exact(high) * 100 / ticks
    issues = []
    if not lo <= f <= hi:
        issues.append("频率越界")
    if not a <= duty <= b:
        issues.append("占空比越界")
    if ticks < floor:
        issues.append("周期分辨率不足")
    return outcome(
        {
            "actual_hz": float(f),
            "actual_duty_pct": float(duty),
            "step_pct": 100 / ticks,
        },
        issues,
    )
