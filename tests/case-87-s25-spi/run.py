import json
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from controller import read_json
from engineering import review

job = read_json(CASE / "input.json")
code = "S25"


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
assert v["min_margin_ns"] == 17
x["clock_mhz"] = 20
assert "建立" in inspect(x)["issues"][0]
bad = inspect(x)
assert not bad["ok"] and bad["issues"], bad
y = deepcopy(original)
y["paths"][0].update(jitter_ns=17)
assert inspect(y)["values"]["max_clock_mhz"] == 10 and inspect(y)["ok"]
y["paths"][0]["sample_pct"] = 100
assert inspect(y)["values"]["hold_not_fixed_by_clock"] == ["MISO"]
y["clock_mhz"] = 1
assert not inspect(y)["ok"]

print(
    json.dumps(
        {"fixture": valid, "blocked": bad["issues"], "invalid_input_rejected": True},
        ensure_ascii=False,
        allow_nan=False,
    )
)
