import json
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from controller import read_json
from engineering import review

job = read_json(CASE / "input.json")
code = "S28"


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
assert v["min_margin_mm"] == 0.04
x["pins"][0].update(pin_max_mm=0.95, offset_mm=0.15)
assert len(inspect(x)["issues"]) == 2
bad = inspect(x)
assert not bad["ok"] and bad["issues"], bad
y = deepcopy(original)
pin = y["pins"][0]
pin.update(pin_max_mm=[0.48, 0.64], pin_offset_mm=0.025)
assert (
    inspect(y)["ok"]
    and inspect(y)["values"]["pins"]["J1.1"]["required_finished_mm"] == 1
)
pin["pin_offset_mm"] = 0.026
assert not inspect(y)["ok"]
pin["pin_max_mm"] = [0.2]
reject(y)

print(
    json.dumps(
        {"fixture": valid, "blocked": bad["issues"], "invalid_input_rejected": True},
        ensure_ascii=False,
        allow_nan=False,
    )
)
