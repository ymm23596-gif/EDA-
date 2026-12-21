import json
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from controller import read_json
from engineering import review

job = read_json(CASE / "input.json")
code = "S24"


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
assert 1200 < v["last_us"] < 1250
x["window_us"] = [0, 1000]
reject(dict(x, to_v=2))
bad = inspect(x)
assert not bad["ok"] and bad["issues"], bad
y = dict(original, from_v=3.3, to_v=0, threshold_v=[1.1, 1.7])
assert abs(inspect(y)["values"]["last_us"] - v["last_us"]) < 1e-8
assert inspect(dict(y, window_us=[900, 950]))["values"]["allowed_r_ohm"] is None
assert inspect(dict(original, threshold_v=[1e-18, 1e-17]))["values"]["first_us"] > 0

print(
    json.dumps(
        {"fixture": valid, "blocked": bad["issues"], "invalid_input_rejected": True},
        ensure_ascii=False,
        allow_nan=False,
    )
)
