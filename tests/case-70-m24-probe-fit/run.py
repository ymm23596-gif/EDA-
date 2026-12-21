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
values = valid["results"]["M24"]["values"]
changed = deepcopy(job)
x = changed["checks"]["M24"]
assert values["review_points"][0]["xy_mm"] == [10, 30]
x["anchors"][2]["fixture"][0] = 34
blocked = review(changed)
assert not blocked["results"]["M24"]["ok"], blocked
assert blocked["input_sha256"] != valid["input_sha256"]


def reject(job):
    try:
        review(job)
    except ValueError:
        return
    raise AssertionError("异常输入未被拦截")


invalid = deepcopy(job)
invalid["checks"]["M24"]["unknown"] = True
reject(invalid)
assert not blocked["results"]["M24"]["values"]["review_points"]
x["anchors"][2]["fixture"][0] = 35
x["mirror_x"] = True
assert not review(changed)["ok"]
x["mirror_x"] = False
x["min_pitch_mm"] = 11
assert not review(changed)["ok"]
x["finish_digest"] = "old"
reject(changed)
print(
    json.dumps(
        {
            "fixture": valid,
            "blocked": blocked["results"]["M24"]["issues"],
            "invalid_input_rejected": True,
        },
        ensure_ascii=False,
        allow_nan=False,
    )
)
