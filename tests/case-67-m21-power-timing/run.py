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
values = valid["results"]["M21"]["values"]
changed = deepcopy(job)
x = changed["checks"]["M21"]
assert values["timing"]["RESET"]["latest_ms"] == 6
x["rails"]["RESET"]["deadline_ms"] = 5
blocked = review(changed)
assert not blocked["results"]["M21"]["ok"], blocked
assert blocked["input_sha256"] != valid["input_sha256"]


def reject(job):
    try:
        review(job)
    except ValueError:
        return
    raise AssertionError("异常输入未被拦截")


invalid = deepcopy(job)
invalid["checks"]["M21"]["unknown"] = True
reject(invalid)
x["rails"]["3V3"]["after"] = ["IO"]
assert len(review(changed)["results"]["M21"]["values"]["blocked"]) == 3


def updated():
    return deepcopy(job)


def inspect(data):
    return review(data)["results"]["M21"]


assert values["timing"]["RESET"]["critical_path"] == ["3V3", "IO", "RESET"]
assert inspect(changed)["values"]["waiting"] == ["RESET"]
assert inspect(changed)["values"]["cycles"] == [["3V3", "IO"]]
j = updated()
rails = j["checks"]["M21"]["rails"]
rails["3V3"].update(delay_ms=[0.1, 0.1])
rails["IO"].update(delay_ms=[0.2, 0.2], deadline_ms=0.3)
assert inspect(j)["ok"] and inspect(j)["values"]["timing"]["IO"]["margin_ms"] == 0

print(
    json.dumps(
        {
            "fixture": valid,
            "blocked": blocked["results"]["M21"]["issues"],
            "invalid_input_rejected": True,
        },
        ensure_ascii=False,
        allow_nan=False,
    )
)
