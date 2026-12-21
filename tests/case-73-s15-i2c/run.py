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
values = valid["results"]["S15"]["values"]
changed = deepcopy(job)
x = changed["checks"]["S15"]
assert round(values["rise_ns"], 2) == 201.11
x["pullups"].pop()
blocked = review(changed)
assert not blocked["results"]["S15"]["ok"], blocked
assert blocked["input_sha256"] != valid["input_sha256"]


def reject(job):
    try:
        review(job)
    except ValueError:
        return
    raise AssertionError("异常输入未被拦截")


invalid = deepcopy(job)
invalid["checks"]["S15"]["unknown"] = True
reject(invalid)
x["pullups"] = [[470, 1]]
assert "灌电流超限" in review(changed)["results"]["S15"]["issues"]


def updated():
    return deepcopy(job)


def inspect(data):
    return review(data)["results"]["S15"]


j = updated()
c = j["checks"]["S15"]
c["pullups"].pop()
c["parallel_options"] = [[4700, 1], [470, 1]]
result = inspect(j)
assert not result["ok"]
assert [v["feasible"] for v in result["values"]["parallel_options"]] == [True, False]
assert result["values"]["max_bus_pf"] < 100

print(
    json.dumps(
        {
            "fixture": valid,
            "blocked": blocked["results"]["S15"]["issues"],
            "invalid_input_rejected": True,
        },
        ensure_ascii=False,
        allow_nan=False,
    )
)
