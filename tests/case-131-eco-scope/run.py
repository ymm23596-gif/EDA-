import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from copy import deepcopy

from eco_scope import boundaries, review

item = {"netName": "GND", "path": [[1, 2, 3, 4]], "layerId": 1, "keepIsland": False}
old = boundaries([("POUR", "abc", item)])
board = {
    k: {}
    for k in [
        "anchors",
        "models",
        "pad_counts",
        "stack",
        "holes",
        "outlines",
        "mask",
        "pins",
    ]
}
board.update(
    silk=[],
    planes=[[1, "GND", True]],
    issues={"unfilled": [], "orphan_fills": 0},
    routes={"GND": {"planes": [[1, "a"]]}},
)
new = deepcopy(board)
new["routes"]["GND"]["planes"] = [[1, "b"]]


def check(owners=old, tracks=()):
    return review(board, new, old, owners, moved=[], models=[], tracks=tracks)


assert (
    check()["fill_review"] == ["GND"]
    and check()["unexpected"] == []
    and not check()["release"]
)
for k, v in (
    ("keepIsland", True),
    ("layerId", 2),
    ("netName", "VDD"),
    ("path", [[1, 2, 4, 5]]),
):
    assert check(boundaries([("POUR", "abc", {**item, k: v})]))["unexpected"] == [
        "boundaries"
    ]
assert "planes" in check(old + old)["unexpected"]
new["routes"]["GND"]["lines"] = [[1, 2, 3, 4, 5, 4.5]]
assert check()["unexpected"] == ["lines"] and not check(tracks=["GND"])["unexpected"]
new["routes"]["GND"]["vias"] = [[0, 0, 14, 8, "NORMAL"]]
assert check(tracks=["GND"])["unexpected"] == ["vias"]
new["issues"]["orphan_fills"] = 1
assert "orphan_fills" in check()["unexpected"]
print(json.dumps({"passed": True, "boundary_changes": 4, "release": False}))
