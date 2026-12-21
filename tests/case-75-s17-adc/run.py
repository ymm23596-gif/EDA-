import json
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
import controller
from engineering import review

job = controller.read_json(CASE / "input.json")
valid = review(job)
assert valid["ok"], valid
values = valid["results"]["S17"]["values"]
changed = deepcopy(job)
x = changed["checks"]["S17"]
assert values["min_integer_cycles"] == 11 and values["residual_lsb"] < 0.5
x["sample_cycles"] = 7.5
blocked = review(changed)
assert not blocked["results"]["S17"]["ok"], blocked
assert blocked["input_sha256"] != valid["input_sha256"]


def reject(job):
    try:
        review(job)
    except ValueError:
        return
    raise AssertionError("异常输入未被拦截")


invalid = deepcopy(job)
invalid["checks"]["S17"]["unknown"] = True
reject(invalid)
x["resolution_bits"] = True
reject(changed)


def updated():
    return deepcopy(job)


def inspect(data):
    return review(data)["results"]["S17"]


j = updated()
c = j["checks"]["S17"]
c["cycle_options"] = [1.5, 7.5, 13.5, 28.5]
v = inspect(j)["values"]
assert v["first_feasible_cycles"] == 13.5 and v["max_source_ohm"] > 9000
c["sample_cycles"] = 12
assert not inspect(j)["ok"]
c["cycle_options"] = [1.5]
c["sample_cycles"] = 1.5
c["switch_ohm"] = 20000
assert inspect(j)["values"]["max_source_ohm"] is None

print(
    json.dumps(
        {
            "fixture": valid,
            "blocked": blocked["results"]["S17"]["issues"],
            "invalid_input_rejected": True,
        },
        ensure_ascii=False,
        allow_nan=False,
    )
)
