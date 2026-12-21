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
values = valid["results"]["M22"]["values"]
changed = deepcopy(job)
x = changed["checks"]["M22"]
assert round(values["chains"]["盖板余量"]["min_mm"], 2) == 0.95
x["chains"][0]["terms"][3]["nominal_mm"] = -5.6
blocked = review(changed)
assert not blocked["results"]["M22"]["ok"], blocked
assert blocked["input_sha256"] != valid["input_sha256"]


def reject(job):
    try:
        review(job)
    except ValueError:
        return
    raise AssertionError("异常输入未被拦截")


invalid = deepcopy(job)
invalid["checks"]["M22"]["unknown"] = True
reject(invalid)


def updated():
    return deepcopy(job)


def inspect(data):
    return review(data)["results"]["M22"]


j = updated()
chain = j["checks"]["M22"]["chains"][0]
chain["terms"][0]["tolerance_mm"] = [0.1, 0.3]
assert inspect(j)["values"]["chains"]["盖板余量"]["shift_window_mm"] == [-0.55, 0.05]
chain["terms"][0]["tolerance_mm"] = [2, 1]
assert inspect(j)["values"]["chains"]["盖板余量"]["shift_window_mm"] is None

print(
    json.dumps(
        {
            "fixture": valid,
            "blocked": blocked["results"]["M22"]["issues"],
            "invalid_input_rejected": True,
        },
        ensure_ascii=False,
        allow_nan=False,
    )
)
