import json
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from controller import read_json
from engineering import review

job = read_json(CASE / "input.json")
code = "S26"


def inspect(x):
    return review({"revision": job["revision"], "checks": {code: x}})["results"][code]


def reject(x):
    try:
        inspect(x)
    except ValueError:
        return
    raise AssertionError("异常输入未拦截")


valid = review(job)
assert valid["ok"], valid
v = valid["results"][code]["values"]
original = job["checks"][code]
reject(dict(original, unknown=True))
x = deepcopy(original)
assert v["equivalent_ohm"] == 60
x["nodes"][1]["ohm"] = 120
assert inspect(x)["values"]["equivalent_ohm"] == 40
bad = inspect(x)
assert not bad["ok"] and bad["issues"], bad
y = deepcopy(original)
for i in [0, 2]:
    y["nodes"][i]["tolerance_pct"] = 5
y["load_ohm"] = [57, 63]
assert inspect(y)["ok"] and inspect(y)["values"]["load_range_ohm"] == [57, 63]
y["load_ohm"] = [59, 61]
assert not inspect(y)["ok"]

print(
    json.dumps(
        {"fixture": valid, "blocked": bad["issues"], "invalid_input_rejected": True},
        ensure_ascii=False,
        allow_nan=False,
    )
)
