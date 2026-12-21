"""需求覆盖与未决项汇总。"""

from engineering import EXTENSIONS, fields, ident, outcome, require, unique


def check(data, results):
    reqs = fields(data, "requirements")["requirements"]
    require(isinstance(reqs, dict) and 0 < len(reqs) <= 512, "未提供需求矩阵")
    covered = set()
    rows = {}
    issues = []
    for req, ids in reqs.items():
        require(ident(req).startswith("REQ-") and len(req) > 4, "需求编号无效")
        codes = unique(ids)
        require(set(codes) <= EXTENSIONS.keys() - {"M26"}, "无效或递归检查编号")
        covered.update(codes)
        row = {
            code: "未执行"
            if code not in results
            else "符合"
            if results[code]["ok"]
            else "异常"
            for code in codes
        }
        rows[req] = row
        if any(x != "符合" for x in row.values()):
            issues.append(req + " 缺失或未通过")
    count = len(rows) - len(issues)
    issues.extend(code + " 未关联需求" for code in sorted(results.keys() - covered))
    return outcome({"matrix": rows, "covered_pct": count * 100 / len(rows)}, issues)
