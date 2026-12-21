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
values = valid["results"]["S20"]["values"]
changed = deepcopy(job)
x = changed["checks"]["S20"]
assert values["ranking"][0]["id"] == "A"
x["selected"] = "B"
blocked = review(changed)
assert not blocked["results"]["S20"]["ok"], blocked
assert blocked["input_sha256"] != valid["input_sha256"]


def reject(job):
    try:
        review(job)
    except ValueError:
        return
    raise AssertionError("异常输入未被拦截")


invalid = deepcopy(job)
invalid["checks"]["S20"]["unknown"] = True
reject(invalid)
x["selected"] = "unknown"
reject(changed)


def updated():
    return deepcopy(job)


def inspect(data):
    return review(data)["results"]["S20"]


j = updated()
c = j["checks"]["S20"]
c["candidates"][0]["tolerance_pct"] = [0, 10]
v = inspect(j)["values"]
assert v["feasible_ids"] == ["A"] and v["ranking"][0]["allowed_stray_pf"][0] > 1.5
c["allowable_error_pf"] = 0.01
assert not inspect(j)["values"]["feasible_ids"]
assert inspect(j)["values"]["ranking"][0]["allowed_stray_pf"] is None

print(
    json.dumps(
        {
            "fixture": valid,
            "blocked": blocked["results"]["S20"]["issues"],
            "invalid_input_rejected": True,
        },
        ensure_ascii=False,
        allow_nan=False,
    )
)
