import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from copy import deepcopy

from footprint_review import audit_footprints


def source(*rows):
    return "\n".join(
        json.dumps({"type": k, "id": i}) + "||" + json.dumps(q) + "|"
        for k, i, q in rows
    ).removesuffix("|")


def uid(pin, i):
    return json.dumps(["PAD_NET", "c", pin, i])


pcb = source(
    ("DOCHEAD", None, {"docType": "PCB", "uuid": "board"}),
    ("COMPONENT", "c", {"x": 100, "y": 200, "angle": 90, "layerId": 2}),
    ("ATTR", "a", {"parentId": "c", "key": "Designator", "value": "J1"}),
    ("ATTR", "b", {"parentId": "c", "key": "Footprint", "value": "lib"}),
    ("PAD_NET", uid("1", "p"), {"padNet": "S"}),
    ("PAD_NET", uid("1", "r"), {"padNet": "S"}),
    ("PAD_NET", uid("v", "v"), {"padNet": "GND"}),
)
shape = {
    "layerId": 1,
    "padType": "NORMAL",
    "centerX": 14,
    "centerY": 25,
    "padAngle": 30,
    "plated": True,
    "num": "1",
    "hole": None,
    "defaultPad": {"padType": "RECT", "width": 6, "height": 10},
}
poly = dict(
    shape,
    centerX=4,
    centerY=20,
    padAngle=0,
    defaultPad={"padType": "POLYGON", "path": [3, 19, "L", 5, 19, 5, 21, 3, 21, 3, 19]},
)


def library(s=shape, u=poly):
    return {
        "lib": source(
            ("DOCHEAD", None, {"docType": "FOOTPRINT", "uuid": "lib"}),
            ("CANVAS", None, {"originX": 10, "originY": 20}),
            ("PAD", "p", s),
            ("PAD", "r", u),
            (
                "VIA",
                "v",
                {
                    "centerX": 0,
                    "centerY": 20,
                    "viaType": "NORMAL",
                    "holeDiameter": 4,
                    "viaDiameter": 10,
                },
            ),
            (
                "FILL",
                "h",
                {"layerId": 12, "fillStyle": "SOLID", "path": [["CIRCLE", 0, 100, 5]]},
            ),
        )
    }


rows = [
    [
        "J1",
        "lib",
        "c",
        100,
        200,
        2,
        90,
        [
            ["1", "S", 2, 105, 204, 60, ["RECT", 6, 10, 0], "cp", None, True, 0, 0],
            [
                "1",
                "S",
                2,
                100,
                194,
                90,
                ["POLYGON", [101, 195, "L", 99, 195, 99, 193, 101, 193, 101, 195]],
                "cr",
                None,
                True,
                0,
                0,
            ],
        ],
    ]
]


def run(b=pcb, r=rows, lib=None):
    return audit_footprints(b, r, lib if lib is not None else library())


result = run()
assert result["pad_net"] == 3 and result["counts"] == {"pads": 2, "polygons": 1}
assert result["embedded_vias"][0]["xy"] == (100, 190)
assert result["multilayer_circles"][0]["xy"] == (180, 190)
assert not result["drill_conflicts"] and not result["release"]
extra = deepcopy(rows)
extra[0][-1][1][8] = ["ROUND", 3]
assert len(run(r=extra)["drill_conflicts"]) == 1


def changed(slot, value):
    data = deepcopy(rows)
    data[0][-1][0][slot] = value
    return data


drilled = deepcopy(rows)
drilled[0][-1][0][2] = 12
drilled[0][-1][0][8] = ["SLOT", 2, 5]
slot = library(
    {
        **shape,
        "layerId": 12,
        "padOffsetX": 0,
        "padOffsetY": 0,
        "hole": {"holeType": "SLOT", "width": 5, "height": 2},
    }
)
assert (
    run(r=drilled, lib=slot)["counts"]["SLOT"] == 1
    and not run(r=drilled, lib=slot)["drill_conflicts"]
)
bad_slot = deepcopy(drilled)
bad_slot[0][-1][0][10] = 1
rejected = 0
for case in [
    lambda: run(r=bad_slot, lib=slot),
    lambda: run(r=[]),
    lambda: run(r=rows + rows),
    lambda: run(lib={}),
    lambda: run(r=changed(3, 105.1)),
    lambda: run(r=changed(0, "2")),
    lambda: run(r=changed(1, "GND")),
    lambda: run(r=changed(2, 1)),
    lambda: run(r=changed(5, -60)),
    lambda: run(r=changed(6, ["RECT", 10, 6, 0])),
    lambda: run(r=changed(7, "cr")),
    lambda: run(r=changed(9, False)),
    lambda: run(lib=library(dict(shape, layerId=12))),
    lambda: run(lib=library(dict(shape, specialPad=[1]))),
    lambda: run(
        lib=library(
            u=dict(
                poly,
                defaultPad={
                    "padType": "POLYGON",
                    "path": [3, 19, "L", 5, 19, 6, 21, 3, 21, 3, 19],
                },
            )
        )
    ),
    lambda: run(b=pcb.rsplit("\n", 1)[0]),
    lambda: run(
        lib={"lib": library()["lib"].replace('"uuid": "lib"', '"uuid": "other"')}
    ),
]:
    try:
        case()
    except ValueError:
        rejected += 1
    else:
        raise AssertionError("异常未拦截")
print(
    json.dumps(
        {
            "passed": True,
            "blocked": rejected,
            "embedded_vias": len(result["embedded_vias"]),
            "drill_conflicts": len(run(r=extra)["drill_conflicts"]),
            "release": False,
        }
    )
)
