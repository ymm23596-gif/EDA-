"""用独立合成数据回归 M02。只读示例，输出 JSON。"""

from copy import deepcopy
import json
from pathlib import Path
import sys

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from m02 import read_json, review, timestamp


def check(condition, label):
    if not condition:
        raise AssertionError(label)


def evaluate(plan):
    return review(plan["example_context"], plan, timestamp(plan["example_time"]))


def confirm(plan):
    plan["confirmation_ref"] = "仅限合成测试的确认记录"
    plan["confirmed_id"] = evaluate(plan)["proposal_id"]
    return evaluate(plan)


def run():
    plan = read_json(CASE / "plan.json")
    draft = evaluate(plan)
    check(not draft["review_ready"] and draft["questions"][0]["subject"] == "方案卡", "未确认")
    approved = confirm(plan)
    check(approved["review_ready"], approved["issues"])
    ledgers = approved["handoff"]["budgets"]
    check(ledgers["power_w"]["margin"] == "0.0", "十进制边界")
    check(ledgers["temperature_c"]["used"] == "49", "热点取最高温度")
    check(ledgers["cost_cny"] == {"over": False}, "默认显示范围")
    item = approved["card"]["selections"][0]
    check(item["needed"] == 10 and item["package"] == "DEMO-2", "数量与封装")
    check(item["derating_percent"] == "30" and "未按项目确认" in item["derating_basis"], "降额")

    blocked = {}
    changes = [
        ("引脚对调", "parts.0.pins.symbol", {"1": "B", "2": "A"}, "逐脚"),
        ("重复焊盘", "parts.0.pins.pads", ["1", "1"], "逐脚"),
        ("无货", "parts.0.supply.stock", 0, "库存不足"),
        ("缺失 MOQ", "parts.0.supply.moq", None, "查询证据"),
        ("起订量异常", "parts.0.supply.moq", 11, "MOQ 高于"),
        ("料号不符", "parts.0.supply.code", "DEMO-OTHER", "查询证据"),
        ("过期查询", "parts.0.supply.queried_at", "2026-12-10T10:00:00+08:00", "复核区间"),
        ("厂商重复", "parts.0.avl.1.manufacturer", "甲", "AVL"),
        ("越过工艺边界", "process.trace_mm", 0.1, "trace_mm"),
        ("超功耗", "budgets.power_w.limit", 0.1, "power_w 超预算"),
        ("超热预算", "budgets.temperature_c.limit", 40, "temperature_c 超预算"),
        ("超支", "budgets.cost_cny.limit", 1, "cost_cny 超预算"),
        ("缺账", "budgets", {}, "缺少预算"),
    ]
    for label, path, value, expected in changes:
        variant = deepcopy(plan)
        target = variant
        *keys, field = path.split(".")
        for key in keys:
            target = target[int(key)] if isinstance(target, list) else target[key]
        target[field] = value
        result = confirm(variant)
        check(not result["review_ready"] and any(expected in x for x in result["issues"]), label)
        blocked[label] = result["issues"]

    changed = deepcopy(plan)
    changed["boards"] = 4
    check(not evaluate(changed)["review_ready"], "改版不得沿用旧确认")
    changed["process"].update(special=["HDI"], cost_lead_note="模拟影响")
    check(confirm(changed)["questions"][0]["subject"] == "特种工艺", "特种工艺独立确认")
    changed = deepcopy(plan)
    changed["example_context"].update(rigor_level="L1", collaboration_mode="B 边教边做")
    del changed["budgets"]
    del changed["parts"][0]["avl"]
    check(not confirm(changed)["review_ready"], "陪练说明")
    changed["architecture_explanation"] = "合成教学说明"
    check(confirm(changed)["review_ready"], "L1 裁剪")
    changed["example_context"]["rigor_level"] = "L3"
    check(not confirm(changed)["review_ready"], "L3 恢复检查")

    candidate = {"function_equivalent": True, "board_unchanged": True, "equivalence_ref": "模拟依据",
                 "quote_ref": "模拟报价", "same_terms_ref": "模拟同条件"}
    part = plan["parts"][0]
    part.update(saving_target=True, search_ref="模拟候选记录", unit_cny=10, saving_candidates=[
        dict(candidate, code="ALT-A", unit_cny=7),
        dict(candidate, code="ALT-B", unit_cny=6),
        dict(candidate, code="ALT-C", unit_cny=1, board_unchanged=False),
        dict(candidate, code="ALT-D", unit_cny=10),
    ])
    check(confirm(plan)["review_ready"], "未启用时忽略候选")
    plan["example_context"]["cost_saving_mode"] = True
    choice = evaluate(plan)["questions"][0]
    check([v["code"] for v in choice["choices"]] == ["ALT-A", "ALT-B"], "等同候选完整性")
    check(choice["recommended"] == "ALT-B", "同条件推荐")
    part["saving_decision"] = "keep"
    check(confirm(plan)["review_ready"], "保留原方案")
    return {"data_kind": "fixture", "confirmed_example": approved,
            "blocked_variants": blocked, "确认失效与特殊工艺": "通过",
            "分级与教学": "通过", "候选分流与保留原方案": "通过"}


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
