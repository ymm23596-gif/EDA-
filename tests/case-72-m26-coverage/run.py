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
values = valid["results"]["M26"]["values"]
changed = deepcopy(job)
x = changed["checks"]["M26"]
assert values["covered_pct"] == 100
del changed["checks"]["M21"]
blocked = review(changed)
assert not blocked["results"]["M26"]["ok"], blocked
assert blocked["input_sha256"] != valid["input_sha256"]


def reject(job):
    try:
        review(job)
    except ValueError:
        return
    raise AssertionError("异常输入未被拦截")


invalid = deepcopy(job)
invalid["checks"]["M26"]["unknown"] = True
reject(invalid)
assert blocked["results"]["M26"]["values"]["covered_pct"] == 50
changed["checks"]["M20"]["reserved"].append("PA2")
assert review(changed)["results"]["M26"]["values"]["covered_pct"] == 0
x["requirements"]["REQ-01"] = ["M26"]
reject(changed)
print(
    json.dumps(
        {
            "fixture": valid,
            "blocked": blocked["results"]["M26"]["issues"],
            "invalid_input_rejected": True,
        },
        ensure_ascii=False,
        allow_nan=False,
    )
)
