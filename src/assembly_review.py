"""对同次回读的 Protel2 器件属性做跨端与供货封装核查。无外部请求。"""

import re
from collections import defaultdict


def devices(text):
    if "\ufffd" in text:
        raise ValueError("网表含损坏字符")
    result = {}
    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if line == "[":
            if start is not None:
                raise ValueError("器件块嵌套")
            start = i + 1
        elif line == "]":
            if start is None:
                raise ValueError("没有器件块起点")
            fields = lines[start:i]
            start = None
            if fields[-2:] != ["", "*"] or len(fields) % 2:
                raise ValueError("器件块字段不完整")
            keys = fields[:-2:2]
            if not all(keys) or len(keys) != len(set(keys)):
                raise ValueError("属性缺名或重复")
            item = dict(zip(keys, fields[1:-2:2], strict=True))
            ref = item.get("DESIGNATOR", "")
            if not ref.strip() or ref in result:
                raise ValueError("位号为空或重复")
            result[ref] = item
    if start is not None or not result:
        raise ValueError("网表缺少完整器件")
    return result


FIELDS = (
    "FOOTPRINT",
    "PARTTYPE",
    "Supplier Part",
    "Manufacturer Part",
    "Manufacturer",
    "Add into BOM",
    "Convert to PCB",
    "Unique ID",
    "Value",
    "Device",
)


def audit(schematic, pcb):
    a, b = devices(schematic), devices(pcb)
    mismatch = []
    missing = []
    unknown = []
    skip = []
    package = []
    checked = []
    by_code = defaultdict(lambda: defaultdict(list))
    for ref in sorted(a.keys() | b.keys()):
        if ref not in a or ref not in b:
            mismatch.append([ref, "缺失位号"])
            continue
        row = a[ref]
        diff = [field for field in FIELDS if row.get(field) != b[ref].get(field)]
        if diff:
            mismatch.append([ref, *diff])
        include = row.get("Add into BOM")
        if include == "no":
            skip.append(ref)
            continue
        if include != "yes" or diff:
            unknown.append(ref)
            continue
        code = (row.get("Supplier Part") or "").strip()
        land = row.get("FOOTPRINT", "")
        vendor = row.get("Supplier Footprint", "")
        if not code:
            missing.append(ref)
        elif land:
            by_code[code][land].append(ref)
        if vendor != b[ref].get("Supplier Footprint", ""):
            mismatch.append([ref, "Supplier Footprint"])
            unknown.append(ref)
            continue
        # 只处理明确同口径的 RC 规范封装，不能将公制或描述文字静默换算。
        match = re.fullmatch(
            r"[RC](01005|0201|0402|0603|0805|1206|1210|2010|2512)", land
        )
        if not match or not re.fullmatch(
            r"01005|0201|0402|0603|0805|1206|1210|2010|2512", vendor
        ):
            unknown.append(ref)
            continue
        checked.append(ref)
        if match[1] != vendor:
            package.append(
                {
                    "ref": ref,
                    "code": code,
                    "pcb": land,
                    "supplier": vendor,
                    "mpn": row.get("Manufacturer Part"),
                    "value": row.get("Name"),
                }
            )
    groups = {code: dict(items) for code, items in by_code.items() if len(items) > 1}
    return {
        "refs": len(a.keys() | b.keys()),
        "cross_side": mismatch,
        "excluded": skip,
        "checked": checked,
        "unclassified": unknown,
        "missing_codes": missing,
        "package_conflicts": package,
        "mixed_land_patterns": groups,
        "release": False,
    }


def verify_reopened(before, after):
    """同一端、同一版本重开后仅允许器件内部属性调序。网络段保留逐字比较。"""
    from m18_facts import net_map

    old, new = devices(before), devices(after)
    if list(old) != list(new) or old != new:
        raise ValueError("重开后位号顺序或器件属性发生变化")
    if net_map(before, strict=True) != net_map(after, strict=True):
        raise ValueError("重开后网表端点发生变化")

    def exterior(source):
        # 器件属性已按位号、字段名和值逐项比完，仅跳过这些行。
        result = []
        inside = False
        for line in source.splitlines(keepends=True):
            marker = line.rstrip("\r\n")
            if marker == "[":
                inside = True
                result.append(line)
            elif marker == "]":
                inside = False
                result.append(line)
            elif not inside:
                result.append(line)
        return result

    if exterior(before) != exterior(after):
        raise ValueError("网表头、网络记录或器件块边界发生变化")
    return [ref for ref in old if list(old[ref]) != list(new[ref])]
