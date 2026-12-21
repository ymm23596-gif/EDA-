"""装配尺寸链与限高复核。"""

from engineering import fields, ident, interval, num, outcome, require, seq


def check(data):
    results = {}
    issues = []
    for chain in seq(fields(data, "chains")["chains"]):
        fields(chain, "id terms allowed_mm")
        name = ident(chain["id"])
        require(name not in results, "尺寸链重名")
        low, high = interval(chain["allowed_mm"], -1e15)
        terms = {}
        nominal = 0
        for term in seq(chain["terms"]):
            fields(term, "part nominal_mm tolerance_mm")
            key = ident(term["part"])
            require(key not in terms, "重复尺寸项")
            nominal += num(term["nominal_mm"], -1e15)
            terms[key] = num(term["tolerance_mm"])
        total = sum(terms.values())
        lo, hi = nominal - total, nominal + total
        results[name] = {
            "min_mm": lo,
            "max_mm": hi,
            "margin_mm": min(lo - low, high - hi),
            "dominant": max(terms, key=terms.get),
        }
        if lo < low - 1e-9 or hi > high + 1e-9:
            issues.append(name + " 最坏尺寸越界")
    return outcome({"chains": results}, issues)
