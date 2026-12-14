"""S8 选型、试产、量产和发布报告合成回放。"""
from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from m02 import proposal_id, read_json, review, timestamp
import s8
import m11
import m04


def handoff():
    case = CASE.parent / "case-04-m04-schematic"
    plan, manual, drawing = [read_json(case / f) for f in ("plan.json", "evidence.json", "drawing.json")]
    ctx = plan["example_context"]
    plan["mass_production"] = True
    for part in plan["parts"]:
        part["lifecycle"] = "试产"
        for a in part.get("avl", []):
            a["lifecycle"] = "量产"
    plan["confirmed_id"] = manual["proposal_id"] = drawing["proposal_id"] = proposal_id(ctx, plan)
    drawing["fixture_erc"]["fingerprint"] = m04.fingerprint(drawing)
    result = m04.evaluate(ctx, plan, manual, drawing, timestamp(plan["example_time"]))
    assert result["review_ready"], result["issues"]
    assert set(result["handoff"]["S8"]["bom"]) == {p["code"] for p in plan["parts"]}


def run():
    handoff()
    plan = read_json(CASE.parent / "case-02-m02-selection/plan.json")
    ctx = plan["example_context"]
    now = timestamp(plan["example_time"])
    plan["confirmation_ref"] = "模拟确认"
    plan["mass_production"] = True
    part = plan["parts"][0]
    part["lifecycle"] = "量产"
    first = part["avl"][0]
    for alt in part["avl"]:
        alt["lifecycle"] = "量产"
    first.update(approved=True, equivalent=True, equivalence_ref="模拟规格表",
                 test_ref="模拟测试记录", approver="模拟批准人")
    for level in ("L1", "L2", "L3"):
        ctx["rigor_level"] = level
        plan["confirmed_id"] = proposal_id(ctx, plan)
        result = review(ctx, plan, now)
        assert result["review_ready"], result["issues"]
        if level == "L1":
            assert "S8" not in result
        else:
            assert result["S8"]["approved_count"] == 1
            approved = result["card"]["selections"][0]["approved_avl"]
            assert [a["mpn"] for a in approved] == [first["mpn"]]
    assert "S8" not in review(ctx, dict(plan, mass_production=False), now)
    for status in ("试产", "EOL"):
        other = deepcopy(plan)
        other["parts"][0]["lifecycle"] = status
        r = review(ctx, other, now)
        assert r["questions"] and not r["issues"]
        assert r["S8"]["eol"] == ([part["code"]] if status == "EOL" else [])
    rejected = []
    for key in ("equivalent", "equivalence_ref", "test_ref", "approver", "pin_to_pin", "lifecycle"):
        other = deepcopy(plan)
        row = other["parts"][0]
        del (row if key == "lifecycle" else row["avl"][0])[key]
        r = review(ctx, other, now)
        assert any(i.startswith("S8 ") for i in r["issues"]), key
        assert not r["review_ready"]
        if key != "lifecycle":
            assert not r["card"]["selections"][0]["approved_avl"]
        rejected.append(key)
    ctx["rigor_level"] = "L2"
    part["avl"][1]["lifecycle"] = "EOL"
    plan["confirmed_id"] = proposal_id(ctx, plan)
    result = review(ctx, plan, now)
    assert result["review_ready"]
    base = s8.baseline(result, plan)
    state = m11.fixture()
    state["schematic"] = {"handoff": {"S8": base, "proposal_id": plan["confirmed_id"]}}
    request = read_json(CASE.parent / "case-11-m11-release/request.json")
    request["selections"] = ["report"]
    factory = dict.fromkeys("capability certification capacity lead_time ref".split(), "模拟审核")
    factory["ready"] = True
    lot = dict(channel="模拟", marking="模拟", batch="B1", packaging="模拟",
               suspect=False, supply=part["supply"])
    issue = dict(line_action="模拟停线", root_cause="模拟原因", verification="模拟复验",
                 design_rule="模拟规则", closed=True)
    issue["8D"] = {f"D{i}": "模拟记录" for i in range(1, 9)}
    r = dict.fromkeys("channel_policy suspect_policy notice_review serial_rule batch_rule retention stop_rule replaceable diagnostic_port service_space".split(), "模拟")
    r.update(phase="试产", proposal_id=base["proposal_id"], finish_digest=request["finish_digest"],
             factories={"pcb": factory, "assembly": dict(factory)}, materials={part["code"]: lot},
             review_started_at=plan["review_started_at"], settlement=deepcopy(plan["budgets"]),
             eol_plans={base["eol"][0]: "模拟备选"}, variants=[dict(name="V1", difference="模拟差异")],
             incidents=[issue], notices=[dict(type=t, code=part["code"], ref="模拟",
                                             impact="模拟评估", action="模拟处置", resolved=True)
                                        for t in ("PCN", "PDN")])
    request["s8"] = r
    assert not s8.release(state, request, now)["production_ready"]
    r["phase"] = "量产"

    def reject(key, value, expected):
        other = deepcopy(request)
        obj = other["s8"]
        *path, field = key.split(".")
        for k in path:
            obj = obj[int(k) if isinstance(obj, list) else k]
        obj[field] = value
        try:
            s8.release(state, other, now)
        except ValueError as exc:
            assert expected in str(exc), exc
            rejected.append(key)
        else:
            raise AssertionError(key)

    reject("fai", {}, "FAI")
    r["fai"] = dict(version=request["version"], finish_digest=request["finish_digest"], serial="A1", batch="B1")
    for k in ("appearance", "dimensions", "function", "test_points"):
        r["fai"][k] = dict(design="模拟目标", measured="模拟值", evidence="模拟记录", passed=True)
    for k in ("appearance", "dimensions", "function", "test_points"):
        reject("fai."+k+".passed", False, "FAI")
    reject("fai.version", "old", "FAI")
    reject("factories.pcb.capacity", "", "capacity")
    reject("factories.assembly.ready", False, "未就绪")
    reject("materials.DEMO-ITEM.suspect", True, "隔离")
    reject("materials.DEMO-ITEM.supply.stock", 0, "库存")
    reject("materials.DEMO-ITEM.supply.moq", 99, "MOQ")
    reject("materials.DEMO-ITEM.replacement", {"mpn": "unknown"}, "未批准")
    reject("notices.1.resolved", False, "未关闭")
    reject("incidents.0.8D.D4", "", "D4")
    reject("incidents.0.closed", False, "8D")
    reject("retention", "", "retention")
    reject("eol_plans", {}, "EOL")
    reject("variants.0.difference", "", "difference")
    reject("settlement.power_w.limit", 0.01, "三本账")
    reject("settlement.cost_cny.limit", 999, "三本账")
    reject("service_space", "", "service_space")
    lot["replacement"] = dict(code="ALT", manufacturer="甲", mpn="DEMO-A")
    lot["supply"] = dict(part["supply"], code="ALT")
    with TemporaryDirectory(dir=CASE) as tmp:
        manifest = m11.publish(state, request, Path(tmp), "fixture", None, lambda: None, request["fixture_timestamp"])
        summary = manifest["production"]["S8"]
        assert summary["production_ready"] and "used" not in summary["settlement"]["cost_cny"]
        assert "厂方准备度" in next(Path(tmp).rglob("*Report.md")).read_text(encoding="utf8")
        s8.remember(state, manifest)
        assert state["s8_rules"] == ["模拟规则"]
    return dict(data_kind="fixture", approved=approved, rejected=rejected, phase=summary["phase"],
                rules=state["s8_rules"], actual_production=False)


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
