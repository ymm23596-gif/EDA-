import json
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from controller import read_json
from engineering import review

job = read_json(CASE / "input.json")
code = "S21"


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
assert v["branches"]["CTRL"]["load_v"] == 4.87 and v["total_loss_mw"] == 95
x["shared_mohm"] = 500
assert len(inspect(x)["issues"]) == 2
bad = inspect(x)
assert not bad["ok"] and bad["issues"], bad
y = dict(original, current_limit_ma=799, supply_max_v=5.1)
assert not inspect(y)["ok"]
assert v["total_ma"] == 800 and v["branches"]["CTRL"]["loop_limit_mohm"] == 520
reject(dict(y, supply_max_v=4.7))

print(
    json.dumps(
        {"fixture": valid, "blocked": bad["issues"], "invalid_input_rejected": True},
        ensure_ascii=False,
        allow_nan=False,
    )
)
