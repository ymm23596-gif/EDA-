"""装配尺寸链与限高复核。"""

from engineering import exact, fields, ident, interval, num, outcome, pair, require, seq


def check(data):
    results = {}
    issues = []
    for chain in seq(fields(data, "chains")["chains"]):
        fields(chain, "id terms allowed_mm")
        name = ident(chain["id"])
        require(name not in results, "尺寸链重名")
        low, high = map(exact, interval(chain["allowed_mm"], -1e15))
        terms = {}
        nominal = 0
        for term in seq(chain["terms"]):
            fields(term, "part nominal_mm tolerance_mm")
            key = ident(term["part"])
            require(key not in terms, "重复尺寸项")
            nominal += exact(num(term["nominal_mm"], -1e15))
            tol = term["tolerance_mm"]
            minus, plus = pair(tol) if isinstance(tol, list) else (num(tol), num(tol))
            terms[key] = (exact(minus), exact(plus))
        lo = nominal - sum(t[0] for t in terms.values())
        hi = nominal + sum(t[1] for t in terms.values())
        left, right = low - lo, high - hi
        results[name] = {
            "min_mm": float(lo),
            "max_mm": float(hi),
            "margin_mm": float(min(-left, right)),
            "dominant": max(terms, key=lambda k: sum(terms[k])),
            "nominal_mm": float(nominal),
            "shift_window_mm": [float(left), float(right)] if left <= right else None,
            "excess_spread_mm": float(max(0, left - right)),
        }
        if lo < low or hi > high:
            issues.append(
                name
                + (" 公差带过宽，平移无法满足" if left > right else " 最坏尺寸越界")
            )
    return outcome({"chains": results}, issues)
