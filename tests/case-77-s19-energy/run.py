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
values = valid["results"]["S19"]["values"]
changed = deepcopy(job)
x = changed["checks"]["S19"]
assert round(values["average_input_mw"], 2) == 11.15
x["target_h"] = 300
blocked = review(changed)
assert not blocked["results"]["S19"]["ok"], blocked
assert blocked["input_sha256"] != valid["input_sha256"]


def reject(job):
    try:
        review(job)
    except ValueError:
        return
    raise AssertionError("异常输入未被拦截")


invalid = deepcopy(job)
invalid["checks"]["S19"]["unknown"] = True
reject(invalid)
x["states"][0]["duration_ms"] = 50
reject(changed)


def updated():
    return deepcopy(job)


def inspect(data):
    return review(data)["results"]["S19"]


j = updated()
c = j["checks"]["S19"]
c["input_limit_mw"] = 100
v = inspect(j)
assert not v["ok"] and v["values"]["peak_input_mw"] == 101
assert v["values"]["runtime_h"] > 200 and v["values"]["required_energy_wh"] < 3.5
c["states"][0]["duration_ms"] = 0.1
c["states"][1]["duration_ms"] = 0.2
c["period_ms"] = 0.3
c["input_limit_mw"] = 101
assert inspect(j)["values"]["peak_states"] == ["发送"]

print(
    json.dumps(
        {
            "fixture": valid,
            "blocked": blocked["results"]["S19"]["issues"],
            "invalid_input_rejected": True,
        },
        ensure_ascii=False,
        allow_nan=False,
    )
)
