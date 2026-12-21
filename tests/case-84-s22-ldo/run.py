import json
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from controller import read_json
from engineering import review

job = read_json(CASE / "input.json")
code = "S22"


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
assert v["loss_mw"] == 405.2 and v["dropout_margin_v"] == 1
x["vin_v"] = [3.5, 10]
assert len(inspect(x)["issues"]) == 2
bad = inspect(x)
assert not bad["ok"] and bad["issues"], bad
w = read_json(next(CASE.parent.glob("case-83-*/input.json")))["checks"]["S21"]
w["supply_max_v"] = 5.2
j = {
    "revision": "test",
    "checks": {"S21": w, "S22": dict(original, feed_branch="CTRL")},
}
assert review(j)["ok"] and v["thermal_limit_ma"] > 200
w["branches"][0]["loop_mohm"] = 400
assert review(j)["results"]["S21"]["ok"] and not review(j)["results"]["S22"]["ok"]

print(
    json.dumps(
        {"fixture": valid, "blocked": bad["issues"], "invalid_input_rejected": True},
        ensure_ascii=False,
        allow_nan=False,
    )
)
