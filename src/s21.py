"""直流线束压降与回路损耗。"""

from engineering import exact, fields, ident, num, outcome, pos, require, seq


def check(data):
    fields(data, "supply_v shared_mohm branches", "supply_max_v current_limit_ma")
    v = exact(pos(data["supply_v"]))
    if "supply_max_v" in data:
        require(exact(pos(data["supply_max_v"])) >= v, "供电区间倒置")
    shared = exact(num(data["shared_mohm"]))
    currents = {}
    for row in seq(data["branches"]):
        fields(row, "name current_ma loop_mohm min_v")
        name = ident(row["name"])
        require(name not in currents, "重名支路")
        currents[name] = exact(num(row["current_ma"]))
    total = sum(currents.values())
    drop = total * shared / 1000000
    loss = total * drop
    issues = []
    if "current_limit_ma" in data and total > exact(pos(data["current_limit_ma"])):
        issues.append("干线电流超限")
    report = {}
    margins = []
    for row in data["branches"]:
        name = row["name"]
        current = currents[name]
        local = current * exact(num(row["loop_mohm"])) / 1000000
        delivered = v - drop - local
        margin = delivered - exact(pos(row["min_v"]))
        loss += current * local
        margins.append(margin)
        report[name] = {
            "load_v": float(delivered),
            "loop_limit_mohm": float(
                (v - drop - exact(row["min_v"])) * 1000000 / current
            )
            if current and v - drop >= exact(row["min_v"])
            else None,
            "margin_v": float(margin),
            "loss_mw": float(current * local),
        }
        if margin < 0:
            issues.append(name + " 负载端电压不足")
    return outcome(
        {
            "total_ma": float(total),
            "shared_loss_mw": float(total * drop),
            "shared_drop_v": float(drop),
            "total_loss_mw": float(loss),
            "branches": report,
            "min_margin_v": float(min(margins)),
        },
        issues,
    )
