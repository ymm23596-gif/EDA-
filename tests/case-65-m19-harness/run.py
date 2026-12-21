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
values = valid["results"]["M19"]["values"]
changed = deepcopy(job)
x = changed["checks"]["M19"]
assert len(values["connections"]) == 2
x["left"]["A1"]["volts"] = [0, 5]
blocked = review(changed)
assert not blocked["results"]["M19"]["ok"], blocked
assert blocked["input_sha256"] != valid["input_sha256"]


def reject(job):
    try:
        review(job)
    except ValueError:
        return
    raise AssertionError("异常输入未被拦截")


invalid = deepcopy(job)
invalid["checks"]["M19"]["unknown"] = True
reject(invalid)
x["wires"][1][1] = "B2"
assert len(review(changed)["results"]["M19"]["issues"]) >= 4


def updated():
    return deepcopy(job)


def inspect(data):
    return review(data)["results"]["M19"]


j = updated()
cfg = j["checks"]["M19"]
cfg["left"]["A1"]["logic_v"] = [0.4, 2.4]
assert not inspect(j)["ok"]
cfg["right"]["B2"]["logic_v"] = [0.8, 2]
assert inspect(j)["values"]["logic_margins"][0]["high_v"] == 0.4
cfg["right"]["B2"]["logic_v"] = [0.8, 2.5]
assert not inspect(j)["ok"]

print(
    json.dumps(
        {
            "fixture": valid,
            "blocked": blocked["results"]["M19"]["issues"],
            "invalid_input_rejected": True,
        },
        ensure_ascii=False,
        allow_nan=False,
    )
)
