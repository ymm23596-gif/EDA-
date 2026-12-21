"""需求覆盖、实际执行与未决项分层统计。"""

from engineering import EXTENSIONS, fields, ident, outcome, require, unique


def check(data, results):
    reqs = fields(data, "requirements", "project_ids")["requirements"]
    require(isinstance(reqs, dict) and 0 < len(reqs) <= 512, "未提供需求矩阵")
    baseline = set(unique(data["project_ids"])) if "project_ids" in data else set(reqs)
    require(
        all(ident(k).startswith("REQ-") and len(k) > 4 for k in baseline | reqs.keys()),
        "需求编号无效",
    )
    require(reqs.keys() <= baseline, "存在基线外需求")
    covered = set()
    rows = {}
    issues = []
    executed = passed = 0
    for req in sorted(baseline):
        if req not in reqs:
            issues.append(req + " 未关联检查")
            rows[req] = {}
            continue
        codes = unique(reqs[req])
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
        executed += "未执行" not in row.values()
        if all(x == "符合" for x in row.values()):
            passed += 1
        else:
            issues.append(req + " 缺失或未通过")
    orphans = sorted(results.keys() - covered)
    issues.extend(code + " 未关联需求" for code in orphans)
    return outcome(
        {
            "matrix": rows,
            "covered_pct": passed * 100 / len(rows),
            "executed_pct": executed * 100 / len(rows),
            "scope": "project" if "project_ids" in data else "declared",
            "unmapped_ids": sorted(baseline - reqs.keys()),
            "missing_checks": sorted(covered - results.keys()),
            "unlinked_checks": orphans,
            "complete": not issues,
        },
        issues,
    )
