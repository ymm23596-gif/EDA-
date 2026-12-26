import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from copy import deepcopy

from series_pair import series_pair


def track(y, x, X):
    return {"lines": [[1, x, y, X, y, 4]], "vias": [], "arcs": [], "planes": []}


board = {
    "pins": {
        "R1": {"1": "P", "2": "p"},
        "R2": {"1": "M", "2": "m"},
        "U": {"1": "P", "2": "M"},
        "J": {"1": "p", "2": "m"},
    },
    "routes": {
        "P": track(0, 0, 100),
        "M": track(15, 0, 115),
        "p": track(0, 120, 200),
        "m": track(15, 135, 200),
    },
}


def run(b):
    return series_pair(
        b,
        [("R1", "P", "p"), ("R2", "M", "m")],
        ground="GND",
        max_delta=5,
        max_length=175,
        return_limit=50,
    )


r = run(board)
assert (
    r["first_delta"] == 15
    and r["total_delta"] == 0
    and not r["over_delta"]
    and r["legs"][0]["over_length"]
)
assert r["min_edge_gap_mil"] == {1: 11} and not r["release"]
dev = deepcopy(board)
dev["routes"]["P"].update(
    lines=[[1, 0, 0, 40, 0, 4], [2, 40, 0, 100, 0, 4]], vias=[[40, 0, 14, 8, "NORMAL"]]
)
assert run(dev)["legs"][0]["vias"][0]["review"]
dev["routes"]["GND"] = {"vias": [[40, -25, 14, 8, "NORMAL"]]}
assert not run(dev)["legs"][0]["vias"][0]["review"]
bad = 0
for extra in (
    {"lines": [[1, 30, 0, 30, 25, 4]]},
    {"lines": [[1, 20, 0, 70, 0, 4]]},
    {"lines": [[1, 100, 0, 100, 35, 4], [1, 100, 0, 130, 0, 4]]},
    {"arcs": [1]},
    {"planes": [1]},
    {"vias": [[2, 0, 14, 8, "NORMAL"]]},
    {"lines": [[1, 110, 0, 130, 0, 4]]},
):
    b = deepcopy(board)
    for k, v in extra.items():
        b["routes"]["P"][k] += v
    try:
        run(b)
    except ValueError:
        bad += 1
    else:
        raise AssertionError("不应累计不可比较路径")
print(json.dumps({"passed": True, "blocked": bad, "release": False}))
