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
values = valid["results"]["S18"]["values"]
changed = deepcopy(job)
x = changed["checks"]["S18"]
assert 2.4 < values["min_corner"]["output_v"] < 2.5
x["load_ohm"] = [10000, 10100]
blocked = review(changed)
assert not blocked["results"]["S18"]["ok"], blocked
assert blocked["input_sha256"] != valid["input_sha256"]


def reject(job):
    try:
        review(job)
    except ValueError:
        return
    raise AssertionError("异常输入未被拦截")


invalid = deepcopy(job)
invalid["checks"]["S18"]["unknown"] = True
reject(invalid)
x["top_ohm"] = [0, 100]
reject(changed)
print(
    json.dumps(
        {
            "fixture": valid,
            "blocked": blocked["results"]["S18"]["issues"],
            "invalid_input_rejected": True,
        },
        ensure_ascii=False,
        allow_nan=False,
    )
)
