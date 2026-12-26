import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from copy import deepcopy
from unittest.mock import patch

import m02
import m03
import m04
from controller import read_json

source = CASE.parent / "case-04-m04-schematic"
plan, ev, drawing = [
    read_json(source / f) for f in ("plan.json", "evidence.json", "drawing.json")
]
context = plan["example_context"]
now = m02.timestamp(plan["example_time"])
assert m04.evaluate(context, plan, ev, drawing, now)["review_ready"]
for attr in ("decoupling_nf", "capacitors"):
    d = deepcopy(drawing)
    pin = d["pages"][0]["components"][0]["pins"]["1"]
    pin[attr] *= 2
    d["fixture_erc"]["fingerprint"] = m04.fingerprint(d)
    r = m04.evaluate(context, plan, ev, d, now)
    assert not r["review_ready"] and any("去耦器件" in x for x in r["issues"])
rec = ev["records"]["DEMO-ITEM"]
rec["sources"]["用户PDF"]["total_pages"] = 10
for ranges, ok in [
    ([[1, 4], [5, 10]], True),
    ([[1, 4], [6, 10]], False),
    ([[1, 11]], False),
    ([[1, 9]], False),
]:
    rec["read_ranges"] = ranges
    assert m03.assess(context, plan, ev, now)["review_ready"] is ok
assert (
    m02.procurement(
        {"stock": 15, "moq": 5, "order_multiple": 8, "attrition_qty": 1}, 10
    )["shortage"]
    == 1
)
plan["data_kind"] = "project"
for p in plan["parts"]:
    p["mount"] = "贴片"
with patch("task_mode.active", return_value=False):
    context["selection"] = {
        "automatic_confirmation": True,
        "confirmed_id": m02.proposal_id(context, plan),
    }
    assert m02.review(context, plan, now)["review_ready"]
    plan["parts"][0]["supply"]["stock"] = 0
    r = m02.review(context, plan, now)
    assert not r["review_ready"] and r["questions"] and not r.get("automatic_actions")
print(
    json.dumps(
        {
            "passed": True,
            "manual_ranges": 4,
            "decoupling": 2,
            "order_shortage": 1,
            "resumed_questions": True,
        }
    )
)
