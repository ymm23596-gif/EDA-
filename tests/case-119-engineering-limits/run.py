import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from copy import deepcopy

from controller import EXTENSIONS, read_json
from eda_mcp import call
from engineering import review
from engineering_report import render
from project_limits import METRICS, metrics

assert METRICS.keys() == EXTENSIONS.keys()
total = 0
for code, n in EXTENSIONS.items():
    j = read_json(next(CASE.parent.glob(f"case-{n}-*/input.json")))
    row = review(j)["results"][code]
    assert row["ok"]
    for name, x in metrics(code, row["values"]).items():
        task = dict(j, limits={code: {name: {"min": x if x is not None else 0}}})
        out = review(task)
        assert out == call("eda_engineering", task)
        assert out["ok"] is (x is not None)
        if x is not None:
            task["limits"][code][name] = {"max": x - 1}
            assert not review(task)["ok"]
        total += 1
sample = read_json(CASE / "input.json")
copy = deepcopy(sample)
r = review(copy)
assert sample == copy and r == call("eda_engineering", sample)
assert not r["ok"] and not r["results"]["M26"]["ok"] and "项目限值" in render(r)
task = deepcopy(sample)
task["limits"]["S22"]["thermal_margin_c"]["min"] = 0
assert not review(task)["ok"] and review(task)["comparison"]["omissions"]
task["limits"]["S22"]["thermal_margin_c"]["min"] = task["baseline"]["limits"]["S22"][
    "thermal_margin_c"
]["min"]
assert review(task)["ok"]
for rule in ({"max": True}, {"min": 3, "max": 1}, {"expected": 1}, {}):
    task["limits"]["S22"]["thermal_margin_c"] = rule
    try:
        review(task)
    except ValueError:
        continue
    raise AssertionError
print(
    json.dumps(
        {
            "passed": True,
            "checks": len(EXTENSIONS),
            "metrics": total,
            "linked_coverage": True,
            "relaxed_blocked": True,
        }
    )
)
