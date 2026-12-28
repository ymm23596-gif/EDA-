import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pour_regression import audit_pour_rebuild


def source(
    *,
    board="pcb",
    net="GND",
    layer=1,
    key="first",
    x=0,
    angle=180,
    cmd="ARC",
    uid="p",
    meta=1,
    holes=True,
    extra=False,
    duplicate=False,
    broken=False,
    empty=False,
):
    def rec(t, i, d):
        return json.dumps({"type": t, "id": i}) + "||" + json.dumps(d) + "|"

    outer = [0, 0, "L", 20, 0, 20, 10, 0, 10, 0, 0]
    circle = [2, 5, cmd, angle, 8, 5, "ARC", 180, 2, 5]
    if broken:
        circle.pop()
    circle[0] += x
    rows = [
        rec("DOCHEAD", None, {"docType": "PCB", "uuid": board}),
        rec(
            "POUR",
            "p",
            {"netName": net, "layerId": layer, "path": [outer], "keepIsland": False},
        ),
    ]
    areas = [
        {
            "id": key,
            "fill": True,
            "path": [outer, circle] if holes else [outer],
            "strokeWidth": 0,
        }
    ]
    areas.append(
        {
            "id": key if duplicate else "line",
            "fill": False,
            "path": [[5, 3, "L", 5, 1]],
            "strokeWidth": meta,
        }
    )
    if extra:
        areas.append({"id": "another", "fill": True, "path": [outer], "strokeWidth": 0})
    rows.append(
        rec("POURED", json.dumps(["POURED", uid]), {"pourFill": [] if empty else areas})
    )
    return "\n".join(rows)


raw = source()
valid = audit_pour_rebuild(raw, source(key="other", x=2e-13, angle=180 + 8e-11))
assert valid["regions"] == 1 and valid["zones"] == 2 and valid["contours"] == 3
assert valid["new_ids"] == 1 and valid["numeric_changes"] == 1 and not valid["release"]
assert valid["max_coordinate_delta"] < 1e-12
assert 7e-11 < valid["max_angle_delta"] < 9e-11
assert audit_pour_rebuild(raw, raw)["numeric_changes"] == 0
bad = [
    {"board": "alt"},
    {"net": "other"},
    {"layer": 2},
    {"uid": "other"},
    {"extra": True},
    {"holes": False},
    {"x": 1e-6},
    {"angle": 180.001},
    {"cmd": "C"},
    {"meta": 3},
    {"empty": True},
    {"broken": True},
    {"duplicate": True},
    {"x": float("nan")},
    {"angle": True},
    {"key": ""},
]
for fields in bad:
    try:
        audit_pour_rebuild(raw, source(**fields))
    except ValueError:
        pass
    else:
        raise AssertionError(fields)
print(
    json.dumps(
        {
            "passed": True,
            "contours": valid["contours"],
            "blocked": len(bad),
            "release": False,
        }
    )
)
