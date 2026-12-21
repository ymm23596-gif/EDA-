"""M02 封装与装配核对，按每板统计。"""

import re

import interactions as qa

THT, SMT, MIX = "插件", "贴片", "混合"
UNKNOWN = "待核对"
PATTERNS = {
    THT: r"^(?:THT|THD|PTH|DIP|PDIP|AXIAL|RADIAL|TO-?220|TO-?92|HDR-?TH)(?![A-Z])|插件|直插",
    SMT: r"^(?:SMD|SMT|SOT|SOIC|SOP|SSOP|TSSOP|L?QFP|TQFP|[UT]?QFN|[FT]?BGA|DFN|[RCL]?(?:0201|0402|0603|0805|1206|1210|2512))(?![A-Z])|贴片",
}


def classify(part):
    pkg = str(part.get("package", "")).upper().strip()
    declared = part.get("mount")
    if declared and declared not in (SMT, THT, MIX):
        raise ValueError(f"{part['code']} 装配类型无效")
    hits = [key for key, pattern in PATTERNS.items() if re.search(pattern, pkg)]
    if len(hits) > 1:
        return UNKNOWN, "封装包含多种安装标识，需核对实际焊盘"
    if declared and hits and declared not in hits:
        return UNKNOWN, "装配声明与封装冲突"
    if declared:
        return declared, "器件声明，须与库和手册一致"
    return (hits[0], "封装标识") if len(hits) == 1 else (UNKNOWN, "缺少明确封装依据")


def evaluate(plan, auto=False):
    rows = []
    counts = {THT: 0, SMT: 0, MIX: 0, UNKNOWN: 0}
    complex_flags = []
    ic = 0
    for part in plan["parts"]:
        actual, basis = classify(part)
        count = int(part["quantity"])
        counts[actual] += count
        desc = " ".join(
            str(part.get(k, "")) for k in ("category", "role", "package", "mpn")
        )
        pins = part.get("pins") or []
        if isinstance(pins, dict) and "symbol" in pins:
            pins = pins["symbol"]
        if (
            re.search(
                r"FPGA|BGA|DDR|高速|射频|市电|高压|以太网|RGMII|隔离电源",
                desc,
                re.IGNORECASE,
            )
            or len(pins) > 24
        ):
            complex_flags.append(part["code"])
        if re.search(
            r"主控|芯片|运放|MCU|DC/DC|LDO|PMIC|SOIC|TSSOP|QFP|QFN|DIP-?\d",
            desc,
            re.IGNORECASE,
        ):
            ic += count
        rows.append(
            {
                "code": part["code"],
                "package": part["package"],
                "quantity": count,
                "mount": actual,
                "basis": basis,
            }
        )
    if sum(counts.values()) > 20 or ic > 2:
        complex_flags.append("超过 20 件或 2 颗 IC")
    if plan.get("complexity") in ("复杂", "complex"):
        complex_flags.append("项目指定复杂")
    simple = not complex_flags
    present = [k for k, v in counts.items() if v and k != UNKNOWN]
    pick = present[0] if len(present) == 1 else MIX
    question = None
    choice = plan.get("mounting")
    if not choice and simple and not auto:
        question = {
            "subject": "简单电路的器件安装方式",
            "options": [THT, SMT, MIX, "其它"],
            "recommended": pick,
            "reason": "按已选封装推荐，可按料号分别指定插件和贴片",
        }
    if (not choice and (not simple or auto)) or qa.delegated(choice):
        choice = pick
    custom = plan.get("mount_by_code", {})
    issues = []
    if choice and choice not in (THT, SMT, MIX, "其它"):
        raise ValueError("装配选择无效")
    if not isinstance(custom, dict) or (custom and choice != "其它"):
        raise ValueError("按料号指定装配方式须用其它，并填写 mount_by_code 对象")
    if choice == "其它" and set(custom) != {r["code"] for r in rows}:
        issues.append("其它方式须用 mount_by_code 逐料号说明装配方式")
    for row in rows:
        expected = custom.get(row["code"]) if choice == "其它" else choice
        if row["mount"] == UNKNOWN:
            issues.append(
                row["code"] + " " + row["basis"] + "，核对手册和封装后补充 mount"
            )
        elif (expected in (THT, SMT) or choice == "其它") and expected != row["mount"]:
            issues.append(f"{row['code']} 与装配要求不符，回 M02 重新选型及核对焊盘")
    return {
        "simple": simple,
        "complex_reasons": complex_flags,
        "choice": choice,
        "counts": counts,
        "parts": rows,
        "question": question,
        "issues": issues,
    }
