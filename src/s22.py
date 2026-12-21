"""LDO 压差与稳态热裕量。"""

from engineering import exact, fields, interval, num, outcome, pos


def check(data):
    fields(data, "vin_v vout_v dropout_v load_ma ground_ma ambient_c theta_c_w limit_c")
    lo, hi = map(exact, interval(data["vin_v"], 1e-15))
    a, b = map(exact, interval(data["vout_v"], 1e-15))
    margin = lo - b - exact(num(data["dropout_v"]))
    loss = max(0, hi - a) * exact(num(data["load_ma"])) + hi * exact(
        num(data["ground_ma"])
    )
    junction = (
        exact(num(data["ambient_c"], -273.15))
        + loss * exact(pos(data["theta_c_w"])) / 1000
    )
    heat = exact(num(data["limit_c"], -273.15)) - junction
    issues = []
    if margin < 0:
        issues.append("压差裕量不足")
    if heat < 0:
        issues.append("结温超出设计上限")
    return outcome(
        {
            "dropout_margin_v": float(margin),
            "loss_mw": float(loss),
            "junction_c": float(junction),
            "thermal_margin_c": float(heat),
        },
        issues,
    )
