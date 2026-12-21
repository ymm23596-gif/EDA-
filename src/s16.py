"""UART 分频与双端时钟偏差。"""

from engineering import fields, integer, num, outcome, pos, require, seq


def check(data):
    import math

    fields(data, "clock_hz oversample divisors peer_baud local_ppm peer_ppm limit_pct")
    base = pos(data["clock_hz"]) / integer(data["oversample"], 1, 1024)
    lo, hi = [integer(x, 1, 2**32 - 1) for x in seq(data["divisors"], 2)]
    require(lo <= hi, "分频区间倒置")
    peer = pos(data["peer_baud"])
    local_err = num(data["local_ppm"], 0, 999999) / 1e6
    peer_err = num(data["peer_ppm"], 0, 999999) / 1e6
    limit = num(data["limit_pct"], 0, 100)
    low = base * (1 - local_err) / (peer * (1 + peer_err))
    high = base * (1 + local_err) / (peer * (1 - peer_err))
    ideal = (low + high) / 2

    def error(n):
        return max(abs(low / n - 1), abs(high / n - 1)) * 100

    choices = {min(hi, max(lo, n)) for n in (math.floor(ideal), math.ceil(ideal))}
    n = min(choices, key=lambda x: (error(x), x))
    return outcome(
        {
            "divisor": n,
            "baud": base / n,
            "worst_pct": error(n),
            "margin_pct": limit - error(n),
        },
        [] if error(n) <= limit else ["所有可用整数分频的最坏偏差均超限"],
    )
