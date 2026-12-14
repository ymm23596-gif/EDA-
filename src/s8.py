"""K27 已收到部分：量产项目 BOM 生命周期和 AVL 批准资料预检。"""


def active(context, plan):
    if context["rigor_level"] == "L1":
        return False
    baseline = context.get("requirements_baseline")
    flags = [obj["mass_production"] for obj in (context, baseline, plan)
             if isinstance(obj, dict) and "mass_production" in obj]
    if any(type(v) is not bool for v in flags) or len(set(flags)) > 1:
        raise ValueError("S8 量产标记须为一致的布尔值")
    return any(flags)


def inspect(parts, bom, issues):
    from m02 import text_value

    eol = []
    for part, row in zip(parts, bom, strict=True):
        code = part["code"]
        status = part.get("lifecycle")
        row["lifecycle"] = status
        if status not in ("试产", "量产", "EOL"):
            issues.append(f"S8 {code} 生命周期缺失或无效")
        elif status == "EOL":
            eol.append(code)
        approved, seen = [], set()
        for alt in part.get("avl", []):
            if not all(text_value(alt.get(k)) for k in ("manufacturer", "mpn")):
                issues.append(f"S8 {code} 替代件身份不全")
                continue
            key = tuple(alt[k].strip().casefold() for k in ("manufacturer", "mpn"))
            if key in seen or key[1] == str(part.get("mpn")).strip().casefold():
                issues.append(f"S8 {code} 替代件重复或与主料相同")
                continue
            seen.add(key)
            if alt.get("approved") is not True:
                continue
            required = ("equivalence_ref", "test_ref", "approver")
            if alt.get("equivalent") is not True or not all(text_value(alt.get(k)) for k in required):
                issues.append(f"S8 {code} {alt['mpn']} 缺参数等同验证、测试依据或批准人")
                continue
            if part.get("critical") is not False and alt not in row["avl_note"]:
                issues.append(f"S8 {code} {alt['mpn']} 未通过 M02 引脚兼容检查")
                continue
            approved.append({k: alt[k] for k in ("manufacturer", "mpn", *required)})
        row["approved_avl"] = approved
    return {"scope": "BOM 生命周期与批准资料预检", "complete": False,
            "eol": eol, "approved_count": sum(len(row["approved_avl"]) for row in bom)}
