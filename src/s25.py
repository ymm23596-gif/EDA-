"""SPI 数据采样窗口。"""

from engineering import exact, fields, ident, interval, num, outcome, pos, require, seq


def check(data):
    fields(data, "clock_mhz paths")
    period = 1000 / exact(pos(data["clock_mhz"]))
    paths = {}
    issues = []
    margins = []
    required_period = 0
    unsolvable = []
    for line in seq(data["paths"]):
        fields(line, "name data_ns sample_pct skew_ns setup_ns hold_ns", "jitter_ns")
        name = ident(line["name"])
        require(name not in paths, "重复路径")
        early, late = map(exact, interval(line["data_ns"]))
        lo, hi = map(exact, interval(line["skew_ns"], -1e15))
        fraction = exact(num(line["sample_pct"], 1e-12, 100)) / 100
        jitter = exact(num(line.get("jitter_ns", 0)))
        required_setup = late + exact(num(line["setup_ns"])) + jitter - lo
        required_hold = hi + exact(num(line["hold_ns"])) + jitter - early
        setup = period * fraction - required_setup
        hold = period * (1 - fraction) - required_hold
        required_period = max(required_period, required_setup / fraction)
        if fraction < 1:
            required_period = max(required_period, required_hold / (1 - fraction))
        elif required_hold > 0:
            unsolvable.append(name)
        paths[name] = {"setup_margin_ns": float(setup), "hold_margin_ns": float(hold)}
        margins.extend((setup, hold))
        if setup < 0:
            issues.append(name + " 建立时间不足")
        if hold < 0:
            issues.append(name + " 保持时间不足")
    return outcome(
        {
            "paths": paths,
            "max_clock_mhz": float(1000 / required_period)
            if required_period > 0 and not unsolvable
            else None,
            "hold_not_fixed_by_clock": unsolvable,
            "min_margin_ns": float(min(margins)),
        },
        issues,
    )
