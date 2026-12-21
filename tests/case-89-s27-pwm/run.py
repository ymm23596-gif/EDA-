import json
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from controller import read_json
from engineering import review

job = read_json(CASE / "input.json")
code = "S27"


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
assert v["actual_hz"] == 20000 and v["actual_duty_pct"] == 25
x["period_ticks"] = 400
assert len(inspect(x)["issues"]) == 3
bad = inspect(x)
assert not bad["ok"] and bad["issues"], bad
y = dict(original, clock_ppm=10000, search={"divisors": [1, 2, 4], "max_ticks": 65536})
result = inspect(y)
assert result["ok"] and result["values"]["range_hz"] == [19800, 20200]
assert result["values"]["candidates"][0] == {
    "divisor": 1,
    "period_ticks": 2400,
    "high_ticks_range": [576, 624],
}
y["clock_ppm"] = 10001
assert not inspect(y)["ok"] and inspect(y)["values"]["candidates"] == []

print(
    json.dumps(
        {"fixture": valid, "blocked": bad["issues"], "invalid_input_rejected": True},
        ensure_ascii=False,
        allow_nan=False,
    )
)
