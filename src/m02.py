"""从 M01 状态和选型证据生成方案复核卡。不会修改工程或下单。"""

import interactions as qa
import argparse
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from controller import read_json as read_json
from m01 import query

ROOT = Path(__file__).resolve().parents[1]


def library_search(client, session, keyword, offset):
    """只读查询当前 CLI 会话。查询参数通过 JSON 传递，结果保留原始库标识。"""
    from m01 import require_session
    require_session(query, client, session)
    doc = query(client, "doc", "api", "--class-name", "LIB_Device",
                "--method-name", "batchSearchDevices")
    if "eda.lib_Device.batchSearchDevices" not in doc.get("example", ""):
        raise ValueError("当前客户端的内置库方法签名需重新核对")
    if not keyword.strip() or offset < 0:
        raise ValueError("请提供有效的器件关键词和非负分页起点")
    options = {"uid": "lcsc", "queries": [{"wd": keyword.strip(), "limit": 3, "offset": offset}]}
    groups = query(client, "invoke", "--session", session, "--timeout", "20000",
                   "--code", "return await eda.lib_Device.batchSearchDevices(__CLI__.args);",
                   "--args", json.dumps(options))
    if not isinstance(groups, list):
        raise ValueError("内置库返回了意外的分组格式")
    candidates = []
    for group in groups:
        for device in group["devices"]:
            candidates.append({"uuid": device["uuid"], "title": device["displayTitle"],
                               "symbol": (device.get("symbol") or {}).get("displayTitle"),
                               "footprint": (device.get("footprint") or {}).get("displayTitle")})
    return {"keyword": keyword, "offset": offset, "total": sum(g["total"] for g in groups),
            "candidates": candidates, "scope": "模糊命中，须核对型号、料号、封装与手册"}


def number(value, label, integer=False, minimum=0):
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise ValueError(f"{label} 需要数值")
    value = Decimal(str(value))
    if not value.is_finite() or (minimum is not None and value < minimum):
        raise ValueError(f"{label} 数值越界")
    if integer and value != value.to_integral_value():
        raise ValueError(f"{label} 需要整数")
    return value


def timestamp(value):
    date = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if date.tzinfo is None:
        raise ValueError("采集时间须包含时区")
    return date


def text_value(value):
    return isinstance(value, str) and bool(value.strip())


def budgets(ledgers, issues, show_cost):
    result = {}
    for key in ("power_w", "cost_cny", "temperature_c"):
        ledger = ledgers.get(key, {})
        entries = ledger.get("entries", {})
        if not entries or ledger.get("limit") is None or not text_value(ledger.get("basis")):
            issues.append(f"三本账 {key} 缺少预算上限、分项或依据")
            continue
        minimum = None if key == "temperature_c" else 0
        amounts = [number(x, key, minimum=minimum) for x in entries.values()]
        used = max(amounts) if key == "temperature_c" else sum(amounts)
        limit = number(ledger["limit"], key, minimum=minimum)
        result[key] = {"used": str(used), "limit": str(limit), "margin": str(limit - used),
                       "over": used > limit, "basis": ledger["basis"]}
        if key == "cost_cny" and not show_cost:
            result[key] = {"over": used > limit}
        if used > limit:
            issues.append(f"三本账 {key} 超预算")
    return result


def check_pins(part):
    pins = part.get("pins", {})
    spec = pins.get("datasheet", {})
    pads = pins.get("pads", [])
    if not (text_value(part.get("datasheet_ref")) and text_value(part.get("editor_ref"))
            and text_value(part.get("package")) and isinstance(spec, dict) and spec
            and all(text_value(k) and text_value(v) for k, v in spec.items())):
        return False
    return (spec == pins.get("symbol") and isinstance(pads, list)
            and all(text_value(pad) for pad in pads)
            and len(pads) == len(spec) and set(pads) == set(spec))


def reading_level(part):
    """从已确认的选型记录确定研读级别。未识别的分类先按必读处理。"""
    if part.get("user_required") or part.get("expensive_core") or part.get("critical"):
        return "必读"
    category = part.get("category") or part.get("role") or ""
    category = category.strip().upper()
    if category in {"二极管", "MOS", "MOSFET", "LDO", "电平转换", "连接器"}:
        return "快速核对"
    if category in {"电阻", "电容", "电感", "LED", "排针", "按键", "保险丝"}:
        return "参数核对"
    return "必读"


