"""LDO 压差与稳态热裕量。"""

from engineering import exact, fields, interval, num, outcome, pos


def check(data):
    fields(
        data,
        "vin_v vout_v dropout_v load_ma ground_ma ambient_c theta_c_w limit_c",
        "feed_branch",
    )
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
    heat_budget = (exact(data["limit_c"]) - exact(data["ambient_c"])) * 1000 / exact(
        data["theta_c_w"]
    ) - hi * exact(data["ground_ma"])
    if margin < 0:
        issues.append("压差裕量不足")
    if heat < 0:
        issues.append("结温超出设计上限")
    return outcome(
        {
            "thermal_limit_ma": float(heat_budget / (hi - a))
            if heat_budget >= 0 and margin >= 0 and hi > a
            else None,
            "ambient_max_c": float(exact(data["ambient_c"]) + heat),
            "dropout_margin_v": float(margin),
            "loss_mw": float(loss),
            "junction_c": float(junction),
            "thermal_margin_c": float(heat),
        },
        issues,
    )


def link_issues(checks, results):
    from engineering import ident

    cfg = checks["S22"]
    if "feed_branch" not in cfg:
        return []
    branch = ident(cfg["feed_branch"])
    wires = checks.get("S21", {})
    if "supply_max_v" not in wires or not results["S21"]["ok"]:
        return ["上游 S21 未通过或缺供电上限"]
    feeds = results["S21"]["values"]["branches"]
    if branch not in feeds:
        return ["S21 未找到指定支路"]
    lo, hi = cfg["vin_v"]
    issues = []
    if lo > feeds[branch]["load_v"] or hi < wires["supply_max_v"]:
        issues.append("S22 输入范围未覆盖 S21 压降后最低电压或空载上限")
    current = next(x["current_ma"] for x in wires["branches"] if x["name"] == branch)
    if exact(current) < exact(cfg["load_ma"]) + exact(cfg["ground_ma"]):
        issues.append("S21 支路电流预算不足")
    return issues
