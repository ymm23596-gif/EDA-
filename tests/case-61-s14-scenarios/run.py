import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import math
from copy import deepcopy
import s14
import postflight
import s14_report
from m02 import read_json

state = read_json(s14.CASE / "upstream.json")
plan = read_json(s14.CASE / "scenarios.json")
prior = deepcopy((state, plan))
data = s14.evaluate(state, plan)
assert data["cases"] == 26 and len(data["scenarios"]) == 7 and not data["issues"]
assert (
    len(data["fault_observations"]) == 4 and data["scenarios"][-1]["status"] == "浮空"
)
assert math.isclose(data["scenarios"][2]["margin_mv"]["SENSE"], 0.175)
assert data["scenarios"][2]["critical_voltage"]["SENSE"]["corner"] == {
    "R1": -1,
    "R2": 1,
}
assert data["scenarios"][4]["nominal_v"]["SENSE"] == 0
assert math.isclose(data["scenarios"][5]["nominal_v"]["SENSE"], 3.3)
assert (state, plan) == prior
for extra in [
    {"open": ["R1"], "kind": "normal"},
    {"open": ["R8"]},
    {"ohm": {"R1": 0}},
    {"fixed_v": {"JUNK": 1}},
    {"name": "标称"},
    {"unknown": 1},
    {"open": ["R1"], "ohm": {"R1": 10}},
]:
    invalid = dict(plan, scenarios=[{"name": "测试", "kind": "fault", **extra}])
    assert postflight.simulate(state, invalid)["status"] == "未完成"
with patch.object(s14.m15_spice, "discover", return_value=None):
    assert s14.evaluate(state, dict(plan, cross_check=True))["status"] == "覆盖不足"
with (
    patch.object(s14.m15_spice, "discover", return_value=("mock", "mock")),
    patch.object(s14, "cross_check", return_value={"mismatches": ["VIN"]}),
):
    assert len(s14.evaluate(state, dict(plan, cross_check=True))["incomplete"]) == 6
with (
    TemporaryDirectory(dir=ROOT) as folder,
    patch.object(postflight.task_mode, "ROOT", Path(folder)),
    patch.object(s14_report, "ROOT", Path(folder)),
):
    assert (Path(folder) / s14_report.export(data)).is_file()
    escaped = deepcopy(data)
    escaped["scenarios"][1]["name"] = "<script>alert(1)</script>"
    html = s14_report.render(escaped)
    assert "<script>" not in html and "&lt;script&gt;" in html and "0.175 mV" in html
    state["schematic"].update(data_kind="project", review_ready=True)
    plan["data_kind"] = "project"
    opts = {"scope": "schematic", "power": plan}
    out = postflight.run(state, {"verify": False, "simulate": True}, **opts)
    assert (
        not out["questions"] and "eco" not in out and out["verdict"] == "故障影响待复核"
    )
    plan["limits_v"]["SENSE"] = [1.55, 1.74]
    out = postflight.run(state, {"verify": False, "simulate": True}, **opts)
    assert out["questions"][0]["key"] == "repair"
    assert (
        len(out["simulate"]["issues"]) == 1
        and "供电上限" in out["simulate"]["issues"][0]
    )
    postflight.task_mode.switch("on")
    automatic = postflight.run(state, {"verify": False}, **opts)
    assert automatic["eco"]["issues"] == out["simulate"]["issues"]
print(
    json.dumps(
        {
            "场景": len(data["scenarios"]),
            "解析计算": data["cases"],
            "正常工况超限": len(data["issues"]),
            "故障演练异常": len(data["fault_observations"]),
            "最小电压余量mV": round(data["scenarios"][2]["margin_mv"]["SENSE"], 5),
            "双开路": "浮空",
            "手动与自动改图分流": "通过",
        },
        ensure_ascii=False,
    )
)
