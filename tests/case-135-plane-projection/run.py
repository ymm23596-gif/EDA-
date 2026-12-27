import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from plane_projection import geometry, project


def fill(shape, *holes):
    return {"fill": True, "strokeWidth": 0, "path": [shape, *holes]}


def trace(*xy):
    return {"lines": [[1, *xy, 1]], "arcs": [], "planes": [], "vias": []}


outline = [0, 0, "L", 10, 0, 10, 10, 0, 10, 0, 0]
disc = [3, 5, "ARC", 180, 7, 5, "ARC", 180, 3, 5]
spoke = {"fill": False, "strokeWidth": 1, "path": [[5, 2, "L", 5, 8]]}
parts = [fill(outline, disc), spoke]
plane = geometry(parts, scale=2)
r = project(trace(0, 10, 20, 10), 1, plane)
assert (
    r["length_mil"],
    r["outside_solid_mil"],
    r["outside_with_spokes_mil"],
    r["residual_mil"],
) == (20, 8, 6, 6)
assert len(r["residual"]) == 2 and not r["release"]
rr = project(trace(10, 10, 20, 10), 1, plane, terminals=iter([(10, 10, 5)]))
assert (
    rr["at_terminals_mil"] == 3
    and not rr["residual"]
    and rr["terminal_windows"] == [(10, 10, 5)]
)
assert project(trace(0, 18, 20, 18), 1, plane)["residual_mil"] == 0
reverse = geometry(
    [fill(outline, [3, 5, "ARC", -180, 7, 5, "ARC", -180, 3, 5])], scale=2
)
assert project(trace(0, 10, 20, 10), 1, reverse)["residual_mil"] == 8
assert project(trace(10, 0, 10, 20), 1, plane)["residual_mil"] == 0
assert project(trace(0, 10, 20, 10), 1, reverse)["residual_mil"] == 8
blocked = 0
for bad in [
    lambda: geometry([], scale=2),
    lambda: geometry([fill(outline[:-2])], scale=2),
    lambda: geometry([fill(outline, [1, 1, "ARC", 360, 1, 1])], scale=2),
    lambda: geometry([fill(outline, [1, 1, "C", 2, 2])], scale=2),
    lambda: geometry([fill([0, 0, "L", 5, 5, 0, 5, 5, 0, 0, 0])], scale=2),
    lambda: geometry([fill(outline, [0, 0, "L", 11, 1, 11, 2, 0, 0])], scale=2),
    lambda: geometry([spoke], scale=2),
    lambda: geometry(parts, scale=float("nan")),
    lambda: geometry(parts, scale=True),
    lambda: geometry(parts, scale=2, step=0),
    lambda: geometry([fill(outline), dict(spoke, strokeWidth=0)], scale=2),
    lambda: project(trace(0, 10, 20, 10), 2, plane),
    lambda: project(trace(0, 10, 20, 10), 1, plane, terminals=[(10, 10, 8)]),
    lambda: project(trace(0, 10, 20, 10), 1, plane, terminals=[(0, 10, -1)]),
    lambda: project(dict(trace(0, 10, 20, 10), arcs=[1]), 1, plane),
]:
    try:
        bad()
    except ValueError:
        blocked += 1
    else:
        raise AssertionError("未阻断不支持的输入")
print(
    json.dumps(
        {
            "passed": True,
            "uncovered_mil": r["residual_mil"],
            "fragments": len(r["residual"]),
            "blocked": blocked,
            "release": False,
        }
    )
)
