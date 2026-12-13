"""从 M02 确认方案回放 M03，所有知识库写入均使用隔离的临时目录。"""

from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from m02 import proposal_id, read_json, timestamp
from m03 import TOPICS, assess, recall, store_notes


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def run():
    plan = read_json(CASE / "plan.json")
    evidence = read_json(CASE / "evidence.json")
    context = plan["example_context"]
    now = timestamp(plan["example_time"])
    result = assess(context, plan, evidence, now)
    require(result["review_ready"], result["issues"])
    require(result["required"] == ["DEMO-ITEM"] and result["completed"] == 1, "必读清点")
    require(result["datasheets_read"][0]["source"] == "用户PDF", "来源顺序")
    require(result["handoff"]["M05"][0]["mandatory"] is True, "布局强制约束")
    require(len(result["handoff"]["M04"]["DEMO-ITEM"]["notes"]) == 7, "七项清单")
    blocked = {}

    def reject(label, report, reason):
        require(not report["review_ready"] and report["handoff"] is None, label)
        require(any(reason in issue for issue in report["issues"]), report["issues"])
        blocked[label] = report["issues"]

    for topic in TOPICS:
        variant = deepcopy(evidence)
        del variant["records"]["DEMO-ITEM"]["notes"][topic]
        reject(f"缺少{topic}", assess(context, plan, variant, now), topic)

    for path, value, reason in [
        ("DEMO-ITEM.read_complete", False, "未读完"),
        ("DEMO-ITEM.mpn", "OTHER", "型号"),
        ("DEMO-ITEM.symbol_types.1", "output", "库校验"),
        ("DEMO-ITEM.sources", {"网络检索": {"ref": "模拟手册 p.1", "revision": "A"}}, "证明边界"),
        ("DEMO-Q.quick_checks.电流", "", "电流"),
        ("DEMO-Q.quick_checks.封装", "OTHER", "封装"),
        ("DEMO-R.parameters_ok", False, "参数适用性"),
        ("DEMO-ITEM", {}, "缺少记录"),
    ]:
        variant = deepcopy(evidence)
        target = variant["records"]
        *keys, field = path.split(".")
        for key in keys:
            target = target[key]
        target[field] = value
        reject(path, assess(context, plan, variant, now), reason)

    promoted = dict(context, selection={"required_manuals": [{"code": "DEMO-R"}]})
    reject("用户指定必读", assess(promoted, plan, evidence, now), "缺少手册来源")
    teaching = dict(context, collaboration_mode="B 边教边做")
    coached_plan = dict(plan, architecture_explanation="模拟架构")
    reject("缺陪练指引", assess(teaching, coached_plan, evidence, now), "定位关键页")
    coached = deepcopy(evidence)
    coached["records"]["DEMO-ITEM"]["page_guide"] = "先看第 1 页，再对照第 3 页图 A。"
    require(assess(teaching, coached_plan, coached, now)["review_ready"], "陪练场景")
    for label, field, value in [("名称不符", "symbol", {"1": "B", "2": "A"}),
                                ("焊盘不符", "pads", ["1", "1"])]:
        changed = deepcopy(plan)
        changed["parts"][0]["pins"][field] = value
        changed["confirmed_id"] = proposal_id(context, changed)
        linked = dict(evidence, proposal_id=changed["confirmed_id"])
        reject(label, assess(context, changed, linked, now), "库校验")
    l1 = dict(context, rigor_level="L1")
    lighter = dict(plan, confirmed_id=proposal_id(l1, plan))
    linked = dict(evidence, proposal_id=lighter["confirmed_id"])
    brief = assess(l1, lighter, linked, now)
    require(brief["review_ready"] and "notes" not in brief["handoff"]["M04"]["DEMO-ITEM"], "L1 精简")
    require(brief["handoff"]["M05"] == result["handoff"]["M05"], "L1 保留布局约束")
    linked = deepcopy(linked)
    linked["records"]["DEMO-ITEM"]["read_complete"] = False
    reject("L1 未读", assess(l1, lighter, linked, now), "未读完")
    try:
        assess(l1, lighter, evidence, now)
    except ValueError as error:
        require("版本" in str(error), str(error))
    else:
        raise AssertionError("旧版本证据被接受")

    with tempfile.TemporaryDirectory(dir=CASE) as directory:
        root = Path(directory)
        store_notes(root, result, evidence["records"])
        require(not recall(root, "DEMO-PRIMARY"), "合成数据不入个人库")
        # 只在临时库中测试项目写入分支和重复执行。
        for _ in range(2):
            store_notes(root, dict(result, data_kind="project"), evidence["records"])
        require(len(recall(root, "DEMO-PRIMARY")) == 1 and not recall(root, "OTHER"), "去重与匹配")
    return {"fixture": result, "blocked": blocked, "stale_version_rejected": True,
            "isolated_cache_test": "通过", "teaching_and_L1": "通过"}


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
