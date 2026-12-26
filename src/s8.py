"""K27 量产项目的物料基线、首件与供应链发布审核。"""

from datetime import datetime, timezone

STATES = ("试产", "量产", "EOL")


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
        if row.get("code")!=code or row.get("mpn")!=part.get("mpn") or row.get("quantity")!=part.get("quantity"):
            issues.append(f"S8 {code} 与选型 BOM 身份或用量不一致")
        status = part.get("lifecycle")
        row["lifecycle"] = status
        if status not in STATES:
            issues.append(f"S8 {code} 生命周期缺失或无效")
        elif status == "EOL":
            eol.append(code)
        approved, seen = [], set()
        row["alternates"] = []
        for alt in part.get("avl", []):
            if not all(text_value(alt.get(k)) for k in ("manufacturer", "mpn")):
                issues.append(f"S8 {code} 替代件身份不全")
                continue
            key = tuple(alt[k].strip().casefold() for k in ("manufacturer", "mpn"))
            if key in seen or key[1] == str(part.get("mpn")).strip().casefold():
                issues.append(f"S8 {code} 替代件重复或与主料相同")
                continue
            seen.add(key)
            if alt.get("lifecycle") not in STATES:
                issues.append(f"S8 {code} {alt['mpn']} 替代料生命周期无效")
                continue
            row["alternates"].append({k: alt[k] for k in ("manufacturer", "mpn", "lifecycle")})
            if alt["lifecycle"] == "EOL":
                eol.append(f"{code}/{alt['manufacturer']}/{alt['mpn']}")
            if alt.get("approved") is not True:
                continue
            required = ("equivalence_ref", "test_ref", "approver")
            if alt.get("equivalent") is not True or not all(text_value(alt.get(k)) for k in required):
                issues.append(f"S8 {code} {alt['mpn']} 缺参数等同验证、测试依据或批准人")
                continue
            if part.get("critical") is not False and alt not in row["avl_note"]:
                issues.append(f"S8 {code} {alt['mpn']} 未通过 M02 引脚兼容检查")
                continue
            approved.append({k: alt[k] for k in ("manufacturer", "mpn", "lifecycle", *required)})
        row["approved_avl"] = approved
    return {"scope": "BOM 与 AVL 预检，等待 M11", "complete": False,
            "eol": eol, "approved_count": sum(len(row["approved_avl"]) for row in bom)}


def check(ok, msg):
    if not ok:
        raise ValueError("S8 " + msg)


def refs(row, names):
    for key in names.split():
        check(isinstance(row.get(key), str) and row[key].strip(), "缺少 " + key)


def limits(ledger):
    from m10 import digest
    from m02 import number
    return digest({k: str(number(ledger[k]["limit"], k, minimum=None).normalize())
                   for k in ("power_w", "cost_cny", "temperature_c")})


def baseline(selected, plan):
    return {"eol": selected["S8"]["eol"], "proposal_id": selected["proposal_id"],
            "limits": limits(plan["budgets"]), "initial": selected["handoff"]["budgets"],
            "bom": {p["code"]: {k: p[k] for k in ("mpn", "needed", "lifecycle", "alternates", "approved_avl")}
                    for p in selected["card"]["selections"]}}


def release(state, record, now=None):
    from m02 import budgets, check_supply, timestamp
    source = (state.get("schematic") or {}).get("handoff") or {}
    base = source.get("S8")
    if state["rigor_level"] == "L1":
        return None
    if not base and not active(state, record) and "s8" not in record:
        return None
    check(base and base["proposal_id"] == source["proposal_id"], "缺同版 M02 物料基线")
    r = record.get("s8", {})
    check(r.get("proposal_id") == base["proposal_id"] and r.get("finish_digest") == record["finish_digest"],
          "量产审核与选型或版图版本不符")
    check(r.get("phase") in ("试产", "量产"), "未指定发布阶段")
    production = r["phase"] == "量产"
    for kind in ("pcb", "assembly"):
        factory = r["factories"][kind]
        refs(factory, "capability certification capacity lead_time ref")
        check(factory.get("ready") is True, kind+" 厂方未就绪")
    refs(r, "channel_policy suspect_policy notice_review serial_rule batch_rule retention stop_rule "
            "replaceable diagnostic_port service_space")
    check(set(r["materials"]) == set(base["bom"]), "物料清单不一致")
    start = timestamp(r["review_started_at"])
    now = now or datetime.now(timezone.utc)
    for code, item in base["bom"].items():
        lot = r["materials"][code]
        refs(lot, "channel marking batch packaging")
        check(lot.get("suspect") is False, code+" 可疑批次须隔离处置并重新送审")
        purchase = {"code": code}
        if "replacement" in lot:
            alt = lot["replacement"]
            check(any(all(a[k] == alt.get(k) for k in ("manufacturer", "mpn")) and a["lifecycle"] != "EOL"
                      for a in item["approved_avl"]), code+" 未批准或已停产的替代件")
            refs(alt, "code")
            check(alt["code"] != code, "替代采购料号与主料相同")
            purchase = alt
        faults = check_supply({"code": purchase["code"], "supply": lot["supply"]}, item["needed"], start, now)
        check(not faults, code+" "+"、".join(faults))
    for key in base["eol"]:
        action = r.get("eol_plans", {}).get(key)
        check(isinstance(action, str) and action.strip(), "缺少 EOL 预案 "+key)
    for name in ("notices", "variants", "incidents"):
        check(isinstance(r.get(name), list), name+" 须明确登记")
    for note in r["notices"]:
        check(note["type"] in ("PCN", "PDN") and note["code"] in base["bom"], "变更通知未关联物料")
        refs(note, "ref impact action")
        check(note.get("resolved") is True, "变更影响未关闭")
    for variant in r["variants"]:
        refs(variant, "name difference")
    rules = []
    for issue in r["incidents"]:
        refs(issue, "line_action root_cause verification design_rule")
        refs(issue["8D"], "D1 D2 D3 D4 D5 D6 D7 D8")
        check(issue.get("closed") is True, "8D 未关闭")
        rules.append(issue["design_rule"])
    errors = []
    final = budgets(r["settlement"], errors, state.get("cost_saving_mode") is True)
    check(not errors and limits(r["settlement"]) == base["limits"], "三本账超限、缺失或基线变化")
    if production:
        fai = r.get("fai", {})
        check(fai.get("version") == record["version"] and fai.get("finish_digest") == record["finish_digest"],
              "缺少同版 FAI")
        refs(fai, "serial batch")
        for key in ("appearance", "dimensions", "function", "test_points"):
            row = fai.get(key, {})
            refs(row, "design measured evidence")
            check(row.get("passed") is True, "FAI "+key+" 未通过")
    return {"phase": r["phase"], "production_ready": production, "baseline": base,
            "settlement": final, "rules": rules,
            "audit": {k: v for k, v in r.items() if k != "settlement"}}


def remember(state, manifest):
    summary = manifest.get("production", {}).get("S8")
    if summary:
        state["s8_rules"] = list(dict.fromkeys(state.get("s8_rules", []) + summary["rules"]))
