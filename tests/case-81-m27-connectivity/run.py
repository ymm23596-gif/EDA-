import json
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from controller import read_json
from engineering import review

job = read_json(CASE / "input.json")
code = "M27"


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
assert v["changed_count"] == 0
x["after"]["R1.1"] = "OUT"
assert inspect(x)["values"]["merged"]["OUT"] == ["LED", "OUT"]
assert inspect(x)["values"]["split"]["LED"] == ["LED_EN", "OUT"]
y = deepcopy(original)
y["after"]["U1.2"] = "OUT"
assert not inspect(y)["ok"]
bad = inspect(x)
assert not bad["ok"] and bad["issues"], bad
z = deepcopy(original)
z["after"]["U2.9"] = z["after"].pop("U1.1")
z["pin_map"] = {"U1.1": "U2.9"}
assert inspect(z)["ok"]
z["protected"] = ["LED"]
assert inspect(z)["values"]["protected_changes"] == ["LED"]
z["pin_map"]["R1.1"] = "U2.9"
reject(z)
assert inspect(y)["values"]["nc_changes"] == ["U1.2"]

print(
    json.dumps(
        {"fixture": valid, "blocked": bad["issues"], "invalid_input_rejected": True},
        ensure_ascii=False,
        allow_nan=False,
    )
)
