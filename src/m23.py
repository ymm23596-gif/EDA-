"""装配变体与不装件核对。"""

from engineering import fields, ident, integer, outcome, require, seq, unique


def check(data):
    fields(data, "variant master bom placements dnp manual", "groups")
    variant = ident(data["variant"])
    master, bom = data["master"], data["bom"]
    require(
        isinstance(master, dict) and master and isinstance(bom, dict),
        "需要位号到料号的映射",
    )
    for table in (master, bom):
        for ref, code in table.items():
            ident(ref)
            ident(code)
    dnp, manual = (
        set(unique(x)) if x != [] else set() for x in (data["dnp"], data["manual"])
    )
    require(
        not dnp & manual and (dnp | manual) <= master.keys(),
        "手工件与不装位号冲突或未知",
    )
    expected = master.keys() - dnp
    issues = []
    for ref in sorted(expected | bom.keys()):
        if ref not in expected:
            issues.append(ref + " BOM 多装")
        elif ref not in bom:
            issues.append(ref + " BOM 漏件")
        elif bom[ref] != master[ref]:
            issues.append(ref + " 料号不符")
    groups = {}
    if "groups" in data:
        for group in seq(data["groups"]):
            fields(group, "name refs min max")
            name = ident(group["name"])
            refs = set(unique(group["refs"]))
            require(
                name not in groups and refs <= master.keys(), "装配组重复或含未知位号"
            )
            lo = integer(group["min"], 0, len(refs))
            hi = integer(group["max"], lo, len(refs))
            members = sorted(refs & expected)
            actual = sorted(refs & bom.keys())
            groups[name] = {"expected": members, "bom": actual, "allowed": [lo, hi]}
            if not (lo <= len(members) <= hi and lo <= len(actual) <= hi):
                issues.append(name + " 实装数量不符")
    smt = expected - manual
    seen = set()
    for ref in seq(data["placements"], 10000) if data["placements"] != [] else []:
        if ident(ref) in seen:
            issues.append(ref + " 重复贴装")
        if ref not in smt:
            issues.append(ref + " 非本版贴片位号")
        seen.add(ref)
    issues.extend(ref + " 漏贴" for ref in sorted(smt - seen))
    return outcome(
        {
            "variant": variant,
            "groups": groups,
            "fitted": sorted(expected),
            "dnp": sorted(dnp),
            "smt": sorted(smt),
        },
        issues,
    )
