"""用三层合成铜形区分优先参考面、相邻另一面与实际地线覆盖。"""

import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from shapely.geometry import box

from reference_paths import measure


def ring(a, b, c, d):
    return [a, b, "L", c, b, c, d, a, d, a, b]


def assemble(*, scale=1, other=True, line=True, origin=0, bad=None, pad="none"):
    copper = {
        "centers": {1: 1, 15: 4, 2: 8},
        "reference": "GND",
        "unit": "mil",
        "poured_scale": scale,
        "board": "demo",
        "records": [
            {"net": "DATA", "counts": {"LINE": 2}},
            {"net": "F", "counts": {"FILL": 1}},
        ],
    }
    rows = [("DOCHEAD", None, {"docType": "PCB", "uuid": "demo"})]
    for key, l, s in [("top", 1, 2), ("bottom", 2, 4)]:
        if l == 2 and not other:
            continue
        rows.append(
            (
                "POUR",
                key,
                {"layerId": l, "netName": "GND", "path": [["R", 0, 10, 10, 10, 0, 0]]},
            )
        )
        fill = [
            {
                "fill": True,
                "strokeWidth": 0,
                "path": [ring(origin, 0, origin + 10, 10), ring(s, 3, s + 4, 7)],
            }
        ]
        rows.append(("POURED", json.dumps(["POURED", key]), {"pourFill": fill}))
    for i, (a, b) in enumerate([(1, 4.5), (4.5, 9)]):
        rows.append(
            (
                "LINE",
                "s" + str(i),
                {
                    "netName": "DATA",
                    "layerId": 15,
                    "startX": a,
                    "startY": 5,
                    "endX": b,
                    "endY": 5,
                    "width": 0.25,
                },
            )
        )
    if line:
        rows.append(
            (
                "LINE",
                "g",
                {
                    "layerId": 2,
                    "netName": "GND",
                    "startX": 5,
                    "endX": 5,
                    "startY": 0,
                    "endY": 10,
                    "width": 1,
                },
            )
        )
    if bad:
        rows.append(bad)
    pads = {}
    lands = {}
    drills = {}
    if pad == "slot":
        pads["J"] = {"layer": 12, "net": "GND", "hole": ["SLOT", 1, 2], "plated": True}
        lands["J"] = box(4, 4, 6, 6)
    if pad == "own":
        drills["v"] = {"net": "DATA", "xy": [3, 5], "outer": 1, "hole": 0.4}
    if pad == "ground":
        pads["J"] = {
            "layer": 12,
            "net": "GND",
            "hole": ["ROUND", 1],
            "plated": True,
            "xy": [5, 5],
        }
        lands["J"] = box(4, 4, 6, 6)
    text = "\n".join(
        json.dumps({"type": k, "id": key}) + "||" + json.dumps(body) + "|"
        for k, key, body in rows
    )
    layout = SimpleNamespace(
        placed=SimpleNamespace(uuid="demo", pads=pads),
        lands=lands,
        drills=drills,
        bounds=set(),
        uncertainty=0.15,
    )
    return layout, text, copper


def run(**kwargs):
    return measure(*assemble(**kwargs), [[15, 1, 2]])


result = run()
assert result["line_nets"] == 1 and result["non_line_nets"] == ["F"]
assert not result["release"] and result["without_anchor"] == 1
[part] = result["intervals"]
assert (
    part["length_mil"] == 4
    and part["outside_all_mil"] == 2
    and part["remaining_mil"] == 1
)
assert not part["touched"] and len(part["coordinates"]) == 3 and not part["uncertain"]
assert run(pad="own")["without_anchor"] == 0
assert run(pad="slot")["intervals"][0]["uncertain"]
assert run(line=False)["intervals"][0]["remaining_mil"] == 2
assert math.isclose(run(pad="ground", line=False)["intervals"][0]["remaining_mil"], 1)
rejected = 0


def reject(plan, **data):
    global rejected
    try:
        measure(*assemble(**data), plan)
    except ValueError:
        rejected += 1
    else:
        raise AssertionError(plan)


for plan in (
    [[15, 1]],
    [[15, 1, 1]],
    [[1, 2]],
    [[15, 1, 9]],
    [[15, 2, 1], [15, 1, 2]],
    [],
    [[True, 15]],
):
    reject(plan)
for fields in (
    {"scale": 10},
    {"scale": True},
    {"origin": 1},
    {"other": False},
    {"bad": ("ARC", "a", {"layerId": 1, "netName": "GND"})},
    {
        "bad": (
            "VIA",
            "v",
            {"netName": "GND", "viaType": "NORMAL", "unusedInnerLayers": [2]},
        )
    },
):
    reject([[15, 1, 2]], **fields)
print(json.dumps({"passed": True, "rejected": rejected, "release": False}))
