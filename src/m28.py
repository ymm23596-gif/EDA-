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
    for serial in sorted(serials | boards.keys()):
        ident(serial)
        if serial not in serials:
            issues.append(serial + " 计划外板卡")
        if serial not in boards:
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
            if lot in held:
                affected.setdefault(serial, {}).setdefault(lot, []).append(ref)
        complete += ok and serial in serials
    issues.extend(serial + " 涉及待隔离批次" for serial in affected)
    return outcome(
        {
            "variant": variant,
            "affected": affected,
            "traceable_pct": 100 * complete / len(serials),
            "affected_count": len(affected),
        },
        issues,
    )
