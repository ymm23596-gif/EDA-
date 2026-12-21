"""UART 整数分频全窗口与双端时钟偏差。"""

import math

from engineering import exact, fields, integer, num, outcome, pos, require, seq


def check(data):
    fields(
        data,
        "clock_hz oversample divisors peer_baud local_ppm peer_ppm limit_pct",
        "configured",
    )
    base = exact(pos(data["clock_hz"])) / integer(data["oversample"], 1, 1024)
    lo, hi = [integer(x, 1, 2**32 - 1) for x in seq(data["divisors"], 2)]
    require(lo <= hi, "分频区间倒置")
    peer = exact(pos(data["peer_baud"]))
    local_err = exact(num(data["local_ppm"], 0, 999999)) / 1000000
    peer_err = exact(num(data["peer_ppm"], 0, 999999)) / 1000000
    limit = exact(num(data["limit_pct"], 0, 100)) / 100
    low = base * (1 - local_err) / (peer * (1 + peer_err))
    high = base * (1 + local_err) / (peer * (1 - peer_err))
    # 误差上界在两端误差相等处取最小，裁到硬件范围后只需核对相邻整数。
    ideal = (low + high) / 2

    def error(n):
        return max(abs(low / n - 1), abs(high / n - 1))

    choices = {min(hi, max(lo, n)) for n in (math.floor(ideal), math.ceil(ideal))}
    n = min(choices, key=lambda x: (error(x), x))
    left = max(lo, math.ceil(high / (1 + limit)))
    right = min(hi, math.floor(low / (1 - limit))) if limit < 1 else hi
    selected = integer(data["configured"], lo, hi) if "configured" in data else n
    issues = []
    if left > right:
        issues.append("所有可用整数分频的最坏偏差均超限")
    elif not left <= selected <= right:
        issues.append("当前配置分频超限")
    return outcome(
        {
            "divisor": n,
            "baud": float(base / n),
            "worst_pct": float(error(n) * 100),
            "margin_pct": float((limit - error(n)) * 100),
            "feasible_divisors": [left, right] if left <= right else None,
            "evaluated_divisor": selected,
            "evaluated_margin_pct": float((limit - error(selected)) * 100),
            "error_range_pct": [
                float((bound / selected - 1) * 100) for bound in (low, high)
            ],
        },
        issues,
    )
