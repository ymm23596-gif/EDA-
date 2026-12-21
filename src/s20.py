"""晶振双电容独立容差与寄生窗口。"""

from engineering import exact, fields, ident, interval, num, outcome, pos, require, seq


def check(data):
    fields(data, "target_pf allowable_error_pf stray_pf selected candidates")
    target = exact(pos(data["target_pf"]))
    limit = exact(num(data["allowable_error_pf"]))
    low, high = map(exact, interval(data["stray_pf"]))
    selected = ident(data["selected"])
    scores = {}
    for row in seq(data["candidates"], 64):
        fields(row, "id c1_pf c2_pf tolerance_pct")
        name = ident(row["id"])
        require(name not in scores, "候选编号重复")
        a, b = exact(pos(row["c1_pf"])), exact(pos(row["c2_pf"]))
        tol = row["tolerance_pct"]
        ta, tb = seq(tol, 2) if isinstance(tol, list) else (tol, tol)
        t1, t2 = (exact(num(x, 0, 99.99)) / 100 for x in (ta, tb))
        cmin, cmax = (
            1 / (1 / (a * (1 + i * t1)) + 1 / (b * (1 + i * t2))) for i in (-1, 1)
        )
        lo, hi = cmin + low, cmax + high
        worst = max(abs(target - lo), abs(hi - target))
        left, right = max(0, target - limit - cmin), target + limit - cmax
        scores[name] = {
            "id": name,
            "load_pf": [float(lo), float(hi)],
            "worst_error_pf": float(worst),
            "margin_pf": float(limit - worst),
            "feasible": worst <= limit,
            "allowed_stray_pf": [float(left), float(right)] if left <= right else None,
        }
    require(selected in scores, "当前组合未列入候选")
    ranking = sorted(
        scores.values(), key=lambda r: (not r["feasible"], r["worst_error_pf"], r["id"])
    )
    return outcome(
        {
            "selected": selected,
            "ranking": ranking,
            "feasible_ids": [r["id"] for r in ranking if r["feasible"]],
        },
        [] if scores[selected]["feasible"] else ["当前组合负载超出窗口"],
    )
