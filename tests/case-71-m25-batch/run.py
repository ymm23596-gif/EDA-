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
values = valid["results"]["M25"]["values"]
changed = deepcopy(job)
x = changed["checks"]["M25"]
assert values["first_pass_pct"] == 100
x["records"][0]["values"]["VDD_V"] = 3.6
x["records"].append(
    {"serial": "A01", "attempt": 2, "values": {"VDD_V": 3.3, "idle_mA": 9}}
)
blocked = review(changed)
assert not blocked["results"]["M25"]["ok"], blocked
assert blocked["input_sha256"] != valid["input_sha256"]


def reject(job):
    try:
        review(job)
    except ValueError:
        return
    raise AssertionError("异常输入未被拦截")


invalid = deepcopy(job)
invalid["checks"]["M25"]["unknown"] = True
reject(invalid)
v = blocked["results"]["M25"]["values"]
assert v["first_pass_pct"] == 50 and v["final_pass_pct"] == 100
x["records"].append(x["records"][0])
reject(changed)


def updated():
    return deepcopy(job)


def inspect(data):
    return review(data)["results"]["M25"]


j = updated()
cfg = j["checks"]["M25"]
cfg["records"][0]["values"] = {}
cfg["records"].append(
    {"serial": "A01", "attempt": 2, "values": {"VDD_V": 6, "idle_mA": 1}}
)
v = inspect(j)["values"]
assert v["by_test"]["VDD_V"] == {"missing": 1, "out_of_range": 1, "affected_units": 1}
assert v["remaining"] == ["A01"] and blocked["results"]["M25"]["values"][
    "recovered"
] == ["A01"]
cfg["records"] = []
assert inspect(j)["values"]["tested_pct"] == 0 and not inspect(j)["ok"]

print(
    json.dumps(
        {
            "fixture": valid,
            "blocked": blocked["results"]["M25"]["issues"],
            "invalid_input_rejected": True,
        },
        ensure_ascii=False,
        allow_nan=False,
    )
)
