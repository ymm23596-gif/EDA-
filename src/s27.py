"""PWM 周期分辨率与占空比。"""

import math
from bisect import bisect_right

from engineering import (
    exact,
    fields,
    integer,
    interval,
    num,
    outcome,
    pos,
    require,
    seq,
)


def alternatives(spec, minimum, low, high, a, b):
    """每个分频只取最大可行周期，共用一次占空比整数格点筛选。"""
    fields(spec, "divisors max_ticks")
    limit = integer(spec["max_ticks"], 1, 65536)
    divisors = [integer(x, 1, 2**32) for x in seq(spec["divisors"], 256)]
    require(len(set(divisors)) == len(divisors), "分频重复")
    left, right = a / 100, b / 100

    def counts(t):
        return (
            (t * left.numerator + left.denominator - 1) // left.denominator,
            t * right.numerator // right.denominator,
        )

    possible = []
    for t in range(minimum, limit + 1):
        start, stop = counts(t)
        if start <= stop:
            possible.append(t)
    found = []
    for div in divisors:
        idx = bisect_right(possible, math.floor(high / div)) - 1
        if idx >= 0 and possible[idx] >= math.ceil(low / div):
            t = possible[idx]
            found.append(
                {"divisor": div, "period_ticks": t, "high_ticks_range": list(counts(t))}
            )
    return sorted(found, key=lambda x: (-x["period_ticks"], x["divisor"]))


def check(data):
    fields(
        data,
        "clock_hz divisor period_ticks high_ticks frequency_hz duty_pct min_ticks",
        "clock_ppm search",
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
    ppm = exact(num(data.get("clock_ppm", 0), 0, 999999)) / 1000000
    frequency = [f * (1 - ppm), f * (1 + ppm)]
    options = None
    if "search" in data:
        spec = data["search"]
        options = alternatives(
            spec, floor, clock * (1 + ppm) / hi, clock * (1 - ppm) / lo, a, b
        )
        if div not in spec["divisors"] or ticks > spec["max_ticks"]:
            issues.append("当前配置超出硬件候选范围")
    if frequency[0] < lo or frequency[1] > hi:
        issues.append("频率越界")
    if not a <= duty <= b:
        issues.append("占空比越界")
    if ticks < floor:
        issues.append("周期分辨率不足")
    return outcome(
        {
            "actual_hz": float(f),
            "range_hz": list(map(float, frequency)),
            "candidates": options,
            "actual_duty_pct": float(duty),
            "step_pct": 100 / ticks,
        },
        issues,
    )
