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
values = valid["results"]["M20"]["values"]
changed = deepcopy(job)
x = changed["checks"]["M20"]
assert values["mapping"] == {"A_TX": "PA2", "B_CLK": "PA1", "DEBUG": "PA3"}
x["reserved"].append("PA2")
blocked = review(changed)
assert not blocked["results"]["M20"]["ok"], blocked
assert blocked["input_sha256"] != valid["input_sha256"]


def reject(job):
    try:
        review(job)
    except ValueError:
        return
    raise AssertionError("异常输入未被拦截")


invalid = deepcopy(job)
invalid["checks"]["M20"]["unknown"] = True
reject(invalid)
x["reserved"] = ["PA3"]
assert not review(changed)["ok"]


def updated():
    return deepcopy(job)


def inspect(data):
    return review(data)["results"]["M20"]


j = updated()
c = j["checks"]["M20"]
c["profiles"] = {"a": {"A_TX": "PA1"}, "b": {"A_TX": "PA2"}}
assert inspect(j)["values"]["selected_profile"] == "b"
c["locked"]["A_TX"] = "PA1"
assert not inspect(j)["ok"] and not inspect(j)["values"]["mapping"]
c["profiles"]["a"]["B_CLK"] = "PA1"
reject(j)

print(
    json.dumps(
        {
            "fixture": valid,
            "blocked": blocked["results"]["M20"]["issues"],
            "invalid_input_rejected": True,
        },
        ensure_ascii=False,
        allow_nan=False,
    )
)
