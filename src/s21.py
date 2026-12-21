"""直流线束压降与回路损耗。"""

from engineering import exact, fields, ident, num, outcome, pos, require, seq


def check(data):
    fields(data, "supply_v shared_mohm branches")
    v = exact(pos(data["supply_v"]))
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
            "margin_v": float(margin),
            "loss_mw": float(current * local),
        }
        if margin < 0:
            issues.append(name + " 负载端电压不足")
    return outcome(
        {
            "shared_drop_v": float(drop),
            "total_loss_mw": float(loss),
            "branches": report,
            "min_margin_v": float(min(margins)),
        },
        issues,
    )
