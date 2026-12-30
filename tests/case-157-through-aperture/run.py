"""同一编号的两个多层长槽、独立贴片和封装过孔。全部坐标为合成值。"""

import json
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))

from footprint_geometry import construct
from placed_copper import bind
from via_stencil import examine


def encode(lines):
    return "\n".join(
        json.dumps({"type": t, "id": k}) + "||" + json.dumps(v) + "|"
        for t, k, v in lines
    ).rstrip("|")


def entry():
    doc = [
        ("DOCHEAD", None, {"docType": "PCB", "uuid": "board"}),
        ("COMPONENT", "u", {"layerId": 1, "x": 0, "y": 0, "angle": 0}),
        ("ATTR", "k", {"parentId": "u", "key": "Designator", "value": "J5"}),
    ]
    lib = [
        ("DOCHEAD", None, {"docType": "FOOTPRINT", "uuid": "part"}),
        ("CANVAS", None, {"originX": 0, "originY": 0}),
        (
            "FILL",
            "a",
            {
                "layerId": 7,
                "fillStyle": "SOLID",
                "path": [[-16, -4, "L", 16, -4, 16, 4, -16, 4, -16, -4]],
            },
        ),
        (
            "FILL",
            "b",
            {
                "layerId": 8,
                "fillStyle": "SOLID",
                "path": [[80, -4, "L", 90, -4, 90, 4, 80, 4, 80, -4]],
            },
        ),
    ]
    pads = []
    masks = []
    for local, x, pin, side in [
        ("i", -9, "4", 12),
        ("j", 9, "4", 12),
        ("k", 60, "5", 1),
    ]:
        hole = ["SLOT", 4, 10] if side == 12 else None
        shape = ["OVAL", 13, 22] if hole else ["RECT", 20, 20, 0]
        pad = [pin, "G", side, x, 0, 0, shape, "u" + local, hole, True, 0, 0]
        pads.append(pad)
        doc.append(
            ("PAD_NET", json.dumps(["PAD_NET", "u", pin, local]), {"padNet": "G"})
        )
        masks.append(
            [
                "J5",
                "u",
                "u" + local,
                "G",
                side,
                x,
                0,
                shape,
                {"topPasteMask": -1000},
                [],
                0,
            ]
        )
        lib.append(
            (
                "PAD",
                local,
                {
                    "layerId": side,
                    "num": pin,
                    "centerX": x,
                    "centerY": 0,
                    "padAngle": 0,
                    "plated": True,
                    "hole": (
                        {"holeType": "SLOT", "width": 10, "height": 4} if hole else None
                    ),
                    "defaultPad": {
                        "padType": shape[0],
                        "width": shape[1],
                        "height": shape[2],
                    },
                },
            )
        )
    doc.append(("PAD_NET", json.dumps(["PAD_NET", "u", "v", "v"]), {"padNet": "G"}))
    lib.append(
        (
            "VIA",
            "v",
            {
                "centerX": 60,
                "centerY": 0,
                "viaType": "NORMAL",
                "holeDiameter": 5,
                "viaDiameter": 9,
            },
        )
    )
    return {
        "doc": doc,
        "lib": lib,
        "comps": [["J5", "part", "u", 0, 0, 1, 0, pads]],
        "masks": masks,
        "vias": [["uv", "G", 60, 0, 5, 9, 0, None]],
    }


def run(data):
    p = bind(
        encode(data["doc"]),
        "board",
        data["comps"],
        [["u", "J5", "part"]],
        data["masks"],
        data["vias"],
    )
    return examine(construct(p, {"part": encode(data["lib"])}))


d = entry()
q = run(d)
assert not q["release"] and q["contact"]["pairs"] == 1 and q["inputs"]["embedded"] == 1
assert q["records"][0]["via_in_footprint"] == "J5" and q["stencil_counts"] == {
    "missing_shape": 1
}
assert len(q["multilayer_apertures"]) == 1 and q["multilayer_apertures"][0][
    "numbers"
] == ["4", "4"]
assert sorted(len(p["contacts"]) for p in q["unassigned_or_shared"]) == [0, 2]
rejected = 0
for kind, change in [
    ("doc", lambda a: a.append(("FILL", "b", {"layerId": 8}))),
    ("doc", lambda a: a.append(("PAD", "j", {"layerId": 1}))),
    ("lib", lambda a: a[1][2].update(originX=2)),
    ("lib", lambda a: a[-1][2].update(centerX=58)),
    ("lib", lambda a: a[2][2].update(fillStyle="OUTLINE")),
    ("lib", lambda a: a[2][2]["path"][0].pop()),
    ("lib", lambda a: a[4][2].update(num="5")),
    ("lib", lambda a: a.append(a[-1])),
    ("masks", lambda a: a.pop()),
    ("vias", lambda a: a[0].__setitem__(1, "X")),
    ("vias", lambda a: a.pop()),
]:
    trial = deepcopy(d)
    change(trial[kind])
    try:
        run(trial)
    except ValueError:
        rejected += 1
    else:
        raise AssertionError(kind)
print(json.dumps({"passed": True, "rejected": rejected, "release": False}))
