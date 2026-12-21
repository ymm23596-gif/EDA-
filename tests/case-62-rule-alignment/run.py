import json
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import m02, m05, m11, m12, m14_author, s1


assert m05.protocol_ohms("Type-C") is None
assert m05.protocol_ohms("USB 2.0") == 90


def impedance(pair=False):
    layers = [
        {"role": "GND", "continuous": True},
        {"role": "SIG", "reference": 1, "dk": 4.2, "copper_mm": 0.035},
        {"role": "GND", "continuous": True},
    ]
    spec = {
        "layer": 2,
        "model": "stripline",
        "height_ref": "demo",
        "height_mm": 0.45,
        "width_mm": 0.16,
        "target_ohm": 50,
        "tolerance_pct": 10,
        "mask_ohm": 0,
        "constant_width": True,
    }
    nets = {"P": {"controlled": True}}
    if pair:
        spec.update(
            model="differential",
            target_ohm=100,
            calculated_ohm=100,
            spacing_mm=0.2,
            calculator_ref="demo",
        )
        nets = {
            k: {"protocol": "HDMI", "kind": "differential", "pair": v}
            for k, v in [("P", "N"), ("N", "P")]
        }
    pcb = {
        "stack": {
            "dk_batch_ref": "demo",
            "layers": layers,
            "gaps_mm": [0.2075, 0.2075],
        },
        "rules": {
            "trace_mm": 0.1,
            "space_mm": 0.1,
            "impedance": {k: spec for k in nets},
        },
    }

    def check():
        issues = []
        results = m05.impedance(pcb, {"networks": nets}, False, issues)
        return issues, results

    issues, result = check()
    assert not issues, issues
    if pair:
        spec.update(target_ohm=90, calculated_ohm=90)
        assert len(check()[0]) == 2
    else:
        assert result["P"]["ohm"] == 48.5278
        spec["height_mm"] = 0.2075
        assert check()[0]
        pcb["stack"]["gaps_mm"] = [0.1, 0.315]
        assert not check()[1]


impedance()
impedance(True)
assert m05.protocol_ohms("USB") == 90 and m05.protocol_ohms("hdmi") == 100
safety = m02.read_json(ROOT / "tests/case-18-s1-safety/safety.json")
assert s1.assess(safety, 6)["design_ready"]
safety["barrier"]["width_mm"] = 6.2
assert not s1.assess(safety, 6)["design_ready"]
base = ROOT / "tests/case-14-m14-authoring"
board, _ = m14_author.declaration(base / "build-Demo14-authoring.py")
state = m02.read_json(base / "upstream.json")
ref = "U1"
code = board["components"][ref]["code"]
board["components"][ref]["code"] = "USB_TYPE_A"
for table in [
    state["manual_review"]["library_checks"],
    state["manual_review"]["handoff"]["M04"],
]:
    table["USB_TYPE_A"] = table.pop(code)
assert (
    m14_author.generate(board, state)["pin_nets"]
    == state["schematic"]["handoff"]["pin_nets"]
)
state["schematic"]["handoff"]["component_codes"] = {ref: "different"}
try:
    m14_author.generate(board, state)
    raise AssertionError
except ValueError as e:
    assert "料号" in str(e)
plan = m02.read_json(ROOT / "tests/case-02-m02-selection/plan.json")
plan["parts"][0]["lifecycle"] = "nrnd"
review = m02.review(plan["example_context"], plan, m02.timestamp(plan["example_time"]))
lines = m11.inventory_lines({"selection": review})
assert (
    "NRND" in str(lines)
    and "不推荐新设计" in str(review["notes"])
    and "unit_cny" not in str(lines)
)


def git(*args):
    if args[0] == "branch":
        return "main"
    if args[0] == "rev-parse":
        return "aaaa111"
    if args[0] == "ls-remote":
        return "aaaa111 refs/heads/main"
    return ""


with (
    patch.object(m12, "git", side_effect=git),
    patch.object(m12, "check_origin"),
    patch.object(m12, "save_state") as save,
    patch("repo_guard.before_commit") as guard,
):
    m12.finalize(
        {
            "repo_url": "mock",
            "project_baseline_commit": "de10000",
            "closeout": {"report": "a", "evaluation": "b"},
        }
    )
    guard.assert_called_once_with(m12.ROOT, [".eda-master/state.json"])
    out = save.call_args.args[1]
    assert (
        out["project_baseline_commit"] == "de10000"
        and out["closeout"]["baseline_commit"] == "aaaa111"
    )
print(
    json.dumps(
        {
            "HDMI": "拒绝 90 Ω",
            "居中带状线": 48.5278,
            "隔离带": "拒绝低于项目要求",
            "M14": "示例不限制同名料号",
            "收尾": "保留交付基线",
            "库存": "NRND 预警",
        },
        ensure_ascii=False,
    )
)
