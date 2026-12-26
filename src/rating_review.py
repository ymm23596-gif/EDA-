"""用经核对的器件手册表项对照两端 Protel2 网表，不修改工程。"""

from assembly_review import devices
from m18_facts import net_map
from native_checks import name, require


def audit_ratings(schematic, pcb, rules):
    """同一料号覆盖所有位号，按原文比对。型号、料号、引脚不一致均拒绝套用。"""
    sides = devices(schematic), devices(pcb)
    pins = [net_map(text, strict=True) for text in (schematic, pcb)]
    checked = set()
    rows = []
    for rule in rules:
        code = name(rule["code"], "料号")
        mpn = name(rule["mpn"], "制造商型号")
        require(code not in checked, "同料号不能重复定义")
        checked.add(code)
        source = name(rule["source"], "手册及页码")
        conditions = name(rule["conditions"], "测试条件")
        fields = rule["fields"]
        require(isinstance(fields, dict) and fields, "须提供额定参数")
        for field, value in fields.items():
            name(field, "参数名")
            name(value, "原文参数")
        refs = sorted(
            {
                ref
                for side in sides
                for ref, item in side.items()
                if item.get("Supplier Part") == code
            }
        )
        require(refs, "未找到指定料号")
        for ref in refs:
            items = [side.get(ref, {}) for side in sides]
            require(
                all(
                    d.get("Supplier Part") == code and d.get("Manufacturer Part") == mpn
                    for d in items
                ),
                "物料身份不一致",
            )
            require(
                pins[0].get(ref) and pins[0][ref] == pins[1].get(ref),
                "引脚连接不一致或缺失",
            )
            require(
                all(
                    items[0].get(k) and items[0][k] == items[1].get(k)
                    for k in ("FOOTPRINT", "Add into BOM", "Convert to PCB")
                ),
                "封装或装配标记不一致",
            )
            diff = {}
            for field, expected in fields.items():
                a, b = (d.get(field) for d in items)
                if a != expected or b != expected:
                    diff[field] = {"schematic": a, "pcb": b, "expected": expected}
            rows.append(
                {
                    "ref": ref,
                    "code": code,
                    "source": source,
                    "conditions": conditions,
                    "differences": diff,
                }
            )
    require(rows, "无规则，不能报告一致")
    return {
        "parts": len(rows),
        "pending": sum(bool(r["differences"]) for r in rows),
        "rows": rows,
        "release": False,
    }


def verify_scope(before, after, expected):
    """严格核查同一端改版，调用者逐位号列明字段旧值和新值，含自动联动的描述。"""
    old, new = devices(before), devices(after)
    require(old.keys() == new.keys(), "位号集合变化")
    require(net_map(before, strict=True) == net_map(after, strict=True), "连接变化")
    require(expected and expected.keys() <= old.keys(), "未定义变更位号")
    for ref, item in old.items():
        wanted = item.copy()
        for field, (previous, value) in expected.get(ref, {}).items():
            require(
                field in item and item[field] == previous and value != previous,
                "字段基线不符或变更无效",
            )
            wanted[field] = value
        require(wanted == new[ref], f"{ref} 存在计划外变更或未生效")
    return {
        "refs": len(expected),
        "fields": sum(map(len, expected.values())),
        "release": False,
    }
