"""S8 已收片段的 M02 合成回放。"""
from copy import deepcopy
import json
from pathlib import Path
import sys

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from m02 import proposal_id, read_json, review, timestamp


def run():
    plan = read_json(CASE.parent / "case-02-m02-selection/plan.json")
    ctx = plan["example_context"]
    now = timestamp(plan["example_time"])
    plan["confirmation_ref"] = "模拟确认"
    plan["mass_production"] = True
    part = plan["parts"][0]
    part["lifecycle"] = "量产"
    first = part["avl"][0]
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
    return dict(data_kind="fixture", scope="仅已收到的 BOM 与 AVL 片段", approved=approved,
                rejected=rejected, s8_complete=False)


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
