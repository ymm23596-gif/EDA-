import json
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from controller import read_json
from engineering import review

job = read_json(CASE / "input.json")
code = "M28"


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
assert v["traceable_pct"] == 100
x["held"] = ["L4"]
assert inspect(x)["values"]["affected"] == {"A02": {"L4": ["U1"]}}
y = deepcopy(original)
y["boards"]["A02"]["R1"] = "L1"
assert inspect(y)["values"]["traceable_pct"] == 50
bad = inspect(x)
assert not bad["ok"] and bad["issues"], bad
assert v["by_lot"]["L2"] == ["A01", "A02"]
assert inspect(y)["values"]["incomplete"] == ["A02"]
for key, number, field in [("M23", 69, "variant"), ("M25", 71, "expected")]:
    other = read_json(next(CASE.parent.glob(f"case-{number}-*/input.json")))["checks"][
        key
    ]
    other[field] = "other" if key == "M23" else ["A01", "A02", "A03"]
    result = review({"revision": "demo", "checks": {code: original, key: other}})[
        "results"
    ][code]
    assert not result["ok"] and key in result["issues"][0]

print(
    json.dumps(
        {"fixture": valid, "blocked": bad["issues"], "invalid_input_rejected": True},
        ensure_ascii=False,
        allow_nan=False,
    )
)
