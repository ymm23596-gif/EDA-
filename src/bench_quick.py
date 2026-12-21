"""阻值、漂移、采样分流与差分时差的只读换算。"""

from bench_tables import numbers, table
from engineering import exact, fields, ident, num, pos, require


def preferred(d):
    fields(d, "targets_ohm stocked_ohm allowed_pct", "stock_tolerance_pct")
    values = [exact(v) for v in numbers(d["stocked_ohm"], 1e-12)]
    tolerances = [0] * len(values)
    extended = "stock_tolerance_pct" in d
    if extended:
        tolerances = [exact(v) / 100 for v in numbers(d["stock_tolerance_pct"], 0, 99)]
        require(len(values) == len(tolerances), "每个库存候选须给出对应容差")
    choices = [(r, r * t, t) for r, t in zip(values, tolerances, strict=True)]
    limit = exact(num(d["allowed_pct"]))
    rows = []
    for value in numbers(d["targets_ohm"], 1e-12):
        x = exact(value)
        match, spread, tol = min(
            choices, key=lambda z: (abs(z[0] - x) + z[1], abs(z[0] - x), z[0])
        )
        worst = (abs(match - x) + spread) * 100 / x
        error = 100 * (match - x) / x
        rows.append(
            [
                value,
                float(match),
                float(error),
                *([float(tol * 100), float(worst)] if extended else []),
                "偏差超限" if worst > limit else "未超出",
            ]
        )
    return {
        "match": table(
            "最小化最坏偏差，平局取标称值较近者"
            if extended
            else "从给定阻值表取最近标称值，等距优先较小值",
            "目标Ω 候选Ω 标称偏差%"
            + (" 容差% 最坏偏差%" if extended else "")
            + " 判定",
            rows,
        )
    }


def clocks(d):
    fields(d, "clock_a_ppm clock_b_ppm seconds budget_ms", "initial_ms resync_s")
    ppm = exact(num(d["clock_a_ppm"], 0, 10**6)) + exact(
        num(d["clock_b_ppm"], 0, 10**6)
    )
    limit = exact(num(d["budget_ms"]))
    phase = exact(num(d.get("initial_ms", 0)))
    period = exact(pos(d["resync_s"])) if "resync_s" in d else None
    extended = "initial_ms" in d or period is not None
    deadline = (
        0 if phase >= limit else float((limit - phase) * 1000 / ppm) if ppm else None
    )
    rows = []
    for t in numbers(d["seconds"], 0):
        elapsed = min(exact(t), period) if period else exact(t)
        drift = phase + elapsed * ppm / 1000
        rows.append(
            [
                t,
                float(ppm),
                float(drift),
                float(limit - drift),
                deadline if extended else float(limit * 1000 / ppm) if ppm else None,
                *([float(elapsed)] if extended else []),
                "漂移超限" if drift > limit else "未超出",
            ]
        )
    return {
        "drift": table(
            "每次同步后保留初始误差，列出观察期内峰值及单次到限时间"
            if extended
            else "两时钟按相反方向的最大频偏累计，忽略初始偏移",
            "经过s 相对ppm 偏离ms 余量ms 到限s"
            + (" 最长累积s" if extended else "")
            + " 判定",
            rows,
        )
    }


def shunt(d):
    fields(d, "shunt_mohm tolerance_pct offset_uv readings_mv", "gain gain_error_pct")
    gain = exact(pos(d.get("gain", 1)))
    gain_error = exact(num(d.get("gain_error_pct", 0), 0, 99)) / 100
    extended = "gain" in d or "gain_error_pct" in d
    resistance = exact(pos(d["shunt_mohm"]))
    tol = exact(num(d["tolerance_pct"], 0, 99)) / 100
    offset = exact(num(d["offset_uv"])) / 1000
    rows = []
    for v in numbers(d["readings_mv"]):
        reading = exact(v) / gain
        endpoints = [
            (reading / (1 + g * gain_error) + s * offset) / (resistance * (1 + t * tol))
            for g in (-1, 1)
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
                *(
                    [
                        float(reading),
                        "方向不定"
                        if min(endpoints) <= 0 <= max(endpoints)
                        else "正向"
                        if reading > 0
                        else "反向",
                    ]
                    if extended
                    else []
                ),
            ]
        )
    return {
        "current": table(
            "放大后读数，偏移折算到输入端，联合增益、电阻与偏移八种极值"
            if extended
            else "分流器两端电压，偏移按绝对上限，支持反向电流",
            "读数mV 标称A 最小A 最大A 标称损耗mW"
            + (" 输入mV 方向" if extended else ""),
            rows,
        )
    }


def skew(d):
    fields(d, "pairs_mm delay_ps_mm limit_ps", "extra_ps")
    delay = exact(pos(d["delay_ps_mm"]))
    limit = exact(num(d["limit_ps"]))
    pairs = d["pairs_mm"]
    require(
        isinstance(pairs, dict) and 0 < len(pairs) <= 512, "需要差分对名称和正负线长"
    )
    rows = []
    extra = d.get("extra_ps", {})
    extended = "extra_ps" in d
    require(
        isinstance(extra, dict) and (not extended or extra.keys() == pairs.keys()),
        "额外时延须与差分对一一对应",
    )
    for name, pair in pairs.items():
        p, n = numbers(pair, 0, 1e9, 2)
        delta = exact(p) - exact(n)
        ep, en = numbers(extra.get(name, [0, 0]), 0, 1e12, 2)
        offset = exact(ep) - exact(en)
        total = delta * delay + offset
        gap = limit - abs(total)
        minimum = (-limit - offset) / delay
        maximum = (limit - offset) / delay
        rows.append(
            [
                ident(name),
                float(delta),
                float(total),
                float(gap),
                *(
                    [float(offset), float(minimum), float(maximum)]
                    if extended
                    else [float(limit / delay)]
                ),
                "时差超限" if gap < 0 else "未超出",
            ]
        )
    return {
        "skew": table(
            "含两侧额外时延，正时差表示 P 更晚，允许长度差带方向"
            if extended
            else "假定两线单位延迟相同，正值表示 P 线较长",
            "差分对 P减N/mm P减N/ps 余量ps "
            + ("附加差ps 长差下限mm 长差上限mm" if extended else "允许长度差mm")
            + " 判定",
            rows,
        )
    }


QUICK = {
    "T17": ("库存阻值匹配", preferred, "match"),
    "T18": ("双时钟漂移", clocks, "drift"),
    "T19": ("分流测流换算", shunt, "current"),
    "T20": ("差分长度与时差", skew, "skew"),
}
