"""SPI 数据采样窗口。"""

from engineering import exact, fields, ident, interval, num, outcome, pos, require, seq


def check(data):
    fields(data, "clock_mhz paths")
    period = 1000 / exact(pos(data["clock_mhz"]))
    paths = {}
    issues = []
    margins = []
    for line in seq(data["paths"]):
        fields(line, "name data_ns sample_pct skew_ns setup_ns hold_ns")
        name = ident(line["name"])
        require(name not in paths, "重复路径")
        early, late = map(exact, interval(line["data_ns"]))
        lo, hi = map(exact, interval(line["skew_ns"], -1e15))
        sample = period * exact(num(line["sample_pct"], 1e-12, 100)) / 100
        setup = sample + lo - late - exact(num(line["setup_ns"]))
        hold = period + early - sample - hi - exact(num(line["hold_ns"]))
        paths[name] = {"setup_margin_ns": float(setup), "hold_margin_ns": float(hold)}
        margins.extend((setup, hold))
        if setup < 0:
            issues.append(name + " 建立时间不足")
        if hold < 0:
            issues.append(name + " 保持时间不足")
    return outcome({"paths": paths, "min_margin_ns": float(min(margins))}, issues)
