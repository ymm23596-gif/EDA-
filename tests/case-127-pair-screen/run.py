import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from pair_screen import audit_pairs, lane_spans


def pair(net, sign):
    return (
        "NET",
        json.dumps(["NET", net]),
        {"differentialName": "bus", "isPositiveNet": sign},
    )


rows = [pair("A", False), pair("B", True)]
board = {
    "pins": {ref: {"1": "A", "2": "B"} for ref in ["X", "Y"]},
    "routes": {n: {"lines": [[1, 0, 0, d, 0, 4]]} for n, d in [("A", 10), ("B", 16)]},
}


def run(values, limit):
    return audit_pairs(rows, board, values, {"bus": limit})[0]


r = run({"A": 10, "B": 16}, 5)
assert (
    r["over"]
    and r["delta_mil"] == 6
    and not r["release"]
    and r["positive"]["net"] == "B"
)
assert run({"A": 10, "B": 16}, 6)["over"] is False
for q in (None, 0, 7):
    assert run({"A": 10, "B": q}, 5)["over"] is None
board["pins"]["Z"] = {"1": "A"}
assert run({"A": 10, "B": 16}, 5)["delta_mil"] is None
assert (
    lane_spans({"a": 10, "b": 20}, [("set", ["a"], ["b", "c"], 5)])[0]["over"] is None
)
assert lane_spans({"a": 10, "b": 20}, [("set", ["a"], ["b"], 5)])[0]["over"] is True
for invalid in [rows[:1], rows + [pair("C", False)]]:
    try:
        audit_pairs(invalid, board, {}, {})
    except ValueError:
        continue
    raise AssertionError("不完整配对")
print(json.dumps({"passed": True, "over_mil": 1, "blocked": 6}))
