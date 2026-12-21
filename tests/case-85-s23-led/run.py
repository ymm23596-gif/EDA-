import json
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from controller import read_json
from engineering import review

job = read_json(CASE / "input.json")
code = "S23"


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
assert 3 < v["current_ma"][0] < 3.1
x["resistor_ohm"] = 33
assert len(inspect(x)["issues"]) == 2
bad = inspect(x)
assert not bad["ok"] and bad["issues"], bad
y = dict(original, driver_v=[0.1, 0.3])
assert inspect(y)["ok"] and inspect(y)["values"]["nominal_window_ohm"][1] < 350
assert not inspect(dict(y, from_ldo=True))["ok"]
y["allowed_ma"] = [4.9, 5]
assert inspect(y)["values"]["nominal_window_ohm"] is None

print(
    json.dumps(
        {"fixture": valid, "blocked": bad["issues"], "invalid_input_rejected": True},
        ensure_ascii=False,
        allow_nan=False,
    )
)
