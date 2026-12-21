"""阻值、漂移、采样分流与差分时差的只读换算。"""

from bench_tables import numbers, table
from engineering import exact, fields, ident, num, pos, require


def preferred(d):
    fields(d, "targets_ohm stocked_ohm allowed_pct")
    values = sorted({exact(v) for v in numbers(d["stocked_ohm"], 1e-12)})
    limit = exact(num(d["allowed_pct"]))
    rows = []
    for value in numbers(d["targets_ohm"], 1e-12):
        x = exact(value)
        match = min(values, key=lambda r: (abs(r - x), r))
        error = 100 * (match - x) / x
        rows.append(
            [
                value,
                float(match),
                float(error),
                "偏差超限" if abs(error) > limit else "未超出",
            ]
        )
    return {
        "match": table(
            "从给定阻值表取最近标称值，等距优先较小值",
            "目标Ω 候选Ω 标称偏差% 判定",
            rows,
        )
    }


def clocks(d):
    fields(d, "clock_a_ppm clock_b_ppm seconds budget_ms")
    ppm = exact(num(d["clock_a_ppm"], 0, 10**6)) + exact(
        num(d["clock_b_ppm"], 0, 10**6)
    )
    limit = exact(num(d["budget_ms"]))
    rows = []
    for t in numbers(d["seconds"], 0):
        drift = exact(t) * ppm / 1000
        rows.append(
            [
                t,
                float(ppm),
                float(drift),
                float(limit - drift),
                float(limit * 1000 / ppm) if ppm else None,
                "漂移超限" if drift > limit else "未超出",
            ]
        )
    return {
        "drift": table(
            "两时钟按相反方向的最大频偏累计，忽略初始偏移",
            "经过s 相对ppm 偏离ms 余量ms 到限s 判定",
            rows,
        )
    }


def shunt(d):
    fields(d, "shunt_mohm tolerance_pct offset_uv readings_mv")
    resistance = exact(pos(d["shunt_mohm"]))
    tol = exact(num(d["tolerance_pct"], 0, 99)) / 100
    offset = exact(num(d["offset_uv"])) / 1000
    rows = []
    for v in numbers(d["readings_mv"]):
        reading = exact(v)
        endpoints = [
            (reading + s * offset) / (resistance * (1 + t * tol))
            for s in (-1, 1)
            for t in (-1, 1)
        ]
        rows.append(
            [
                v,
                float(reading / resistance),
                float(min(endpoints)),
                float(max(endpoints)),
                float(reading**2 / resistance),
            ]
        )
    return {
        "current": table(
            "分流器两端电压，偏移按绝对上限，支持反向电流",
            "读数mV 标称A 最小A 最大A 标称损耗mW",
            rows,
        )
    }


def skew(d):
    fields(d, "pairs_mm delay_ps_mm limit_ps")
    delay = exact(pos(d["delay_ps_mm"]))
    limit = exact(num(d["limit_ps"]))
    pairs = d["pairs_mm"]
    require(
        isinstance(pairs, dict) and 0 < len(pairs) <= 512, "需要差分对名称和正负线长"
    )
    rows = []
    for name, pair in pairs.items():
        p, n = numbers(pair, 0, 1e9, 2)
        delta = exact(p) - exact(n)
        gap = limit - abs(delta) * delay
        rows.append(
            [
                ident(name),
                float(delta),
                float(delta * delay),
                float(gap),
                float(limit / delay),
                "时差超限" if gap < 0 else "未超出",
            ]
        )
    return {
        "skew": table(
            "假定两线单位延迟相同，正值表示 P 线较长",
            "差分对 P减N/mm P减N/ps 余量ps 允许长度差mm 判定",
            rows,
        )
    }


QUICK = {
    "T17": ("库存阻值匹配", preferred, "match"),
    "T18": ("双时钟漂移", clocks, "drift"),
    "T19": ("分流测流换算", shunt, "current"),
    "T20": ("差分长度与时差", skew, "skew"),
}
