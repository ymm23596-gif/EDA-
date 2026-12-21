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
values = valid["results"]["S16"]["values"]
changed = deepcopy(job)
x = changed["checks"]["S16"]
assert values["divisor"] == 26
x["local_ppm"] = 30000
blocked = review(changed)
assert not blocked["results"]["S16"]["ok"], blocked
assert blocked["input_sha256"] != valid["input_sha256"]


def reject(job):
    try:
        review(job)
    except ValueError:
        return
    raise AssertionError("异常输入未被拦截")


invalid = deepcopy(job)
invalid["checks"]["S16"]["unknown"] = True
reject(invalid)
x["divisors"] = [10, 5]
reject(changed)


def updated():
    return deepcopy(job)


def inspect(data):
    return review(data)["results"]["S16"]


j = updated()
c = j["checks"]["S16"]
c.update(
    clock_hz=16160000,
    peer_baud=1000000,
    local_ppm=0,
    peer_ppm=0,
    divisors=[1, 10],
    limit_pct=1,
)
assert inspect(j)["ok"] and inspect(j)["values"]["feasible_divisors"] == [1, 1]
c["configured"] = 2
assert not inspect(j)["ok"]
c["limit_pct"] = 0.99999
assert inspect(j)["values"]["feasible_divisors"] is None

print(
    json.dumps(
        {
            "fixture": valid,
            "blocked": blocked["results"]["S16"]["issues"],
            "invalid_input_rejected": True,
        },
        ensure_ascii=False,
        allow_nan=False,
    )
)
