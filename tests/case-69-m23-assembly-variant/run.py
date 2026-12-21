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
values = valid["results"]["M23"]["values"]
changed = deepcopy(job)
x = changed["checks"]["M23"]
assert values["smt"] == ["R1", "U1"]
x["bom"]["U1"] = "MCU-B"
x["placements"] = ["R2", "R1", "R1"]
assert len(review(changed)["results"]["M23"]["issues"]) == 4
blocked = review(changed)
assert not blocked["results"]["M23"]["ok"], blocked
assert blocked["input_sha256"] != valid["input_sha256"]


def reject(job):
    try:
        review(job)
    except ValueError:
        return
    raise AssertionError("异常输入未被拦截")


invalid = deepcopy(job)
invalid["checks"]["M23"]["unknown"] = True
reject(invalid)
x["dnp"].append("J1")
reject(changed)


def updated():
    return deepcopy(job)


def inspect(data):
    return review(data)["results"]["M23"]


j = updated()
c = j["checks"]["M23"]
c["groups"] = [{"name": "addr", "refs": ["R1", "R2"], "min": 1, "max": 1}]
assert inspect(j)["ok"]
c["dnp"] = []
c["placements"].append("R2")
c["bom"]["R2"] = c["master"]["R2"]
assert inspect(j)["issues"] == ["addr 实装数量不符"]
c["groups"][0]["refs"].append("R99")
reject(j)

print(
    json.dumps(
        {
            "fixture": valid,
            "blocked": blocked["results"]["M23"]["issues"],
            "invalid_input_rejected": True,
        },
        ensure_ascii=False,
        allow_nan=False,
    )
)
