import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from copy import deepcopy

from pad_hole_review import review_polygon_reads


def poly(x):
    return ["POLYGON", [x, 0, "L", x + 20, 0, x + 20, 20, x, 20, x, 0]]


def probe(key, layer, kind, x, raw, after=None):
    state = {"x": x, "y": 10, "layer": layer, "shape": kind, "hole": raw}
    doc = {**state, "plated": True}
    if raw:
        doc["hole"] = {"holeType": "ROUND", "width": raw[1], "height": raw[1]}
    return {
        "name": key,
        "created": state,
        "again": {**state, "hole": after},
        "document": doc,
        "expected": raw,
    }


component = [
    "J1",
    "f",
    "ea",
    10,
    10,
    1,
    0,
    [["1", "GND", 1, 10, 10, 0, poly(0), "eaa", ["ROUND", 12], True, 0, 0]],
]
entries = [
    probe("rect", 1, "RECT", 30, None),
    probe("through", 12, "ELLIPSE", 60, ["ROUND", 30], ["ROUND", 30]),
    probe("J1.eaa", 1, "POLYGON", 110, None, ["ROUND", 12]),
]
cmd = {
    "library_hole": None,
    "shape": poly(100),
    "layer": 1,
    "hole": None,
    "plated": True,
}
batch = {
    "commands": {"J1.eaa": cmd},
    "rolledBack": True,
    "restored": True,
    "rows": entries,
}
actual = review_polygon_reads([component], [batch])
assert (
    actual["same_readings"] == actual["pending"] == actual["reproduced"] == 1
    and actual["release"] is False
)
test = deepcopy(batch)
test["rows"][2]["again"]["hole"] = None
q = review_polygon_reads([component], [test])
assert q["reproduced"] == 0 and q["pending"] == 1
test["rows"][2]["again"]["hole"] = ["ROUND", 10]
q = review_polygon_reads([component], [test])
assert q["reproduced"] == 1 and q["same_readings"] == 0 and q["pending"] == 1
bad = 0
for m in [
    lambda x: x.update(rolledBack=False),
    lambda x: x.update(restored=False),
    lambda x: x["rows"][1]["document"].update(width=1, hole=None),
    lambda x: x["rows"][0]["again"].update(hole=["ROUND", 24]),
    lambda x: x["rows"][2]["document"].update(hole={"width": 24}),
    lambda x: x["rows"][2]["again"].update(x=-1),
    lambda x: x["commands"]["J1.eaa"].update(shape=poly(0)),
    lambda x: x["commands"]["J1.eaa"].update(library_hole={"width": 2}),
    lambda x: x["commands"]["J1.eaa"].update(plated=False),
    lambda x: x["rows"].append(deepcopy(entries[-1])),
    lambda x: x["rows"].pop(0),
    lambda x: x.update(problem="rollback"),
]:
    trial = deepcopy(batch)
    m(trial)
    try:
        review_polygon_reads([component], [trial])
    except ValueError:
        bad += 1
    else:
        raise AssertionError("未拦截错误对照")
assert bad == 12
print(
    json.dumps(
        {
            "passed": True,
            "rejected": bad,
            "pending": actual["pending"],
            "release": False,
        }
    )
)
