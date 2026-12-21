"""晶振负载电容窗口与候选排序。"""

from engineering import fields, ident, interval, num, outcome, pos, require, seq


def check(data):
    fields(data, "target_pf allowable_error_pf stray_pf selected candidates")
    target = pos(data["target_pf"])
    limit = num(data["allowable_error_pf"])
    low, high = interval(data["stray_pf"])
    selected = ident(data["selected"])
    scores = {}
    for row in seq(data["candidates"], 64):
        fields(row, "id c1_pf c2_pf tolerance_pct")
        name = ident(row["id"])
        require(name not in scores, "候选编号重复")
        a, b = pos(row["c1_pf"]), pos(row["c2_pf"])
        t = num(row["tolerance_pct"], 0, 99.99) / 100
        ceq = a * b / (a + b)
        lo, hi = ceq * (1 - t) + low, ceq * (1 + t) + high
        worst = max(abs(target - lo), abs(hi - target))
        scores[name] = {
            "id": name,
            "load_pf": [lo, hi],
            "worst_error_pf": worst,
            "margin_pf": limit - worst,
        }
    require(selected in scores, "当前组合未列入候选")
    ranking = sorted(scores.values(), key=lambda r: (r["worst_error_pf"], r["id"]))
    return outcome(
        {"selected": selected, "ranking": ranking},
        ["当前组合负载超出窗口"] if scores[selected]["margin_pf"] < -1e-12 else [],
    )
