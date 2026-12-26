import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from copy import deepcopy
import postflight as pf
import task_mode as mode

plan = {
    "analysis": "dc",
    "data_kind": "project",
    "fingerprint": "sample",
    "fixed_v": {"IN": 5, "GND": 0},
    "resistors": {r: {"ohm": 1000, "tol": 0.01, "max_mw": 10} for r in ("R1", "R2")},
    "limits_v": {"OUT": [2.4, 2.6]},
}
sch = {
    "fingerprint": "sample",
    "data_kind": "project",
    "review_ready": True,
    "erc": {"origin": "SCH_Drc.check", "errors": 0, "warnings": 0, "violations": []},
    "handoff": {
        "pin_nets": {"R1": {"1": "IN", "2": "OUT"}, "R2": {"1": "OUT", "2": "GND"}},
        "networks": {"IN": {}, "OUT": {}, "GND": {}},
        "component_codes": {"R1": "C1", "R2": "C1"},
        "packages": {"R1": "0603", "R2": "0603"},
        "next_module": "M05",
        "process": {"a": 1},
        "rigor_level": "L2",
        "proposal_id": "p",
        "schematic_uuid": "s",
        "page_info": [],
    },
    "req_coverage": {"REQ1": ["R1"]},
}
state = {
    "schematic": sch,
    "requirements_baseline": ["REQ1"],
    "selection": {
        "confirmed_id": "p",
        "parts": [{"code": "C1", "quantity": 2, "package": "0603"}],
    },
    "rigor_level": "L2",
}
with TemporaryDirectory(dir=ROOT) as folder, patch.object(mode, "ROOT", Path(folder)):
    assert not pf.run(state, {})["questions"]

    def run(answers, **kwargs):
        return pf.run(state, answers, scope="schematic", **kwargs)

    assert len(run({})["questions"]) == 2
    answers = {"verify": "yes", "simulate": "yes"}
    with patch("postflight.m15.discover", side_effect=AssertionError):
        assert run({"verify": "no", "simulate": "no"})["simulate"]["status"] == "已跳过"
    assert run(answers)["simulate"]["status"] == "未仿真"
    good = run(answers, power=plan)
    assert good["verify"]["status"] == "待复核"
    assert (
        good["simulate"]["nominal_v"]["OUT"] == 2.5 and good["simulate"]["cases"] == 5
    )
    with patch("m04_eda.native_check", return_value=[]):
        assert (
            run(answers, power=plan, schematic_session="mock")["verify"]["status"]
            == "所列项目通过"
        )
        conflict = deepcopy(state)
        conflict["selection"]["parts"][0]["package"] = "0805"
        assert (
            pf.verify(conflict, "schematic", schematic_session="mock")["status"]
            == "待复核"
        )
    bad = deepcopy(plan)
    bad["resistors"]["R2"]["max_mw"] = 1
    fail = run(answers, power=bad)
    assert fail["questions"][0]["key"] == "repair" and "eco" not in fail
    assert not run({"repair": "no"}, prior=fail).get("eco")
    assert run({"repair": "yes"}, prior=fail)["eco"]["issues"]
    disconnected = deepcopy(plan)
    disconnected["fixed_v"] = {"OTHER": 0}
    assert run(answers, power=disconnected)["simulate"]["status"] == "未完成"
    stale = deepcopy(state)
    stale["schematic"]["fingerprint"] = "new"
    assert len(pf.run(stale, {}, scope="schematic", prior=fail)["questions"]) == 2
    from m09_scope import keys
    state.update(
        {
            "finishing": {
                "review_ready": True,
                "finish_digest": "abc",
                "data_kind": "project",
                "handoff": {"M09": {"pcb_uuid": "u"}},
            },
            "drc_review": {
                "finish_digest": "abc",
                "pcb_uuid": "u",
                "data_kind": "project",
                "review_ready": True,
                "confirmation": "DRC 0错误确认",
                "drc_count": 0,
                "rounds": [[]],
                "erc": {"violations": [], "warnings": []},
                "checks": {k: {"status": "pass", "evidence":"模拟记录 "+k} for k in keys("L2")},
                "handoff": {"M12": {"finish_digest": "abc"}},
            },
        }
    )
    assert not run({})["questions"]
    initial = deepcopy(state)
    board = pf.run(state, answers, power=bad)
    assert "PCB" in board["questions"][0]["subject"]
    mode.switch("on")
    automatic = pf.run(state, {}, power=bad)
    assert (
        not automatic["questions"]
        and "M05" in str(automatic["eco"])
        and state == initial
    )
    mode.switch("off")
    assert pf.run(state, {}, power=bad)["questions"]
    with (
        patch.object(pf, "ROOT", Path(folder)),
        patch.object(pf, "read_json", return_value=state),
    ):
        saved = pf.process(state, answers, power=plan)
        assert (Path(folder) / saved["report"]).is_file()
case = pf.m15.CASE
s, p = [
    json.loads((case / f).read_text("utf8")) for f in ["upstream.json", "power.json"]
]
with patch.object(pf.m15, "discover", return_value=None):
    estimate = pf.simulate(s, p)
    assert not estimate["spice_runs"] and "估算" in estimate["evidence"]
print(
    json.dumps(
        {
            "设计完成前不询问": True,
            "未提供会话": "待复核",
            "合成分压输出V": good["simulate"]["nominal_v"]["OUT"],
            "角点含标称": 5,
            "改图选择": "是、否及全自动分流通过",
            "原件未改": state == initial,
            "无SPICE": "解析估算",
        },
        ensure_ascii=False,
    )
)
