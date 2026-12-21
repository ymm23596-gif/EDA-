import json
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
import controller
from engineering import review

job = controller.read_json(CASE / "input.json")
valid = review(job)
assert valid["ok"], valid
values = valid["results"]["M26"]["values"]
changed = deepcopy(job)
x = changed["checks"]["M26"]
assert values["covered_pct"] == 100
del changed["checks"]["M21"]
blocked = review(changed)
assert not blocked["results"]["M26"]["ok"], blocked
assert blocked["input_sha256"] != valid["input_sha256"]


def reject(job):
    try:
        review(job)
    except ValueError:
        return
    raise AssertionError("异常输入未被拦截")


invalid = deepcopy(job)
invalid["checks"]["M26"]["unknown"] = True
reject(invalid)
assert blocked["results"]["M26"]["values"]["covered_pct"] == 50
changed["checks"]["M20"]["reserved"].append("PA2")
assert review(changed)["results"]["M26"]["values"]["covered_pct"] == 0
x["requirements"]["REQ-01"] = ["M26"]
reject(changed)


def updated():
    return deepcopy(job)


def inspect(data):
    return review(data)["results"]["M26"]


j = updated()
cfg = j["checks"]["M26"]
cfg["project_ids"] = ["REQ-01", "REQ-02", "REQ-03"]
v = inspect(j)["values"]
assert v["unmapped_ids"] == ["REQ-03"] and v["executed_pct"] < 67 and not v["complete"]
cfg["requirements"]["REQ-03"] = ["M21"]
assert inspect(j)["ok"]
from engineering import closeout

assert (
    closeout(
        j, {"schematic": {"req_coverage": cfg["project_ids"]}}, {"version": "demo-r1"}
    )["covered_pct"]
    == 100
)
try:
    closeout(j, {"schematic": {"req_coverage": ["REQ-01"]}}, {"version": "demo-r1"})
except ValueError as e:
    assert "M04" in str(e)
else:
    raise AssertionError("需求基线偏移未拦截")

print(
    json.dumps(
        {
            "fixture": valid,
            "blocked": blocked["results"]["M26"]["issues"],
            "invalid_input_rejected": True,
        },
        ensure_ascii=False,
        allow_nan=False,
    )
)
