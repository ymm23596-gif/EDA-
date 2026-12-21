"""装配批次追溯与影响板卡反查。"""

from engineering import fields, ident, outcome, require, unique


def check(data):
    fields(data, "variant serials bom lots boards held")
    variant = ident(data["variant"])
    serials = set(unique(data["serials"]))
    bom, lots, boards = data["bom"], data["lots"], data["boards"]
    require(isinstance(boards, dict), "缺少逐板领料记录")
    for table in (bom, lots):
        require(isinstance(table, dict) and table, "缺少料号或批次映射")
        for key, value in table.items():
            ident(key)
            ident(value)
    held = set(unique(data["held"])) if data["held"] != [] else set()
    require(held <= lots.keys(), "隔离批次未登记")
    issues = []
    affected = {}
    complete = 0
    used = {}
    incomplete = []
    for serial in sorted(serials | boards.keys()):
        ident(serial)
        if serial not in serials:
            issues.append(serial + " 计划外板卡")
        if serial not in boards:
            incomplete.append(serial)
            issues.append(serial + " 缺少整板记录")
            continue
        row = boards[serial]
        require(isinstance(row, dict), "逐板记录格式无效")
        ok = row.keys() == bom.keys()
        if not ok:
            issues.append(serial + " 位号范围不符")
        for ref, lot in row.items():
            ident(ref)
            ident(lot)
            if lot not in lots or lots[lot] != bom.get(ref):
                ok = False
                issues.append(serial + " " + ref + " 缺批次或料号不符")
            used.setdefault(lot, set()).add(serial)
            if lot in held:
                affected.setdefault(serial, {}).setdefault(lot, []).append(ref)
        if not ok:
            incomplete.append(serial)
        complete += ok and serial in serials
    issues.extend(serial + " 涉及待隔离批次" for serial in affected)
    return outcome(
        {
            "variant": variant,
            "affected": affected,
            "incomplete": incomplete,
            "by_lot": {k: sorted(v) for k, v in used.items()},
            "unused_held": sorted(held - used.keys()),
            "traceable_pct": 100 * complete / len(serials),
            "affected_count": len(affected),
        },
        issues,
    )


def link_issues(checks, results):
    """同一复核中的装配与测试必须指向同批板卡。"""
    data = checks["M28"]
    issues = []
    if "M23" in checks:
        assembly = checks["M23"]
        if (
            assembly["variant"] != data["variant"]
            or assembly["bom"] != data["bom"]
            or not results["M23"]["ok"]
        ):
            issues.append("M23 变体或装配清单不一致")
    if "M25" in checks and set(checks["M25"]["expected"]) != set(data["serials"]):
        issues.append("M25 应测序列号与批次不符")
    return issues