def procurement(supply, needed):
    """损耗按批计，采购总数向上取整至包装倍数。"""
    stock = int(number(supply["stock"], "库存", integer=True))
    moq = int(number(supply["moq"], "MOQ", integer=True, minimum=1))
    step = int(number(supply.get("order_multiple", 1), "包装倍数", integer=True, minimum=1))
    loss = int(number(supply.get("attrition_qty", 0), "批次损耗数", integer=True))
    demand = int(needed) + loss
    order = ((max(demand, moq) + step - 1) // step) * step
    return {"installed": int(needed), "with_attrition": demand, "rounded": order,
            "shortage": max(0, order-stock), "surplus": order-demand}


def check_supply(part, needed, start, now):
    supply = part.get("supply", {})
    required = ("stock", "moq", "queried_at")
    if (any(supply.get(k) is None for k in required) or supply.get("code") != part["code"]
            or supply.get("provider") != "LCSC-CN"
            or not text_value(supply.get("source"))):
        return ["缺少与所选料号对应的库存、MOQ 或查询证据"]
    checked = timestamp(supply["queried_at"])
    quantities = procurement(supply, needed)
    moq = number(supply["moq"], "MOQ", integer=True, minimum=1)
    problems = []
    if not start <= checked <= now:
        problems.append("库存采集时间不在本次选型复核区间")
    if "valid_until" in supply and timestamp(supply["valid_until"]) < now:
        problems.append("库存与起订量核对依据已过期")
    if quantities["shortage"]:
        problems.append("可购库存不足")
    if moq > quantities["with_attrition"]:
        problems.append("MOQ 高于本次需求")
    return problems


def savings_question(part, issues):
    if part.get("saving_decision") == "keep":
        return None
    if part.get("critical") is not True and part.get("saving_target") is not True:
        return None
    if not text_value(part.get("search_ref")):
        issues.append(f"{part['code']} 缺少候选检索记录")
    eligible = []
    for alt in part.get("saving_candidates", []):
        if (alt.get("function_equivalent") is True and alt.get("board_unchanged") is True
                and text_value(alt.get("code")) and alt["code"] != part["code"]
                and text_value(alt.get("equivalence_ref")) and text_value(alt.get("quote_ref"))
                and text_value(alt.get("same_terms_ref"))):
            price = number(alt["unit_cny"], "替代单价")
            original = number(part["unit_cny"], "原单价")
            if price < original:
                eligible.append({"code": alt["code"], "original_cny": str(original),
                                 "unit_cny": str(price), "basis": alt["equivalence_ref"],
                                 "quote": alt["quote_ref"], "terms": alt["same_terms_ref"]})
    if eligible:
        return {"subject": part["code"], "reason": "⭐ 同条件报价且整板功能等同",
                "choices": eligible, "recommended": min(eligible, key=lambda a: Decimal(a["unit_cny"]))["code"],
                "other_options": ["保持原方案", "补充约束后复核", "其它"]}
    return None


def check_process(process, issues, questions):
    if not text_value(process.get("profile")) or not text_value(process.get("factory_ref")):
        issues.append("缺少工艺档位或板厂能力依据")
    limits = process.get("limits", {})
    for key in ("layers", "thickness_mm", "trace_mm", "space_mm", "via_drill_mm"):
        bounds = limits.get(key)
        if not isinstance(bounds, list) or len(bounds) != 2 or key not in process:
            issues.append(f"缺少工艺值或板厂区间 {key}")
            continue
        actual = number(process[key], key, integer=key == "layers")
        if actual == 0 or not number(bounds[0], key) <= actual <= number(bounds[1], key):
            issues.append(f"所选工艺档位不支持 {key}")
    special = process.get("special")
    if not isinstance(special, list) or not all(text_value(item) for item in special):
        issues.append("特种工艺清单缺失或格式有误")
    elif special:
        if not text_value(process.get("cost_lead_note")):
            issues.append("特种工艺缺少费用与交期说明")
        if not text_value(process.get("confirmation_ref")):
            questions.append({"subject": "特种工艺", "options": ["保留常规工艺 ⭐", "确认特种工艺", "调整约束", "其它"],
                              "impact": process.get("cost_lead_note")})


def proposal_id(context, plan):
    from s8 import active
    # 库存刷新本身不改变方案，供应异常仍由独立的检查拦截。
    keys = ("requirements_baseline", "function", "boards", "process", "budgets")
    data = {key: plan.get(key) for key in keys}
    for key in ("mounting","mount_by_code","complexity"):
        if key in plan:
            data[key]=plan[key]
    if plan.get("s12"):
        data["s12"] = plan["s12"]
    if plan.get("s13"):
        data["s13"] = plan["s13"]
    data["rigor_level"] = context["rigor_level"]
    if active(context, plan):
        data["mass_production"] = True
    data["parts"] = [{k: v for k, v in part.items() if k != "supply"} for part in plan["parts"]]
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def supply_snapshot(part, faults):
    status=str(part.get("lifecycle") or "").strip().upper()
    source=part.get("supply") or {}
    return {
        "code":part["code"], "lifecycle":status or "未提供",
        "risk":"停产" if status in {"EOL","停产","OBSOLETE","DISCONTINUED"}
               else "不推荐新设计" if status in {"NRND","不推荐新设计"} else None,
        "stock":source.get("stock"), "moq":source.get("moq"), "queried_at":source.get("queried_at"),
        "scan":"需复核" if faults else "选型记录已核对",
    }


def review(context, plan, now):
    level = context["rigor_level"]
    if level not in ("L1", "L2", "L3") or type(context["cost_saving_mode"]) is not bool:
        raise ValueError("请先从 M01 恢复已确认的严谨度与任务设置")
    if not context.get("requirements_baseline") or not context.get("collaboration_mode"):
        raise ValueError("缺少 M01 需求基线或协作模式")
    if plan.get("requirements_baseline") != context["requirements_baseline"]:
        raise ValueError("方案引用的需求基线与 M01 不一致")
    issues, questions, notes, bom, manuals, supply_issues = [], [], [], [], [], []
    inventory=[]
    if plan.get("data_kind") == "project":
        notes.append("满足功能和可靠性时优先立创 SMT 基础库，优先核对常规或免费打样工艺边界。")
    start = timestamp(plan["review_started_at"])
    if start > now:
        raise ValueError("复核起始时间晚于当前时间")
    boards = number(plan["boards"], "制板数量", integer=True, minimum=1)
    process = plan.get("process", {})
    check_process(process, issues, questions)
    function = plan.get("function")
    if level != "L1" and not text_value(function):
        issues.append("缺少方案功能说明")
    teaching = "边教边做" in context["collaboration_mode"]
    if teaching and not text_value(plan.get("architecture_explanation")):
        issues.append("陪练模式缺少架构选型说明")
    seen = set()
    for part in plan["parts"]:
        code = part["code"]
        if not text_value(code) or code.strip()!=code or code.casefold() in seen:
            raise ValueError("每个采购料号须唯一，重复器件请汇总用量")
        seen.add(code.casefold())
        needed = boards * number(part["quantity"], "单板用量", integer=True, minimum=1)
        if not text_value(part.get("role")) or not text_value(part.get("mpn")):
            issues.append(f"{code} 器件型号或用途缺失")
        pins_ok = check_pins(part)
        if not pins_ok:
            issues.append(f"{code} 手册、符号与封装逐脚追溯未通过")
        if reading_level(part) == "必读":
            manuals.append({"code": code, "datasheet_ref": part.get("datasheet_ref")})
        if part.get("library") == "extended":
            notes.append(f"{code} 属扩展库，须核对扩展费与备料周期")
        elif part.get("library") not in ("basic", "not_smt"):
            issues.append(f"{code} 尚未核实 SMT 库类别")
        faults = check_supply(part, needed, start, now)
        snap=supply_snapshot(part,faults)
        supply=part.get("supply") or {}
        if {"order_multiple","attrition_qty"} & supply.keys() and all(supply.get(k) is not None for k in ("moq","stock")):
            snap["quantity_check"]=procurement(supply,needed)
        inventory.append(snap)
        if snap["risk"]:
            notes.append(f"{code} {snap['lifecycle']} · {snap['risk']}，请复核厂商生命周期通知与 S12 替代路径")
        if faults:
            supply_issues.append({"code": code, "issues": faults})
            issues.extend(f"{code} {fault}" for fault in faults)
            questions.append({"subject": code, "reason": "供应异常",
                              "options": ["核实可供应替代料 ⭐", "调整采购数量", "等待补货", "其它"]})
        derating = part.get("derating", {})
        if text_value(derating.get("curve_ref")) and text_value(derating.get("target_ref")):
            margin = number(derating["percent"], "降额百分比")
            if margin > 100:
                raise ValueError("降额百分比超过 100")
            basis = "手册曲线与项目目标"
        else:
            margin = 50 if part.get("severe") is True else 30
            basis = "缺省降额未按项目确认"
            notes.append(f"{code} {basis}")
        avl = []
        if type(part.get("critical")) is not bool:
            issues.append(f"{code} 未判定是否为关键物料")
        if level != "L1" and part.get("critical") is True:
            avl = [a for a in part.get("avl", []) if text_value(a.get("manufacturer"))
                   and text_value(a.get("mpn")) and a["mpn"].strip().casefold() != str(part.get("mpn")).strip().casefold()
                   and a.get("pin_to_pin") is True and text_value(a.get("evidence"))]
            if (len({a["manufacturer"].strip().casefold() for a in avl}) < 2
                    or len({a["mpn"].strip().casefold() for a in avl}) < 2):
                issues.append(f"{code} 缺少两家有 pin-to-pin 依据的 AVL 备选")
        bom.append({"code": code, "mpn": part.get("mpn"), "role": part.get("role"),
                    "package": str(part.get("package") or "").strip().upper(),
                    "quantity": part["quantity"], "needed": int(needed),
                    "derating_percent": str(margin), "derating_basis": basis, "avl_note": avl,
                    "pin_check": pins_ok, "editor_ref": part.get("editor_ref"),
                    "library": part.get("library")})
        if context["cost_saving_mode"]:
            choice = savings_question(part, issues)
            if choice:
                questions.append(choice)
    if not bom:
        issues.append("候选清单为空")
    from s8 import active, inspect as inspect_supply
    supply_review = inspect_supply(plan["parts"], bom, issues) if active(context, plan) else None
    if supply_review and supply_review["eol"]:
        notes.append("S8 EOL 物料待复核：" + "、".join(supply_review["eol"]))
    from s12 import select, TRIGGERS
    variant = select(plan,context)
    from s13 import select as select_asset
    transfer = select_asset(plan,context)
    if transfer:
        notes.append("S13 "+transfer["name"]+" 已匹配，移植后按参考级独立回归")
    elif plan.get("historical_assets"):
        notes.append("S13 可评估历史子系统，请核对资产来源、端口边界与验证记录")
    triggered = (supply_issues or plan.get("upgrade_reason") in TRIGGERS or
                 any(p["risk"]=="停产" for p in inventory))
    if not variant and triggered:
        notes.append("S12 已触发，请复核替代需求，非同脚位方案需单独重映射并回归")
    if any(p["risk"]=="停产" for p in inventory):
        questions.append({"subject":"S12 停产件处置","options":[
            "核对供应与替代路径 ⭐","评估同脚位 AVL","评估改版变体","其它"]})
    ledger = {} if level == "L1" else budgets(plan.get("budgets", {}), issues, context["cost_saving_mode"])
    digest = proposal_id(context, plan)
    project=plan.get("data_kind")=="project"
    previous=context.get("selection") or {}
    saved=project and previous.get("automatic_confirmation") is True and previous.get("confirmed_id")==digest
    auto=project and qa.mode.active()
    decisions=[]
    if auto:
        for q in questions:
            pick=q.get("recommended") or q["options"][0]
            decisions.append({"subject":q["subject"],"next":pick})
            issues.append(f'{q["subject"]} 自动决定「{pick}」，完成处理后重核方案')
        questions.clear()
    assembly=None
    if project:
        from mounting import evaluate
        assembly=evaluate(plan,auto or saved)
        issues.extend(assembly["issues"])
        if assembly["question"]:
            questions.append(assembly["question"])
    confirmed=text_value(plan.get("confirmation_ref")) and plan.get("confirmed_id")==digest
    if not auto and not saved and not confirmed:
        questions.append({"subject": "方案卡", "options": ["核对后确认 ⭐", "调整选型", "补充需求", "其它"]})
    card = {"selections": bom, "inventory":inventory}
    if assembly:
        card["assembly"]=assembly
    if auto and not confirmed:
        notes.append("全自动模式按本版方案决策，未决项仍阻止放行。")
    if level != "L1":
        card["function"] = function
    if teaching:
        card["architecture_explanation"] = plan.get("architecture_explanation")
    return {
        **({"automatic_actions":decisions} if decisions else {}),
        **({"automatic_confirmation":True} if (auto or saved) and not issues and not questions else {}),
        "review_ready": not issues and not questions,
        **({"S12": variant} if variant else {}),
        **({"S13": transfer} if transfer else {}),
        **({"S8": supply_review} if supply_review else {}),
        "proposal_id": digest, "card": card, "issues": issues, "questions": [qa.decorate(q) for q in questions],
        "notes": notes, "handoff": {"process": process, "budgets": ledger,
                                   "required_manuals": manuals, "supply_exceptions": supply_issues},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", nargs="?", type=Path)
    parser.add_argument("--example", action="store_true", help="使用标记为 fixture 的独立样例上下文")
    parser.add_argument("--catalog", type=Path, help="CDFER 基础库及优选料 CSV，独立离线预检")
    parser.add_argument("--bom", type=Path, help="按位号合并同料号 BOM 用量")
    parser.add_argument("--boards", type=int, help="BOM 对应的板数")
    parser.add_argument("--lookup", help="精确查找 C 编号或厂商型号")
    parser.add_argument("--needed", type=int, help="离线预检所需总数")
    parser.add_argument("--package", help="对照目标封装")
    parser.add_argument("--library", metavar="KEYWORD", help="查询编辑器内置系统库")
    parser.add_argument("--client", default="lceda-pro")
    parser.add_argument("--session", help="本任务已打开的 CLI 会话 ID")
    parser.add_argument("--offset", type=int, default=0)
    from workflow import arguments, record as record_stage
    args = arguments(parser)
    if args.bom is not None or args.boards is not None:
        from m02_catalog import screen_bom
        if (args.example or args.record_state or args.session is not None or
            any(x is not None for x in (args.library,args.lookup,args.plan,args.package,args.needed))
            or not args.catalog or not args.bom or not args.boards or args.boards < 1):
            parser.error("按板数核对仅使用 --catalog、--bom 和正整数 --boards")
        result = screen_bom(args.catalog,args.bom.read_bytes(),args.boards)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0
    if args.catalog is not None:
        from m02_catalog import screen
        if (args.example or args.record_state or args.library is not None or args.session
                or (args.plan is None)==(args.lookup is None)
                or (args.plan and (args.package is not None or args.needed is not None))):
            parser.error("离线筛查单独使用，选择 --lookup 或方案文件，不能写入工程")
        plan = read_json(args.plan) if args.plan else None
        print(json.dumps(screen(args.catalog,plan,args.lookup,args.needed,args.package),ensure_ascii=False,indent=2))
        return 0
    if args.lookup is not None or args.needed is not None or args.package is not None:
        parser.error("请提供 --catalog 零件 CSV")
    if args.library is not None:
        if not args.session or args.example or args.plan:
            parser.error("查库需提供 --session，并与方案复核分开运行")
        result = library_search(args.client, args.session, args.library, args.offset)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    context = read_json(ROOT / ".eda-master/state.json")
    if not args.example and not context.get("requirements_baseline"):
        print(json.dumps({"stage": "等待硬件需求基线", "rigor_level": context["rigor_level"],
                          "hardware_review_started": False}, ensure_ascii=False))
        return 2 if args.plan else 0
    if not args.plan:
        parser.error("需要方案输入文件")
    plan = read_json(args.plan)
    if args.example:
        if plan.get("data_kind") != "fixture":
            raise ValueError("样例模式仅处理标记为 fixture 的数据")
        context = plan["example_context"]
        now = timestamp(plan["example_time"])
    else:
        if plan.get("data_kind") != "project":
            raise ValueError("真实项目只接受 project 证据")
        now = datetime.now(timezone.utc)
    result = review(context, plan, now)
    result["data_kind"] = plan["data_kind"]
    if args.record_state:
        record_stage(ROOT, context, 2, result)
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    return 0 if result["review_ready"] else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError,
            subprocess.SubprocessError) as exc:
        print(f"M02 输入或证据格式有误：{exc}", file=sys.stderr)
        sys.exit(1)
